"""Local build library: builds the user supplied as Path of Building codes or
pobb.in links. This is the recommender's candidate list (see ADR 0007).

Stored as JSON in the writable cache directory.
"""
import hashlib
import json
import os
import re
import time
from pathlib import Path

from app.builds.pob import BuildImportError, fetch_pobbin, import_code
from app.config import CACHE_DIR

MAX_BUILDS = 50
MAX_CODE_CHARS = 1_000_000


def library_path() -> Path:
    return CACHE_DIR / "build_library.json"


def load_library() -> list[dict]:
    try:
        data = json.loads(library_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [b for b in data if isinstance(b, dict) and b.get("id")] if isinstance(data, list) else []


def _save(builds: list[dict]) -> None:
    path = library_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(builds), encoding="utf-8")
    os.replace(tmp, path)


def add_build(text: str, now: float | None = None) -> dict:
    """Decode a PoB code or pobb.in link and store it. Returns the stored entry."""
    value = (text or "").strip()
    if re.match(r"^[a-z][a-z0-9+.-]*://", value, re.I):
        code, source = fetch_pobbin(value).strip(), {"type": "pobb.in", "ref": value}
    else:
        code, source = value, {"type": "code", "ref": ""}
    if len(code) > MAX_CODE_CHARS:
        raise BuildImportError("That build is too large to store.")
    build = import_code(code, source).to_dict()
    build_id = hashlib.sha256(code.encode("utf-8")).hexdigest()[:12]
    builds = load_library()
    if len(builds) >= MAX_BUILDS and not any(b["id"] == build_id for b in builds):
        raise BuildImportError(f"The library holds at most {MAX_BUILDS} builds. Remove one first.")
    entry = {"id": build_id, "added_at": now if now is not None else time.time(), "pob_code": code, "build": build}
    builds = [b for b in builds if b["id"] != build_id] + [entry]
    _save(builds)
    return entry


def remove_build(build_id: str) -> bool:
    builds = load_library()
    kept = [b for b in builds if b["id"] != build_id]
    if len(kept) == len(builds):
        return False
    _save(kept)
    return True


def summary(entry: dict) -> dict:
    """The entry without its (large) PoB code, for listing."""
    build = entry["build"]
    return {
        "id": entry["id"],
        "added_at": entry["added_at"],
        "name": build.get("name", ""),
        "class": build.get("class", ""),
        "ascendancy": build.get("ascendancy", ""),
        "level": build.get("level"),
        "main_skill": build.get("main_skill", ""),
        "source": build.get("source", {}),
    }
