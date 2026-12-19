"""Profile and build-import routes (registered from app.main)."""
from flask import Blueprint, jsonify, request

from app import profile as profile_store
from app.builds.pob import BuildImportError, import_input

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
