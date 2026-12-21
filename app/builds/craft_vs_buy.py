"""Craft-vs-buy: engine cost to hit targets vs best comparable price.

The crafting engine (POE2_HTC) runs in the browser worker, so the engine cost
to roll the target mods is computed client-side and passed in as
`craft_cost_chaos`. The trade price comes from app/domain/pricing.py
estimate_price -- poe.ninja, listing price, or trade comparables. Unknown or
failed prices are stated, never a silent default.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.builds.targets import TargetMod, normalise_text

from app.domain.models import Item

from app.domain.pricing import estimate_price


@dataclass
class CraftVsBuyResult:
    item_id: str
    item_name: str
    base_type: str
    targets_met: int
    targets_total: int
    craft_cost_chaos: float | None
    trade_price_chaos: float | None
    price_source: str | None
    price_confidence: str | None
    price_notes: str | None
    recommendation: str  # "buy", "craft", "unknown"
    reason: str

    def to_dict(self) -> dict:
        return {
            "item_id": self.item_id,
            "item_name": self.item_name,
            "base_type": self.base_type,
            "targets_met": self.targets_met,
            "targets_total": self.targets_total,
            "craft_cost_chaos": self.craft_cost_chaos,
            "trade_price_chaos": self.trade_price_chaos,
            "price_source": self.price_source,
            "price_confidence": self.price_confidence,
            "price_notes": self.price_notes,
            "recommendation": self.recommendation,
            "reason": self.reason,
        }


def compare_craft_vs_buy(
    item: Item,
    target_mods: list[TargetMod],
    price_index,
    trade_client=None,
    league: str | None = None,
    craft_cost_chaos: float | None = None,
) -> CraftVsBuyResult:
    item_mods = [m.text for m in (item.explicit_mods or [])]
    normalised_item_mods = {normalise_text(m) for m in item_mods}
    met = sum(1 for t in target_mods if normalise_text(t.text) in normalised_item_mods)
    total = len(target_mods)

    price = estimate_price(item, price_index, trade_client, league)
    trade_price = price.chaos_value if price else None

    recommendation, reason = _decision(met, total, craft_cost_chaos, trade_price, price)

    notes = ". ".join(price.notes) if price and price.notes else "No trade data found."
    return CraftVsBuyResult(
        item_id=item.id,
        item_name=item.name or item.type_line,
        base_type=item.base_type or item.type_line,
        targets_met=met,
        targets_total=total,
        craft_cost_chaos=craft_cost_chaos,
        trade_price_chaos=trade_price,
        price_source=price.source if price else None,
        price_confidence=price.confidence if price else None,
        price_notes=notes,
        recommendation=recommendation,
        reason=reason,
    )


def _decision(
    met: int,
    total: int,
    craft_cost: float | None,
    trade_price: float | None,
    price,
) -> tuple[str, str]:
    if met == total:
        return "craft", "Already meets all targets -- keep the item."

    if craft_cost is not None and trade_price is not None:
        if trade_price <= craft_cost:
            return "buy", f"Listed at {trade_price} chaos vs {craft_cost} chaos to craft."
        return "craft", f"Crafting at {craft_cost} chaos beats the {trade_price} chaos listing."

    if craft_cost is not None:
        return "craft", f"Engine cost {craft_cost} chaos; no trade price to compare."

    if trade_price is not None:
        return "buy", f"Listed at {trade_price} chaos; crafting cost unsupported server-side."

    notes = price.notes[0] if price and price.notes else "No trade data found."
    return "unknown", f"No usable price or engine cost. {notes}"
