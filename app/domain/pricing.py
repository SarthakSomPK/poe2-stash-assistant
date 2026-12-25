"""Price estimation. Three tiers of evidence, from strongest to weakest:

1. poe.ninja economy data (currencies, uniques) -- real aggregated market
   data, high confidence.
2. The item's own trade listing price, converted to chaos via poe.ninja's
   currency rates -- this is what the player who listed it *asked* for,
   which the spec explicitly says to treat as an asking price, not a sale.
3. Trade-comparable search for unidentified-value rares -- we build a
   search from the item's own explicit-mod stat ids (taken straight off the
   item, so this is never invented) with the item's own rolled values as a
   floor, and take the spread of current listings for similar items. This
   is an estimate with real uncertainty, and is always labelled as such.

Never fabricates a number: when none of the above produce evidence, the
PriceEstimate comes back with source="none" and confidence="uncertain".
"""
import re
from typing import Optional

from app.clients.ninja_client import PriceIndex
from app.clients.trade_client import TradeClient, TradeApiError
from app.domain.models import Item, PriceEstimate

_NUMBER_RE = re.compile(r"-?\d+(?:\.\d+)?")


def _first_number(text: str) -> Optional[float]:
    match = _NUMBER_RE.search(text)
    return float(match.group()) if match else None


_NO_RATE = "The chaos exchange rate is unavailable from poe.ninja, so the value is unknown."


def _no_rate(source: str) -> PriceEstimate:
    return PriceEstimate(source=source, confidence="uncertain", notes=[_NO_RATE])


def price_from_listing(item: Item, price_index: PriceIndex) -> Optional[PriceEstimate]:
    if item.listed_price_amount is None or not item.listed_price_currency:
        return None
    if not price_index.chaos_per_primary:
        return _no_rate("listed_price")
    currency_info = price_index.lookup_currency(item.listed_price_currency)
    if currency_info is None:
        return PriceEstimate(
            source="listed_price",
            confidence="low",
            notes=[
                f"Listed for {item.listed_price_amount} {item.listed_price_currency}, "
                "but that currency isn't in poe.ninja's current overview, so it "
                "can't be converted to a common unit."
            ],
        )
    chaos_each = price_index.to_chaos(currency_info["primary_value"])
    chaos_value = round(chaos_each * item.listed_price_amount, 2)
    return PriceEstimate(
        chaos_value=chaos_value,
        divine_value=round(chaos_value / price_index.chaos_per_primary, 3) if price_index.chaos_per_primary else None,
        source="listed_price",
        confidence="medium",
        notes=[f"This is the seller's asking price ({item.listed_price_amount} {item.listed_price_currency}), not a confirmed sale."],
    )


def price_currency_or_stackable(item: Item, price_index: PriceIndex) -> Optional[PriceEstimate]:
    if item.rarity.lower() != "currency" and item.stack_size is None:
        return None
    if not price_index.chaos_per_primary:
        return _no_rate("none")
    info = price_index.lookup_currency(item.name or item.type_line)
    if info is None:
        return None
    chaos_each = price_index.to_chaos(info["primary_value"])
    stack = item.stack_size or 1
    chaos_value = round(chaos_each * stack, 2)
    return PriceEstimate(
        chaos_value=chaos_value,
        divine_value=round(chaos_value / price_index.chaos_per_primary, 3) if price_index.chaos_per_primary else None,
        source="poe.ninja",
        confidence="high",
        notes=[f"poe.ninja: {chaos_each:.2f}c each x {stack}"],
    )


def price_unique(item: Item, price_index: PriceIndex) -> Optional[PriceEstimate]:
    if item.rarity.lower() != "unique":
        return None
    info = price_index.lookup_unique(item.name, item.base_type, item.corrupted)
    if info is None:
        return PriceEstimate(
            source="none",
            confidence="uncertain",
            notes=["Not found in poe.ninja's current unique-item overview (may be too new, too rare to have listings, or a variant poe.ninja doesn't separate)."],
        )
    chaos_value = price_index.to_chaos(info["primary_value"])
    if chaos_value is None:
        return _no_rate("none")
    return PriceEstimate(
        chaos_value=chaos_value,
        divine_value=round(chaos_value / price_index.chaos_per_primary, 3) if price_index.chaos_per_primary else None,
        source="poe.ninja",
        confidence="high" if info["listing_count"] >= 5 else "medium",
        listing_count=info["listing_count"],
        notes=[f"poe.ninja, based on {info['listing_count']} current listings."],
    )


def price_rare_via_comparables(
    item: Item, trade_client: TradeClient, league: str, price_index: PriceIndex, max_mods: int = 3
) -> PriceEstimate:
    """Best-effort estimate for a rare item with no direct listing price:
    search the trade site for items of the same base with at least this
    item's own rolled values on its most significant mods, and summarise
    the cheapest comparable listings' prices.
    """
    if item.rarity.lower() != "rare":
        return PriceEstimate(source="none", confidence="uncertain", notes=["Pricing by comparables is only attempted for rare items."])

    stat_filters = []
    used_mod_texts = []
    for mod in item.explicit_mods[:max_mods]:
        if not mod.stat_ids:
            continue
        stat_id = mod.stat_ids[0]
        if stat_id.startswith("stat."):
            stat_id = stat_id.split("stat.", 1)[1]
        value = _first_number(mod.text)
        filt: dict = {"id": stat_id, "disabled": False}
        if value is not None:
            filt["value"] = {"min": value}
        stat_filters.append(filt)
        used_mod_texts.append(mod.text)

    if not stat_filters:
        return PriceEstimate(
            source="none",
            confidence="uncertain",
            notes=["Couldn't build a comparable search: no recognised stat ids on this item's mods."],
        )

    try:
        query_id, ids, total = trade_client.search_similar(
            league=league, rarity="rare", base_type=item.base_type, stat_filters=stat_filters
        )
    except TradeApiError as exc:
        return PriceEstimate(source="none", confidence="uncertain", notes=[f"Comparable search failed: {exc}"])

    if not ids:
        return PriceEstimate(
            source="trade_comparables",
            confidence="low",
            notes=[f"No current listings match similar rolls on: {', '.join(used_mod_texts)}. Likely a rare combination -- check manually before assuming low value."],
        )

    sample_ids = ids[:10]
    try:
        fetched = trade_client.fetch_items(query_id, sample_ids)
    except TradeApiError as exc:
        return PriceEstimate(source="trade_comparables", confidence="low", comparable_ids=sample_ids, notes=[f"Found {total} comparables but couldn't fetch prices: {exc}"])

    if not price_index.chaos_per_primary:
        return _no_rate("trade_comparables")

    chaos_prices = []
    for entry in fetched:
        price = (entry.get("listing") or {}).get("price") or {}
        amount, currency = price.get("amount"), price.get("currency")
        if amount is None or not currency:
            continue
        currency_info = price_index.lookup_currency(currency)
        if currency_info is None:
            continue
        chaos_each = price_index.to_chaos(currency_info["primary_value"])
        chaos_prices.append(chaos_each * amount)

    if not chaos_prices:
        return PriceEstimate(
            source="trade_comparables",
            confidence="low",
            comparable_ids=sample_ids,
            notes=[f"Found {total} similar items but none had a convertible price; check the trade site manually."],
        )

    chaos_prices.sort()
    median = chaos_prices[len(chaos_prices) // 2]
    return PriceEstimate(
        chaos_value=round(median, 2),
        divine_value=round(median / price_index.chaos_per_primary, 3) if price_index.chaos_per_primary else None,
        source="trade_comparables",
        confidence="medium" if len(chaos_prices) >= 4 else "low",
        listing_count=total,
        comparable_ids=sample_ids,
        notes=[
            f"Median of the {len(chaos_prices)} cheapest of {total} items on the same base with at least these rolls: {', '.join(used_mod_texts)}.",
            "This is an estimate from comparable listings, not a guaranteed sale price.",
        ],
    )


def estimate_price(
    item: Item, price_index: PriceIndex, trade_client: Optional[TradeClient] = None, league: Optional[str] = None
) -> PriceEstimate:
    for estimator in (price_currency_or_stackable, price_unique):
        result = estimator(item, price_index)
        if result is not None:
            return result

    listing_estimate = price_from_listing(item, price_index)
    if listing_estimate is not None and listing_estimate.chaos_value is not None:
        return listing_estimate

    if item.rarity.lower() == "rare" and trade_client is not None and league:
        comparable_estimate = price_rare_via_comparables(item, trade_client, league, price_index)
        if comparable_estimate.chaos_value is not None:
            return comparable_estimate
        if listing_estimate is not None:
            return listing_estimate
        return comparable_estimate

    if listing_estimate is not None:
        return listing_estimate

    return PriceEstimate(source="none", confidence="uncertain", notes=["No pricing evidence available for this item."])
