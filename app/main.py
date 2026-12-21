"""Flask entrypoint: a couple of JSON API routes plus the static dashboard."""
import logging
import mimetypes
from pathlib import Path

from flask import Flask, jsonify, request, send_from_directory

from app.config import RESOURCE_DIR

from app.builds.routes import bp as builds_bp
from app.clients.ninja_client import NinjaClient
from app.clients.trade_client import TradeApiError, TradeClient
from app.domain.character import CLASSES, compare_items, parse_clipboard_item
from app.scanner import run_scan

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

# Windows can map .js to text/plain in the registry, and browsers refuse to run a module worker
# served that way. The crafting engine (static/engine/) is an ES module worker, so pin the type.
mimetypes.add_type("application/javascript", ".js")

STATIC_DIR = RESOURCE_DIR / "static"

app = Flask(__name__, static_folder=None)
app.register_blueprint(builds_bp)


@app.route("/")
def index():
    return send_from_directory(STATIC_DIR, "index.html")


@app.route("/<path:path>")
def static_files(path):
    return send_from_directory(STATIC_DIR, path)


@app.route("/api/leagues")
def leagues():
    try:
        return jsonify(TradeClient().list_leagues())
    except TradeApiError as exc:
        return jsonify({"error": str(exc)}), 502


@app.route("/api/current-league")
def current_league():
    try:
        return jsonify({"league": NinjaClient().current_league()})
    except Exception as exc:  # noqa: BLE001 - surfaced to the UI as-is
        return jsonify({"error": str(exc)}), 502


@app.route("/api/scan", methods=["POST"])
def scan():
    payload = request.get_json(force=True, silent=True) or {}
    account_name = (payload.get("account_name") or "").strip()
    league = (payload.get("league") or "").strip()
    if not account_name:
        return jsonify({"error": "account_name is required (e.g. YourName#1234)"}), 400
    if not league:
        return jsonify({"error": "league is required"}), 400
    try:
        result = run_scan(account_name, league)
        return jsonify(result)
    except TradeApiError as exc:
        return jsonify({"error": str(exc)}), 502
    except Exception as exc:  # noqa: BLE001
        logging.exception("Scan failed")
        return jsonify({"error": f"Unexpected error: {exc}"}), 500


@app.route("/api/rates")
def rates():
    league = request.args.get("league", "").strip()
    if not league:
        return jsonify({"error": "league query param is required"}), 400
    try:
        price_index = NinjaClient().build_price_index(league)
        return jsonify({
            "chaos_per_divine": price_index.chaos_per_primary,
            "chaos_per_exalted": price_index.chaos_per_unit("Exalted Orb"),
        })
    except Exception as exc:  # noqa: BLE001
        return jsonify({"error": str(exc)}), 502


@app.route("/api/classes")
def classes():
    return jsonify(CLASSES)


@app.route("/api/character/parse-item", methods=["POST"])
def parse_item():
    payload = request.get_json(force=True, silent=True) or {}
    raw_text = payload.get("raw_text", "")
    try:
        parsed = parse_clipboard_item(raw_text)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify({
        "item_class": parsed.item_class, "rarity": parsed.rarity, "name": parsed.name,
        "base_type": parsed.base_type, "quality": parsed.quality, "item_level": parsed.item_level,
        "requirements": parsed.requirements, "sockets": parsed.sockets, "mod_lines": parsed.mod_lines,
        "corrupted": parsed.corrupted, "numeric_stats": parsed.numeric_stats(),
    })


@app.route("/api/character/compare", methods=["POST"])
def character_compare():
    payload = request.get_json(force=True, silent=True) or {}
    try:
        current = parse_clipboard_item(payload.get("current_item_text", ""))
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    candidate_stats = payload.get("candidate_stats", {})
    return jsonify(compare_items(current, candidate_stats))


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5151, debug=True)
