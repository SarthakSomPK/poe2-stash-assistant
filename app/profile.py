"""The player's saved profile: character, crafting budget and chosen build.

Stored as JSON in the writable cache directory so it survives restarts.
"""
import json
import os
from pathlib import Path

from app.config import CACHE_DIR
from app.domain.character import CLASSES

BUILD_SOURCES = ("import", "recommended", "custom")
MAX_BUILD_BYTES = 2 * 1024 * 1024


class ProfileError(ValueError):
    """Invalid profile input; the message is shown to the user."""


def profile_path() -> Path:
    return CACHE_DIR / "profile.json"


def default_profile() -> dict:
    return {"account": "", "league": "", "class": "", "ascendancy": "", "level": 1, "budget_chaos": 0, "build": None}


def _text(payload: dict, key: str) -> str:
    value = payload.get(key, "")
    if value is None:
        return ""
    if not isinstance(value, str):
        raise ProfileError(f"{key} must be text.")
    return value.strip()


def validate_profile(payload) -> dict:
    if not isinstance(payload, dict):
        raise ProfileError("The profile must be a JSON object.")
    class_name = _text(payload, "class")
    ascendancy = _text(payload, "ascendancy")
    if class_name and class_name not in CLASSES:
        raise ProfileError(f"Unknown class '{class_name}'.")
    if ascendancy:
        if not class_name:
            raise ProfileError("Choose a class before an ascendancy.")
        if ascendancy not in CLASSES[class_name]["ascendancies"]:
            raise ProfileError(f"'{ascendancy}' is not an ascendancy of {class_name}.")

    level = payload.get("level", 1)
    if isinstance(level, bool) or not isinstance(level, int) or not 1 <= level <= 100:
        raise ProfileError("Level must be a whole number from 1 to 100.")

    budget = payload.get("budget_chaos", 0)
    if isinstance(budget, bool) or not isinstance(budget, (int, float)) or budget != budget or budget < 0 or budget == float("inf"):
        raise ProfileError("Budget must be a number, 0 or more.")

    build = payload.get("build")
    if build is not None:
        if not isinstance(build, dict):
            raise ProfileError("The build must be an object or null.")
        source = build.get("source")
        if not isinstance(source, dict) or source.get("type") not in BUILD_SOURCES:
            raise ProfileError("The build source type must be import, recommended or custom.")
        if len(json.dumps(build)) > MAX_BUILD_BYTES:
            raise ProfileError("The build is too large to save.")

    return {
        "account": _text(payload, "account"),
        "league": _text(payload, "league"),
        "class": class_name,
        "ascendancy": ascendancy,
        "level": level,
        "budget_chaos": budget,
        "build": build,
    }


def load_profile() -> dict:
    path = profile_path()
    try:
        return validate_profile(json.loads(path.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return default_profile()


def save_profile(payload) -> dict:
    profile = validate_profile(payload)
    path = profile_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(profile, indent=2), encoding="utf-8")
    os.replace(tmp, path)
    return profile
