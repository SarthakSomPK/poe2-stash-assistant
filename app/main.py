"""Flask entrypoint: a couple of JSON API routes plus the static dashboard."""
import logging
import mimetypes
from pathlib import Path

from flask import Flask, abort, jsonify, make_response, request, send_from_directory

from app.config import RESOURCE_DIR

from app.builds.routes import bp as builds_bp
from app.builds.craft_vs_buy import compare_craft_vs_buy
from app.builds.recommend_stash import recommend_stash_item
from app.builds.targets import TargetStore, TargetTier, TargetMod
from app.clients.ninja_client import NinjaClient, PriceIndex
from app.clients.trade_client import TradeApiError, TradeClient
from app.domain.character import CLASSES, CharacterProfile, compare_items, parse_clipboard_item
from app.domain.models import Item, ModLine
from app.scanner import run_scan

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

# Windows can map .js to text/plain in the registry, and browsers refuse to run a module worker
# served that way. The crafting engine (static/engine/) is an ES module worker, so pin the type.
mimetypes.add_type("application/javascript", ".js")

STATIC_DIR = RESOURCE_DIR / "static"

app = Flask(__name__, static_folder=None)
app.register_blueprint(builds_bp)

# One target store for the whole app, persisted to the cache directory.
target_store = TargetStore()


def _bad_request(message):
    abort(make_response(jsonify({"error": message}), 400))


def _payload() -> dict:
    """The JSON body as an object; an empty or unreadable body counts as {}."""
    payload = request.get_json(force=True, silent=True) or {}
    if not isinstance(payload, dict):
        _bad_request("request body must be a JSON object")
    return payload


def _is_dict_list(value) -> bool:
    return isinstance(value, list) and all(isinstance(v, dict) for v in value)


def _item_from_dict(d: dict) -> Item:
    """Rebuild an Item from a JSON payload (as sent by the frontend)."""
    def mods(lines):
        out = []
        for m in lines or []:
            out.append(ModLine(text=str(m.get("text", "")),
                               stat_ids=list(m.get("stat_ids") or [])))
        return out
    return Item(
        id=str(d.get("id", "")),
        name=str(d.get("name", "")),
        type_line=str(d.get("type_line", "")),
        base_type=str(d.get("base_type", "")),
        rarity=str(d.get("rarity", "")),
        identified=bool(d.get("identified", True)),
        ilvl=int(d.get("ilvl", 0) or 0),
        corrupted=bool(d.get("corrupted", False)),
        quality=d.get("quality"),
        sockets=int(d.get("sockets", 0) or 0),
        stack_size=d.get("stack_size"),
        implicit_mods=mods(d.get("implicit_mods")),
        explicit_mods=mods(d.get("explicit_mods")),
        note=d.get("note"),
        icon=d.get("icon"),
        stash_tab_name=d.get("stash_tab_name"),
        listed_price_amount=d.get("listed_price_amount"),
        listed_price_currency=d.get("listed_price_currency"),
        indexed_at=d.get("indexed_at"),
    )


@app.route("/api/targets", methods=["GET"])
def list_targets():
    return jsonify(target_store.all_targets())


@app.route("/api/targets/<slot>", methods=["GET"])
def get_slot_targets(slot):
    return jsonify(target_store.slot(slot).to_dict())


@app.route("/api/targets/<slot>", methods=["POST"])
def add_slot_target(slot):
    payload = _payload()
    tier_name = payload.get("tier")
    mod = payload.get("mod") or {}
    if not isinstance(mod, dict):
        _bad_request("mod must be an object")
    try:
        tier = TargetTier(tier_name)
    except (ValueError, TypeError):
        return jsonify({"error": f"tier must be one of {[t.value for t in TargetTier]}"}), 400
    text = str(mod.get("text", "")).strip()
    if not text:
        return jsonify({"error": "mod text is required"}), 400
    stored = target_store.add_target(slot, tier, str(mod.get("id", "") or ""), text)
    return jsonify(stored.to_dict()), 201


@app.route("/api/targets/<slot>", methods=["PUT"])
def set_slot_targets(slot):
    """Replace every tier for a slot. Body: {"tiers": {tier: [{id, text}]}}."""
    payload = _payload()
    tiers = payload.get("tiers")
    if not isinstance(tiers, dict):
        return jsonify({"error": "tiers object is required"}), 400
    if not all(tiers.get(t.value) is None or _is_dict_list(tiers[t.value]) for t in TargetTier):
        _bad_request("each tier must be a list of {id, text} objects")
    slot_targets = target_store.slot(slot)
    for tier_name in [t.value for t in TargetTier]:
        mods_data = tiers.get(tier_name)
        if mods_data is None:
            slot_targets.tiers[TargetTier(tier_name)] = {}
        else:
            target_store.set_targets(slot, TargetTier(tier_name), mods_data)
    target_store.save()
    return jsonify(target_store.slot(slot).to_dict())


@app.route("/api/targets/<slot>", methods=["DELETE"])
def clear_slot_targets(slot):
    target_store.clear_slot(slot)
    return jsonify({"cleared": slot})


@app.route("/api/stash-recommendations", methods=["POST"])
def stash_recommendations():
    payload = _payload()
    items_raw = payload.get("items")
    if not isinstance(items_raw, list):
        return jsonify({"error": "items must be a list of scanned items"}), 400
    class_name = str(payload.get("class") or "")
    ascendancy = payload.get("ascendancy") or None
    character = CharacterProfile(class_name=class_name, ascendancy=ascendancy) if class_name else None

    out = []
    for d in items_raw:
        if not isinstance(d, dict):
            continue
        try:
            item = _item_from_dict(d)
        except (AttributeError, TypeError, ValueError):
            continue
        slot = d.get("slot") or None
        rec = recommend_stash_item(item, slot, target_store, character)
        out.append(rec.to_dict())
    return jsonify({"recommendations": out})


@app.route("/api/craft-vs-buy", methods=["POST"])
def craft_vs_buy():
    payload = _payload()
    item_raw = payload.get("item")
    target_mods_raw = payload.get("target_mods")
    if not isinstance(item_raw, dict) or not isinstance(target_mods_raw, list):
        return jsonify({"error": "item and target_mods (a list) are required"}), 400
    if not _is_dict_list(target_mods_raw):
        _bad_request("target_mods must be a list of objects")
    try:
        item = _item_from_dict(item_raw)
    except (AttributeError, TypeError, ValueError):
        _bad_request("item has a field of the wrong type")
    target_mods = [TargetMod(id=str(m.get("id", "") or ""), text=str(m.get("text", "")))
                   for m in target_mods_raw if str(m.get("text", "")).strip()]
    craft_cost = payload.get("craft_cost_chaos")
    if craft_cost is not None:
        try:
            craft_cost = float(craft_cost)
        except (TypeError, ValueError):
            return jsonify({"error": "craft_cost_chaos must be a number"}), 400

    league = str(payload.get("league") or "")
    try:
        price_index = NinjaClient().build_price_index(league) if league else PriceIndex()
    except Exception:
        price_index = PriceIndex()
    trade_client = TradeClient() if league else None

    result = compare_craft_vs_buy(item, target_mods, price_index, trade_client, league, craft_cost)
    return jsonify(result.to_dict())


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
    payload = _payload()
    account_name = payload.get("account_name") or ""
    league = payload.get("league") or ""
    if not isinstance(account_name, str) or not isinstance(league, str):
        _bad_request("account_name and league must be text")
    account_name, league = account_name.strip(), league.strip()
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
    payload = _payload()
    raw_text = payload.get("raw_text", "")
    if not isinstance(raw_text, str):
        _bad_request("raw_text must be text")
    try:
        parsed = parse_clipboard_item(raw_text)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify({
        "item_class": parsed.item_class, "rarity": parsed.rarity, "name": parsed.name,
        "base_type": parsed.base_type, "type_line": parsed.base_type, "quality": parsed.quality, "item_level": parsed.item_level,
        "requirements": parsed.requirements, "sockets": parsed.sockets, "mod_lines": parsed.mod_lines,
        "corrupted": parsed.corrupted, "numeric_stats": parsed.numeric_stats(),
    })


@app.route("/api/character/compare", methods=["POST"])
def character_compare():
    payload = _payload()
    current_text = payload.get("current_item_text", "")
    candidate_stats = payload.get("candidate_stats", {})
    if not isinstance(current_text, str) or not isinstance(candidate_stats, dict):
        _bad_request("current_item_text must be text and candidate_stats an object")
    try:
        current = parse_clipboard_item(current_text)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify(compare_items(current, candidate_stats))


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5151, debug=True)
