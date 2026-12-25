"""Orchestrates one full stash scan: trade search -> fetch -> parse -> price
-> classify -> (maybe) craft plan, plus the incremental-sync bookkeeping.
"""
import dataclasses
import logging
from enum import Enum
from typing import Any

from app.clients.ninja_client import NinjaClient
from app.clients.trade_client import TradeClient
from app.domain.classifier import ClassificationInput, classify
from app.domain.crafting import build_crafting_plan, is_craftable_candidate
from app.domain.item_parser import parse_fetch_results
from app.domain.models import Action, Item, Recommendation
from app.domain.presentation import describe_action
from app.domain.pricing import estimate_price
from app.storage import cache

logger = logging.getLogger(__name__)


def _to_jsonable(value: Any) -> Any:
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return {k: _to_jsonable(v) for k, v in dataclasses.asdict(value).items()}
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, list):
        return [_to_jsonable(v) for v in value]
    if isinstance(value, dict):
        return {k: _to_jsonable(v) for k, v in value.items()}
    return value


def recommendation_to_dict(rec: Recommendation) -> dict:
    out = _to_jsonable(rec)
    out["display"] = describe_action(rec.primary_action)
    out["secondary_display"] = [describe_action(a) for a in rec.secondary_actions]
    return out


def run_scan(account_name: str, league: str) -> dict:
    trade_client = TradeClient()
    ninja_client = NinjaClient()

    query_id, ids = trade_client.search_account_items(account_name, league)
    raw_entries = trade_client.fetch_items(query_id, ids) if ids else []
    items: list[Item] = parse_fetch_results(raw_entries)

    price_index = ninja_client.build_price_index(league)

    recommendations: list[Recommendation] = []
    for item in items:
        price = estimate_price(item, price_index, trade_client=trade_client, league=league)
        craftable = is_craftable_candidate(item, price.chaos_value)
        rec = classify(ClassificationInput(item=item, price=price, craftable=craftable))
        if rec.primary_action == Action.CRAFT or (craftable and Action.CRAFT in rec.secondary_actions):
            rec.crafting_plan = build_crafting_plan(item, price.chaos_value, price_index)
        recommendations.append(rec)

    sync_result = cache.upsert_scan_items(
        account_name, league, [{"id": i.id, "note": i.note, "price": i.listed_price_amount} for i in items]
    )

    priced = [r.price.chaos_value for r in recommendations if r.price.chaos_value is not None]
    total_chaos = sum(priced) if priced else None  # None = nothing has a price
    rate = price_index.chaos_per_primary
    by_action: dict[str, int] = {}
    for r in recommendations:
        by_action[r.primary_action.value] = by_action.get(r.primary_action.value, 0) + 1

    return {
        "account_name": account_name,
        "league": league,
        "item_count": len(items),
        "trade_search_total": len(ids),
        "priced_item_count": len(priced),
        "unpriced_item_count": len(recommendations) - len(priced),
        "total_estimated_chaos_value": round(total_chaos, 2) if priced else None,
        "total_estimated_divine_value": round(total_chaos / rate, 2) if priced and rate else None,
        "rates": {
            "chaos_per_divine": price_index.chaos_per_primary,
            "chaos_per_exalted": price_index.chaos_per_unit("Exalted Orb"),
        },
        "counts_by_action": by_action,
        "sync": sync_result,
        "recommendations": [recommendation_to_dict(r) for r in recommendations],
        "limitations": [
            "Only items in stash tabs you've marked Public, and that the official trade site is currently listing, are visible here (GGG has no direct PoE2 stash API).",
            "If you have more than 100 public listings at once, the trade API only returns the first 100 -- not all of your items will appear in one scan.",
            "Rare-item prices without a direct listing are estimates from comparable trade listings, not guaranteed sale prices.",
        ],
    }
