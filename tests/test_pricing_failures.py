"""Missing price data must read as unknown, never as 1.0 or 0."""
from unittest import mock

import pytest
import requests

from app.builds import routes
from app.clients.ninja_client import NinjaClient, PriceIndex
from app.domain.models import Item
from app.domain.pricing import price_currency_or_stackable


def _index(monkeypatch, rates, value=1.0):
    data = {"core": {"rates": rates, "items": [{"id": "x", "name": "X Orb"}]},
            "lines": [{"id": "x", "primaryValue": value}]}
    monkeypatch.setattr(NinjaClient, "currency_overview", lambda *a: data)
    monkeypatch.setattr(NinjaClient, "item_overview", lambda *a: {"lines": [{"name": "U", "baseType": "B"}]})
    return NinjaClient().build_price_index("L")


def test_missing_rate_is_unknown_not_one(monkeypatch):
    index = _index(monkeypatch, {})
    assert index.chaos_per_primary is None
    assert index.chaos_per_unit("X Orb") is None
    assert PriceIndex().chaos_per_primary is None


def test_missing_rate_gives_no_value_and_says_so(monkeypatch):
    item = Item.__new__(Item)
    item.rarity, item.stack_size, item.name, item.type_line = "Currency", 3, "X Orb", "X Orb"
    estimate = price_currency_or_stackable(item, _index(monkeypatch, {}))
    assert estimate.chaos_value is None and estimate.divine_value is None
    assert "unavailable" in estimate.notes[0]


def test_unpriced_entries_are_unknown_not_zero(monkeypatch):
    index = _index(monkeypatch, {"chaos": 20}, value=0)
    assert index.lookup_currency("X Orb") is None
    assert index.lookup_unique("U", "B") is None


def _lookup(failed=(), load_failed=False, raises=None):
    index = PriceIndex()
    index.failed_categories, index.load_failed = list(failed), load_failed
    ninja = mock.Mock()
    ninja.build_price_index.return_value = index
    ninja.build_price_index.side_effect = raises
    unsupported = []
    with mock.patch("app.builds.routes.NinjaClient", return_value=ninja):
        return routes._price_lookup("L", unsupported), unsupported


@pytest.mark.parametrize("kwargs", [
    {"load_failed": True, "failed": ["Currency"]},
    {"raises": requests.ConnectionError("down")},
])
def test_failed_load_says_costs_are_unknown(kwargs):
    lookup, unsupported = _lookup(**kwargs)
    assert lookup is None
    assert unsupported == ["poe.ninja prices could not be loaded, so costs are unknown."]


def test_partial_load_names_the_missing_categories():
    lookup, unsupported = _lookup(failed=["UniqueArmours", "UniqueWeapons"])
    assert lookup("U", "B") is None
    assert unsupported == ["poe.ninja prices are missing for: UniqueArmours, UniqueWeapons."]


def test_full_load_adds_no_message():
    lookup, unsupported = _lookup()
    assert lookup is not None and unsupported == []
