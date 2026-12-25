import pytest

from app.storage import cache


@pytest.fixture(autouse=True)
def db(tmp_path, monkeypatch):
    path = tmp_path / "cache.sqlite"
    monkeypatch.setattr(cache, "CACHE_DB_PATH", path)
    return path


def test_hit_and_miss():
    assert cache.get("k") is None
    cache.put("k", {"a": 1})
    assert cache.get("k") == {"a": 1}


def test_expiry(monkeypatch):
    monkeypatch.setattr(cache.time, "time", lambda: 1000.0)
    cache.put("k", 1)
    monkeypatch.setattr(cache.time, "time", lambda: 1100.0)
    assert cache.get("k", ttl_seconds=50) is None
    assert cache.get("k", ttl_seconds=500) == 1


def test_corrupt_file_is_a_miss_and_gets_replaced(db):
    db.write_bytes(b"this is not a database" * 100)
    assert cache.get("k") is None
    cache.put("k", 2)
    assert cache.get("k") == 2
    # The unreadable file is kept beside the new one, not deleted.
    assert db.with_name(db.name + ".corrupt").read_bytes().startswith(b"this is not a database")


def test_corrupt_value_is_a_miss():
    cache.put("k", 1)
    with cache._cursor() as conn:
        conn.execute("UPDATE cache SET value = '{broken'")
    assert cache.get("k") is None
