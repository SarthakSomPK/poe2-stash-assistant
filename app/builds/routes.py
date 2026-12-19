"""Profile and build-import routes (registered from app.main)."""
from flask import Blueprint, jsonify, request

from app import profile as profile_store
from app.builds import calcs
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
