"""Flask entrypoint: a couple of JSON API routes plus the static dashboard."""
import logging
from pathlib import Path

from flask import Flask, jsonify, request, send_from_directory

from app.config import RESOURCE_DIR

from app import crafting_session
from app.builds.routes import bp as builds_bp
from app.clients.ninja_client import NinjaClient
from app.clients.trade_client import TradeApiError, TradeClient
from app.domain.character import CLASSES, CharacterProfile, compare_items, parse_clipboard_item
from app.domain.crafting_strategies import build_strategy_comparison
from app.domain.mod_data import eligible_mods, get_base_type, list_base_type_names
from app.scanner import run_scan

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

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


@app.route("/api/base-types")
def base_types():
    query = (request.args.get("q") or "").strip().lower()
    names = [n for n in list_base_type_names() if not query or query in n.lower()]
    return jsonify(sorted(names)[:50])


def _session_or_404(session_id):
    session = crafting_session.get_session(session_id)
    if session is None:
        return None, (jsonify({"error": "Unknown or expired crafting session"}), 404)
    return session, None


def _serialize_state(state):
    return {
        "base_type": state.base_type, "tags": state.tags, "ilvl": state.ilvl, "rarity": state.rarity,
        "corrupted": state.corrupted,
        "prefixes": [vars(m) for m in state.prefixes],
        "suffixes": [vars(m) for m in state.suffixes],
        "open_prefix_slots": state.open_prefix_slots,
        "open_suffix_slots": state.open_suffix_slots,
    }


@app.route("/api/crafting/session", methods=["POST"])
def create_crafting_session():
    payload = request.get_json(force=True, silent=True) or {}
    base_type = payload.get("base_type", "")
    if not get_base_type(base_type):
        return jsonify({"error": f"Unknown base type '{base_type}'. Use /api/base-types to find a valid name."}), 400
    character = None
    char_payload = payload.get("character")
    if char_payload and char_payload.get("class_name"):
        character = CharacterProfile(class_name=char_payload["class_name"], ascendancy=char_payload.get("ascendancy"))
    session = crafting_session.create_session(
        base_type=base_type, ilvl=int(payload.get("ilvl", 1)), rarity=payload.get("rarity", "Normal"),
        prefixes=payload.get("prefixes", []), suffixes=payload.get("suffixes", []), character=character,
    )
    return jsonify({"session_id": session.id, "state": _serialize_state(session.state), "available_actions": crafting_session.available_actions(session.state)})


@app.route("/api/crafting/session/from-item", methods=["POST"])
def create_crafting_session_from_item():
    """Carries a scanned stash item (base type, ilvl, rarity, real
    explicit mods) straight into a new crafting session -- the "Open in
    Crafting Workstation" link from the stash scan's item detail modal.
    """
    payload = request.get_json(force=True, silent=True) or {}
    item = payload.get("item") or {}
    base_type = item.get("base_type", "")
    if not get_base_type(base_type):
        return jsonify({"error": f"Unknown base type '{base_type}' -- this item's base isn't in the compiled mod-pool data, so it can't be carried in automatically. Start a session from scratch instead."}), 400
    if item.get("rarity") not in ("Normal", "Magic", "Rare"):
        return jsonify({"error": f"Can't start a crafting session from a {item.get('rarity', 'unknown')} item -- the affix system only applies to Normal/Magic/Rare items."}), 400

    character = None
    char_payload = payload.get("character")
    if char_payload and char_payload.get("class_name"):
        character = CharacterProfile(class_name=char_payload["class_name"], ascendancy=char_payload.get("ascendancy"))

    session, match_report = crafting_session.create_session_from_item(
        base_type=base_type, ilvl=int(item.get("ilvl", 1)), rarity=item["rarity"],
        corrupted=bool(item.get("corrupted", False)), explicit_mods=item.get("explicit_mods", []),
        character=character,
    )
    return jsonify({
        "session_id": session.id, "state": _serialize_state(session.state),
        "available_actions": crafting_session.available_actions(session.state),
        "match_report": match_report,
    })


@app.route("/api/crafting/session/<session_id>")
def get_crafting_session(session_id):
    session, error = _session_or_404(session_id)
    if error:
        return error
    return jsonify({
        "session_id": session.id, "state": _serialize_state(session.state),
        "available_actions": crafting_session.available_actions(session.state),
        "history": [vars(s) for s in session.history],
    })


@app.route("/api/crafting/session/<session_id>/eligible-mods")
def crafting_eligible_mods(session_id):
    session, error = _session_or_404(session_id)
    if error:
        return error
    state = session.state
    prefixes = eligible_mods(state.tags, state.ilvl, "prefix", state.occupied_groups)
    suffixes = eligible_mods(state.tags, state.ilvl, "suffix", state.occupied_groups)
    to_dict = lambda m: {"id": m.id, "text": m.text, "generation_type": m.generation_type, "required_level": m.required_level}
    return jsonify({"prefixes": [to_dict(m) for m in prefixes], "suffixes": [to_dict(m) for m in suffixes]})


@app.route("/api/crafting/session/<session_id>/strategies")
def crafting_strategies(session_id):
    session, error = _session_or_404(session_id)
    if error:
        return error
    league = request.args.get("league", "").strip()
    price_index = NinjaClient().build_price_index(league) if league else NinjaClient().build_price_index(NinjaClient().current_league())
    strategies = build_strategy_comparison(session.state, session.priority_keywords, price_index)
    return jsonify([vars(s) for s in strategies])


@app.route("/api/crafting/session/<session_id>/simulate", methods=["POST"])
def crafting_simulate(session_id):
    session, error = _session_or_404(session_id)
    if error:
        return error
    payload = request.get_json(force=True, silent=True) or {}
    action = payload.get("action", "")
    target_mod_id = payload.get("target_mod_id")
    league = payload.get("league", "")
    price_index = NinjaClient().build_price_index(league) if league else NinjaClient().build_price_index(NinjaClient().current_league())
    result = crafting_session.simulate_session_action(session, action, price_index, target_mod_id=target_mod_id)
    return jsonify({
        "action": result.action, "currency_cost_chaos": result.currency_cost_chaos,
        "expected_attempts_for_target": result.expected_attempts_for_target,
        "worst_case_attempts_for_target": result.worst_case_attempts_for_target,
        "notes": result.notes,
        "branches": [vars(b) | {"resulting_state": None} for b in result.branches],
    })


@app.route("/api/crafting/session/<session_id>/commit", methods=["POST"])
def crafting_commit(session_id):
    session, error = _session_or_404(session_id)
    if error:
        return error
    payload = request.get_json(force=True, silent=True) or {}
    crafting_session.commit_step(
        session, action=payload.get("action", ""), resulting_mod_id=payload.get("resulting_mod_id"),
        resulting_text=payload.get("resulting_text"), cost_chaos=float(payload.get("cost_chaos", 0)),
    )
    return jsonify({
        "state": _serialize_state(session.state),
        "available_actions": crafting_session.available_actions(session.state),
        "history": [vars(s) for s in session.history],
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
