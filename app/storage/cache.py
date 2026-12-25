"""A tiny sqlite-backed cache: key -> JSON value with a stored timestamp.

Used for everything that would otherwise be a duplicate network call: the
trade stat taxonomy, poe.ninja economy overviews, and raw stash scan
snapshots (for incremental sync / "what changed since last scan").
"""
import json
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Optional

from app.config import CACHE_DB_PATH


def _connect() -> sqlite3.Connection:
    try:
        return _open()
    except sqlite3.OperationalError:
        raise  # locked or unwritable, not corrupt: keep the file
    except sqlite3.DatabaseError:
        # Unreadable as a database. Keep the bad file beside the new one rather than delete it.
        path = Path(CACHE_DB_PATH)
        path.replace(path.with_name(path.name + ".corrupt"))
        return _open()


def _open() -> sqlite3.Connection:
    conn = sqlite3.connect(CACHE_DB_PATH)
    try:
        _create_tables(conn)
    except sqlite3.Error:
        conn.close()
        raise
    return conn


def _create_tables(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS cache (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL,
            stored_at REAL NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS scan_snapshots (
            account_name TEXT NOT NULL,
            league TEXT NOT NULL,
            item_id TEXT NOT NULL,
            item_json TEXT NOT NULL,
            first_seen REAL NOT NULL,
            last_seen REAL NOT NULL,
            PRIMARY KEY (account_name, league, item_id)
        )
        """
    )


@contextmanager
def _cursor():
    conn = _connect()
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def get(key: str, ttl_seconds: Optional[float] = None) -> Optional[Any]:
    with _cursor() as conn:
        row = conn.execute(
            "SELECT value, stored_at FROM cache WHERE key = ?", (key,)
        ).fetchone()
    if row is None:
        return None
    value, stored_at = row
    if ttl_seconds is not None and (time.time() - stored_at) > ttl_seconds:
        return None
    try:
        return json.loads(value)
    except json.JSONDecodeError:
        return None


def put(key: str, value: Any) -> None:
    with _cursor() as conn:
        conn.execute(
            "INSERT INTO cache (key, value, stored_at) VALUES (?, ?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value, stored_at = excluded.stored_at",
            (key, json.dumps(value), time.time()),
        )


def upsert_scan_items(account_name: str, league: str, items: list[dict]) -> dict:
    """Store the latest scan snapshot, returning which item ids are new,
    updated (same id, different content hash) or gone since last time.
    """
    now = time.time()
    seen_ids = {item["id"] for item in items}

    with _cursor() as conn:
        existing_rows = conn.execute(
            "SELECT item_id, item_json FROM scan_snapshots WHERE account_name = ? AND league = ?",
            (account_name, league),
        ).fetchall()
        existing = {item_id: json.loads(item_json) for item_id, item_json in existing_rows}

        new_ids = seen_ids - existing.keys()
        removed_ids = existing.keys() - seen_ids
        updated_ids = set()

        for item in items:
            item_id = item["id"]
            item_json = json.dumps(item, sort_keys=True)
            prior = existing.get(item_id)
            if prior is not None and json.dumps(prior, sort_keys=True) != item_json:
                updated_ids.add(item_id)
            conn.execute(
                """
                INSERT INTO scan_snapshots (account_name, league, item_id, item_json, first_seen, last_seen)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(account_name, league, item_id) DO UPDATE SET
                    item_json = excluded.item_json,
                    last_seen = excluded.last_seen
                """,
                (account_name, league, item_id, item_json, now, now),
            )

        for item_id in removed_ids:
            conn.execute(
                "DELETE FROM scan_snapshots WHERE account_name = ? AND league = ? AND item_id = ?",
                (account_name, league, item_id),
            )

    return {
        "new_ids": sorted(new_ids),
        "updated_ids": sorted(updated_ids),
        "removed_ids": sorted(removed_ids),
        "unchanged_count": len(seen_ids) - len(new_ids) - len(updated_ids),
    }
