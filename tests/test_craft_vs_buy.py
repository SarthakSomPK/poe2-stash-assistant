"""Tests for craft-vs-buy: engine cost vs trade price, never a silent price."""
from app.builds.craft_vs_buy import compare_craft_vs_buy
from app.builds.targets import TargetMod
from app.clients.trade_client import TradeApiError
from app.domain.models import Item, ModLine
from app.clients.ninja_client import PriceIndex


def _item(mod_texts, listed_amount=None, listed_currency=None, rarity="Rare"):
    explicit_mods = [ModLine(text=t) for t in mod_texts]
    return Item(
        id="i1", name="Ring of Fire", type_line="Ring of Fire", base_type="Ring",
        rarity=rarity, identified=True, ilvl=82, corrupted=False, quality=None,
        sockets=0, stack_size=None, implicit_mods=[], explicit_mods=explicit_mods,
        note=None, icon=None,
        listed_price_amount=listed_amount, listed_price_currency=listed_currency,
    )


def _price_index():
    idx = PriceIndex()
    idx.chaos_per_primary = 20.0
    idx.name_to_id = {"chaos orb": "chaos", "divine orb": "divine"}
    idx.add_currency("chaos", primary_value=0.05, primary_currency="divine", category="Currency")
    idx.add_currency("divine", primary_value=1.0, primary_currency="divine", category="Currency")
    return idx


class FailingTradeClient:
    def search_similar(self, *a, **k):
        raise TradeApiError(502, "the trade site is down")
    def fetch_items(self, *a, **k):
        raise TradeApiError(502, "the trade site is down")


# Two targets, only one is on the item, so the price comparison actually runs.
_TARGETS = [TargetMod(id="", text="+40 to maximum Life"), TargetMod(id="", text="+30% to Cold Resistance")]


def test_known_listing_price_buy_when_cheaper_than_craft():
    item = _item(["+40 to maximum Life"], listed_amount=30, listed_currency="chaos orb")
    res = compare_craft_vs_buy(item, _TARGETS, _price_index(), None, "Standard", craft_cost_chaos=100)
    assert res.trade_price_chaos == 30.0
    assert res.price_source == "listed_price"
    assert res.targets_met == 1 and res.targets_total == 2
    assert res.recommendation == "buy"
    assert "30" in res.reason and "100" in res.reason


def test_known_listing_price_craft_when_cheaper():
    item = _item(["+40 to maximum Life"], listed_amount=200, listed_currency="chaos orb")
    res = compare_craft_vs_buy(item, _TARGETS, _price_index(), None, "Standard", craft_cost_chaos=100)
    assert res.trade_price_chaos == 200.0
    assert res.recommendation == "craft"


def test_unknown_price_is_never_a_silent_default():
    item = _item(["+40 to maximum Life"])  # no listing, no trade client
    res = compare_craft_vs_buy(item, _TARGETS, _price_index(), None, "Standard", craft_cost_chaos=100)
    assert res.trade_price_chaos is None
    assert res.price_source == "none"
    assert res.recommendation == "craft"  # engine cost known; no listing to compare against
    assert res.price_notes  # a reason is stated


def test_both_craft_cost_and_price_unknown():
    item = _item(["+40 to maximum Life"])  # no listing, no trade client
    res = compare_craft_vs_buy(item, _TARGETS, _price_index(), None, "Standard", craft_cost_chaos=None)
    assert res.trade_price_chaos is None
    assert res.price_source == "none"
    assert res.recommendation == "unknown"
    assert res.price_notes


def test_failed_trade_price_is_stated_not_defaulted():
    item = _item(["+40 to maximum Life"])  # rare, no listing -> comparables path
    item.explicit_mods[0].stat_ids = ["stat.fire_resistance"]  # so a search is attempted
    res = compare_craft_vs_buy(item, _TARGETS, _price_index(), FailingTradeClient(), "Standard", craft_cost_chaos=100)
    assert res.trade_price_chaos is None
    assert res.recommendation == "craft"
    assert "trade site is down" in res.price_notes


def test_item_already_meets_all_targets_is_kept():
    item = _item(["+40 to maximum Life", "+30% to Cold Resistance"])
    res = compare_craft_vs_buy(item, _TARGETS, _price_index(), None, "Standard", craft_cost_chaos=100)
    assert res.targets_met == 2 and res.targets_total == 2
    assert res.recommendation == "craft"
    assert "Already meets all targets" in res.reason
