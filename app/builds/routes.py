"""Profile and build-import routes (registered from app.main)."""
import logging
from datetime import datetime, timezone

import requests
from flask import Blueprint, jsonify, request

from app import profile as profile_store
from app.builds import advice, calcs, decision_tree, library, recommend as recommender
from app.builds.pob import BuildImportError, import_input, xml_for_input
from app.clients.ninja_client import NinjaClient

logger = logging.getLogger(__name__)
MAX_STASH_NAMES = 5000

bp = Blueprint("builds", __name__)


def _json_object() -> dict:
    """The request body if it is a JSON object, else an empty one (so it fails validation with a 400)."""
    payload = request.get_json(force=True, silent=True)
    return payload if isinstance(payload, dict) else {}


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
    payload = _json_object()
    text = payload.get("input")
    if not isinstance(text, str):
        return jsonify({"error": "input is required: a Path of Building code or a pobb.in link."}), 400
    try:
        return jsonify(import_input(text).to_dict())
    except BuildImportError as exc:
        return jsonify({"error": str(exc)}), 400


# ------------------------------------------------------------ PoB calculations
# Optional (Phase 7b): off by default; 501 with the reason whenever the flag
# is off or LuaJIT / PoB data are missing. The app never needs them.

@bp.route("/api/builds/calcs-status", methods=["GET"])
def calcs_status():
    return jsonify(calcs.availability())


@bp.route("/api/builds/calcs", methods=["POST"])
def build_calcs():
    payload = _json_object()
    text = payload.get("input")
    if not isinstance(text, str):
        return jsonify({"error": "input is required: a Path of Building code or a pobb.in link."}), 400
    status = calcs.availability()
    if not status["available"]:
        # Do no work at all while the feature is gated (no decode, no network).
        return jsonify({"error": status["reason"], "enabled": status["enabled"]}), 501
    try:
        xml_text = xml_for_input(text)
    except BuildImportError as exc:
        return jsonify({"error": str(exc)}), 400
    try:
        return jsonify(calcs.calculate(xml_text))
    except calcs.CalcsError as exc:
        return jsonify({"error": exc.reason}), 502


# ------------------------------------------------------------ Crafting decision tree
# Phase 5: the optimiser decision tree. All engine maths happens in the browser
# worker; these endpoints only shape the engine's output into a renderable tree
# and apply the stop/recover/restart advice rules. Nothing here is estimated.


def _markov_of(payload: dict) -> dict | None:
    result = payload.get("solveResult")
    if isinstance(result, dict) and isinstance(result.get("markov"), dict):
        return result["markov"]
    return None


def _tree_payload(tree) -> dict:
    return {
        "root_state": tree.root_state,
        "root_expected_cost": tree.root_expected_cost,
        "root_feasible": tree.root_feasible,
        "root_bound": tree.root_bound,
        "branches": [
            {
                "action_id": b.action_id,
                "action_label": b.action_label,
                "cost": b.cost.to_dict(),
                "outcomes": [o.to_dict() for o in b.outcomes],
            }
            for b in tree.branches
        ],
    }


def _crafting_error(payload: dict, last_outcome) -> str | None:
    if not isinstance(payload.get("actions", []), list):
        return "actions must be a list."
    if not isinstance(payload.get("outcomes", {}), (dict, list)):
        return "outcomes must be an object or a list."
    if not isinstance(payload.get("targets"), (list, type(None))):
        return "targets must be a list of mod ids."
    for key in ("base_cost", "item_value"):
        value = payload.get(key)
        if value is not None and (isinstance(value, bool) or not isinstance(value, (int, float))):
            return f"{key} must be a number."
    if not isinstance(last_outcome, (dict, type(None))):
        return "last_outcome must be an object."
    return None


def _crafting_tree(payload: dict, last_outcome: dict | None = None):
    """Shared logic for the decision-tree and confirm endpoints.

    Builds the tree from engine output and applies stop/recover/restart
    advice. Returns {"tree": ..., "advice": [...]}. Both endpoints share it
    so the advice rules are implemented in exactly one place.
    """
    state = payload.get("state")
    if not isinstance(state, dict):
        return jsonify({"error": "state is required (the simulated item)."}), 400
    error = _crafting_error(payload, last_outcome)
    if error:
        return jsonify({"error": error}), 400
    try:
        tree = decision_tree.build_tree(
            state,
            payload.get("actions", []),
            payload.get("outcomes", {}),
            _markov_of(payload),
        )
        adv = advice.advise(
            tree,
            last_outcome=last_outcome,
            targets=payload.get("targets"),
            base_cost=payload.get("base_cost"),
            item_value=payload.get("item_value"),
        )
    except (TypeError, ValueError, AttributeError, KeyError):
        return jsonify({"error": "The engine output is malformed."}), 400
    return jsonify(
        {
            "tree": _tree_payload(tree),
            "advice": [{"kind": a.kind, "reason": a.reason} for a in adv],
        }
    )


@bp.route("/api/crafting/decision-tree", methods=["POST"])
def crafting_decision_tree():
    """Build a decision tree from an engine solve result.

    Body: { state, actions, outcomes, solveResult: { markov },
            targets?, base_cost?, item_value? }
    Returns { tree, advice } -- advice for the current state (no confirmed
    outcome yet, so recover doesn't apply unless a previous confirm set one).
    """
    return _crafting_tree(_json_object())


@bp.route("/api/crafting/confirm", methods=["POST"])
def crafting_confirm():
    """Recalculate the tree after the player confirmed a real outcome.

    Body: { state, actions, outcomes, solveResult: { markov },
            last_outcome, targets, base_cost?, item_value? }
    `state` is the real item after the confirmed outcome was applied (the
    caller re-solved via the engine worker). The tree is rebuilt from it and
    stop/recover/restart advice is recomputed; recover fires when the
    confirmed outcome removed a mod the player is aiming for.
    """
    payload = _json_object()
    return _crafting_tree(payload, payload.get("last_outcome"))


# ---------------------------------------------------------------- library

@bp.route("/api/builds/library", methods=["GET"])
def get_library():
    return jsonify({"builds": [{**library.summary(e), "build": e["build"]} for e in library.load_library()]})


@bp.route("/api/builds/library", methods=["POST"])
def add_to_library():
    payload = _json_object()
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
