"""Deterministic action classifier.

Per the spec, items are never classified purely on rarity or mod count --
the rules below always key off estimated value, mod quality signals and
item state (corrupted/identified/sockets), with rarity only as a modifier.
Every recommendation carries its reasoning so it's auditable, not a black
box.

Thresholds are chaos-value bands, configurable at the top of this file
rather than scattered through the logic, since "what counts as low value"
is exactly the kind of number a player will want to tune per league.
"""
from dataclasses import dataclass

from app.domain.models import Action, Item, PriceEstimate, Recommendation

# Chaos-value thresholds. Tune these to taste once you've seen your own
# league's economy -- they're deliberately simple, named numbers, not magic
# constants buried in the logic below.
THRESHOLD_SELL_IMMEDIATELY = 50.0   # clearly above vendor/disenchant value, sell now
THRESHOLD_WORTH_LISTING = 3.0       # below this, listing fees in time aren't worth it
THRESHOLD_HOLD_CANDIDATE = 150.0    # high value + low liquidity -> consider holding
MIN_COMPARABLE_LISTINGS_FOR_HOLD = 3


@dataclass
class ClassificationInput:
    item: Item
    price: PriceEstimate
    craftable: bool = False
    build_relevant: bool = False


def classify(data: ClassificationInput) -> Recommendation:
    item, price = data.item, data.price
    reasoning: list[str] = []
    secondary: list[Action] = []

    rarity = item.rarity.lower()
    value = price.chaos_value

    # --- Currency / stackables -------------------------------------------------
    if rarity == "currency" or item.stack_size is not None:
        if value is None:
            return Recommendation(item, Action.KEEP, [], price, ["No price data for this currency/stackable; keeping until priced."])
        if value >= THRESHOLD_WORTH_LISTING:
            reasoning.append(f"Worth ~{value:.1f}c total -- sell or use directly in trades.")
            return Recommendation(item, Action.SELL, [], price, reasoning)
        reasoning.append(f"Only ~{value:.1f}c -- keep for crafting use rather than listing individually.")
        return Recommendation(item, Action.KEEP, [], price, reasoning)

    # --- Corrupted items with no identified value -------------------------------
    if item.corrupted and rarity in ("normal", "magic") and (value is None or value < THRESHOLD_WORTH_LISTING):
        reasoning.append("Corrupted base item with no notable value -- vendor it.")
        return Recommendation(item, Action.VENDOR, [], price, reasoning)

    # --- Uniques -----------------------------------------------------------------
    if rarity == "unique":
        if value is None:
            reasoning.append("Not priced by poe.ninja yet -- verify manually before discarding; unpriced doesn't mean worthless.")
            return Recommendation(item, Action.KEEP, [Action.HOLD], price, reasoning)
        if value >= THRESHOLD_HOLD_CANDIDATE and (price.listing_count or 0) < MIN_COMPARABLE_LISTINGS_FOR_HOLD:
            reasoning.append(f"High value (~{value:.1f}c) with few current listings ({price.listing_count}) -- thin market, consider holding for a better offer rather than racing to the bottom.")
            return Recommendation(item, Action.HOLD, [Action.SELL], price, reasoning)
        if value >= THRESHOLD_SELL_IMMEDIATELY:
            reasoning.append(f"High-value unique (~{value:.1f}c) -- sell promptly before the price moves.")
            return Recommendation(item, Action.SELL_IMMEDIATELY, [], price, reasoning)
        if value >= THRESHOLD_WORTH_LISTING:
            reasoning.append(f"Worth ~{value:.1f}c -- list for sale.")
            return Recommendation(item, Action.SELL, [], price, reasoning)
        reasoning.append(f"Low value (~{value:.1f}c) -- not worth the listing effort; vendor or keep if build-relevant.")
        action = Action.KEEP if data.build_relevant else Action.VENDOR
        return Recommendation(item, action, [], price, reasoning)

    # --- Rares ---------------------------------------------------------------
    if rarity == "rare":
        if data.craftable:
            reasoning.append("Has an open affix/prefix-suffix slot and a valuable existing mod combination -- see the crafting plan.")
            secondary.append(Action.SELL if (value or 0) >= THRESHOLD_WORTH_LISTING else Action.VENDOR)
            return Recommendation(item, Action.CRAFT, secondary, price, reasoning)

        if value is None:
            if item.total_explicit_count >= 4 and item.ilvl >= 70:
                reasoning.append(f"{item.total_explicit_count} explicit mods, ilvl {item.ilvl}, but no comparable listings found -- worth a manual trade-site check before disenchanting.")
                return Recommendation(item, Action.HOLD, [Action.DISENCHANT], price, reasoning)
            reasoning.append("No pricing evidence and unremarkable mods/ilvl -- disenchant for crafting materials.")
            return Recommendation(item, Action.DISENCHANT, [], price, reasoning)

        if value >= THRESHOLD_SELL_IMMEDIATELY:
            reasoning.append(f"Comparable rares sell around {value:.1f}c -- sell promptly.")
            return Recommendation(item, Action.SELL_IMMEDIATELY, [], price, reasoning)
        if value >= THRESHOLD_WORTH_LISTING:
            reasoning.append(f"Comparable value ~{value:.1f}c -- worth listing.")
            return Recommendation(item, Action.SELL, [], price, reasoning)

        reasoning.append(f"Comparable value only ~{value:.1f}c -- disenchant rather than list.")
        return Recommendation(item, Action.DISENCHANT, [], price, reasoning)

    # --- Magic / Normal bases ------------------------------------------------
    if rarity in ("magic", "normal"):
        if value is not None and value >= THRESHOLD_WORTH_LISTING:
            reasoning.append(f"Base/magic item still worth ~{value:.1f}c (e.g. a sought-after crafting base or rune-slot base) -- sell.")
            return Recommendation(item, Action.SELL, [], price, reasoning)
        if item.ilvl >= 82 and rarity == "normal":
            reasoning.append(f"ilvl {item.ilvl} normal base -- potentially a valuable high-ilvl crafting base even though unpriced; keep or check base-type demand manually.")
            return Recommendation(item, Action.KEEP, [], price, reasoning)
        reasoning.append("Low-value base/magic item -- vendor it.")
        return Recommendation(item, Action.VENDOR, [], price, reasoning)

    reasoning.append("Unrecognised category -- defaulting to keep pending manual review.")
    return Recommendation(item, Action.KEEP, [], price, reasoning)
