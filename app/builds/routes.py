"""Profile and build-import routes (registered from app.main)."""
import logging
from datetime import datetime, timezone

import requests
from flask import Blueprint, jsonify, request

from app import profile as profile_store
from app.builds import library, recommend as recommender
from app.builds.pob import BuildImportError, import_input
from app.clients.ninja_client import NinjaClient

logger = logging.getLogger(__name__)
MAX_STASH_NAMES = 5000

bp = Blueprint("builds", __name__)


@bp.route("/api/profile", methods=["GET"])
def get_profile():
    return jsonify(profile_store.load_profile())


@bp.route("/api/profile", methods=["PUT"])
def put_profile():
    payload = request.get_json(force=True, silent=True)
    try:
        return jsonify(profile_store.save_profile(payload))
    except profile_store.ProfileError as exc:
        return jsonify({"error": str(exc)}), 400


@bp.route("/api/builds/import", methods=["POST"])
def import_build():
    payload = request.get_json(force=True, silent=True) or {}
    text = payload.get("input")
    if not isinstance(text, str):
        return jsonify({"error": "input is required: a Path of Building code or a pobb.in link."}), 400
    try:
        return jsonify(import_input(text).to_dict())
    except BuildImportError as exc:
        return jsonify({"error": str(exc)}), 400


# ---------------------------------------------------------------- library

@bp.route("/api/builds/library", methods=["GET"])
def get_library():
    return jsonify({"builds": [library.summary(e) for e in library.load_library()]})


@bp.route("/api/builds/library", methods=["POST"])
def add_to_library():
    payload = request.get_json(force=True, silent=True) or {}
    text = payload.get("input")
    if not isinstance(text, str):
        return jsonify({"error": "input is required: a Path of Building code or a pobb.in link."}), 400
    try:
        return jsonify(library.summary(library.add_build(text)))
    except BuildImportError as exc:
        return jsonify({"error": str(exc)}), 400


@bp.route("/api/builds/library/<build_id>", methods=["DELETE"])
def remove_from_library(build_id):
    if not library.remove_build(build_id):
        return jsonify({"error": "That build is not in the library."}), 404
    return jsonify({"removed": build_id})


# ---------------------------------------------------------------- recommend

def _parse_recommend_request(payload) -> dict:
    """Validate the body; raises ValueError with a user-facing message."""
    if not isinstance(payload, dict):
        raise ValueError("The request must be a JSON object.")
    out = {}
    for key in ("class", "ascendancy", "league"):
        value = payload.get(key, "")
        if value is None:
            value = ""
        if not isinstance(value, str):
            raise ValueError(f"{key} must be text.")
        out[key] = value.strip()
    level = payload.get("level", 1)
    if isinstance(level, bool) or not isinstance(level, int) or not 1 <= level <= 100:
        raise ValueError("level must be a whole number from 1 to 100.")
    out["level"] = level
    budget = payload.get("budget_chaos", 0)
    if isinstance(budget, bool) or not isinstance(budget, (int, float)) or budget != budget or budget < 0 or budget == float("inf"):
        raise ValueError("budget_chaos must be a number, 0 or more.")
    out["budget_chaos"] = budget
    names = payload.get("stash_item_names")
    if names is not None:
        if not isinstance(names, list) or len(names) > MAX_STASH_NAMES or not all(isinstance(n, str) for n in names):
            raise ValueError(f"stash_item_names must be a list of at most {MAX_STASH_NAMES} item names.")
    out["stash_item_names"] = names
    return out


def _price_lookup(league: str, unsupported: list[str]):
    """A (name, base) -> chaos price function from the poe.ninja economy index, or None."""
    if not league:
        unsupported.append("No league was given and the current league could not be found, so unique prices are unavailable.")
        return None
    try:
        index = NinjaClient().build_price_index(league)
    except (requests.RequestException, ValueError, KeyError) as exc:
        logger.info("poe.ninja price index unavailable: %s", exc)
        unsupported.append("poe.ninja prices could not be loaded, so unique prices are unavailable. Costs show 0 with every unique unpriced.")
        return None

    def lookup(name: str, base: str):
        info = index.lookup_unique(name, base)
        return index.to_chaos(info["primary_value"]) if info else None

    return lookup


@bp.route("/api/builds/recommend", methods=["POST"])
def recommend_builds():
    try:
        req = _parse_recommend_request(request.get_json(force=True, silent=True))
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    unsupported: list[str] = []
    league = req["league"]
    if not league:
        try:
            league = NinjaClient().current_league()
        except (requests.RequestException, ValueError, KeyError, IndexError):
            league = ""
    entries = library.load_library()
    data_source = {
        "name": "Your build library (Path of Building imports)",
        "url": None,
        "fetched_at": datetime.fromtimestamp(max((e["added_at"] for e in entries), default=0), timezone.utc).isoformat() if entries else None,
        "league": league,
        "builds_in_library": len(entries),
        "prices": {"name": "poe.ninja economy", "url": "https://poe.ninja/poe2/economy", "league": league},
    }
    price_lookup = _price_lookup(league, unsupported) if entries else None
    return jsonify(recommender.recommend(req, entries, price_lookup, req["stash_item_names"], data_source, unsupported))
