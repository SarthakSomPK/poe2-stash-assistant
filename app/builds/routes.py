"""Profile and build-import routes (registered from app.main)."""
from flask import Blueprint, jsonify, request

from app import profile as profile_store
from app.builds import advice, calcs, decision_tree
from app.builds.pob import BuildImportError, import_input, xml_for_input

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


# ------------------------------------------------------------ PoB calculations
# Optional (Phase 7b): off by default; 501 with the reason whenever the flag
# is off or LuaJIT / PoB data are missing. The app never needs them.

@bp.route("/api/builds/calcs-status", methods=["GET"])
def calcs_status():
    return jsonify(calcs.availability())


@bp.route("/api/builds/calcs", methods=["POST"])
def build_calcs():
    payload = request.get_json(force=True, silent=True) or {}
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


def _crafting_tree(payload: dict, last_outcome: dict | None = None):
    """Shared logic for the decision-tree and confirm endpoints.

    Builds the tree from engine output and applies stop/recover/restart
    advice. Returns {"tree": ..., "advice": [...]}. Both endpoints share it
    so the advice rules are implemented in exactly one place.
    """
    state = payload.get("state")
    if state is None:
        return jsonify({"error": "state is required (the simulated item)."}), 400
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
    return _crafting_tree(request.get_json(force=True, silent=True) or {})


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
    payload = request.get_json(force=True, silent=True) or {}
    return _crafting_tree(payload, payload.get("last_outcome"))
