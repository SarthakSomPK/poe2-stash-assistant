"""Regression test for the core.rates -> chaos_per_primary conversion.

This caught a real bug during manual end-to-end testing: core.rates is
already "units of X per 1 divine" (e.g. {"chaos": 19.15} meaning 1 divine =
19.15 chaos), not the other way round, so it must be used directly rather
than inverted. Confirmed against a live poe.ninja response on 2026-12-19.
"""
import app.clients.ninja_client as ninja_client_module
from app.clients.ninja_client import NinjaClient


CURRENCY_OVERVIEW_RESPONSE = {
    "core": {
        "primary": "divine",
        "rates": {"chaos": 19.15, "exalted": 267.5},
        "items": [
            {"id": "divine", "name": "Divine Orb"},
            {"id": "chaos", "name": "Chaos Orb"},
            {"id": "exalted", "name": "Exalted Orb"},
        ],
    },
    "lines": [
        {"id": "divine", "primaryValue": 1.0},
        {"id": "chaos", "primaryValue": 0.05222},
        {"id": "exalted", "primaryValue": 0.00374},
    ],
}


def test_build_price_index_derives_correct_chaos_per_primary(monkeypatch):
    client = NinjaClient()

    def fake_currency_overview(self, league, item_type):
        if item_type == "Currency":
            return CURRENCY_OVERVIEW_RESPONSE
        return {"core": {}, "lines": []}

    def fake_item_overview(self, league, item_type):
        return {"lines": []}

    monkeypatch.setattr(ninja_client_module.NinjaClient, "currency_overview", fake_currency_overview)
    monkeypatch.setattr(ninja_client_module.NinjaClient, "item_overview", fake_item_overview)

    index = client.build_price_index("Some League")

    # 1 divine should equal ~19.15 chaos, not ~0.052.
    assert abs(index.chaos_per_primary - 19.15) < 0.01

    chaos_info = index.lookup_currency("Chaos Orb")
    assert index.to_chaos(chaos_info["primary_value"]) == 1.0  # sanity: 1 chaos = 1 chaos

    divine_info = index.lookup_currency("Divine Orb")
    assert abs(index.to_chaos(divine_info["primary_value"]) - 19.15) < 0.01  # 1 divine = ~19.15 chaos


def _flaky_index(monkeypatch, fails):
    """Build an index where the categories for which `fails(type)` is true answer with an HTTP error."""
    def fetch(self, league, item_type):
        if fails(item_type):
            raise requests.HTTPError("503 Server Error")
        return CURRENCY_OVERVIEW_RESPONSE if item_type == "Currency" else {"core": {}, "lines": []}

    monkeypatch.setattr(NinjaClient, "currency_overview", fetch)
    monkeypatch.setattr(NinjaClient, "item_overview", fetch)
    return NinjaClient().build_price_index("L")


def test_successful_load_reports_no_failures(monkeypatch):
    index = _flaky_index(monkeypatch, lambda t: False)
    assert index.failed_categories == [] and index.load_failed is False


def test_every_category_failing_is_a_failed_load(monkeypatch):
    index = _flaky_index(monkeypatch, lambda t: True)
    assert index.load_failed is True
    assert index.failed_categories == NINJA_EXCHANGE_OVERVIEW_TYPES + NINJA_ITEM_OVERVIEW_TYPES


def test_losing_the_exchange_rate_is_a_failed_load(monkeypatch):
    index = _flaky_index(monkeypatch, lambda t: t == "Currency")
    assert index.load_failed is True and index.failed_categories == ["Currency"]


def test_one_other_category_failing_is_partial(monkeypatch):
    index = _flaky_index(monkeypatch, lambda t: t == "UniqueArmours")
    assert index.load_failed is False and index.failed_categories == ["UniqueArmours"]


def test_failed_fetch_is_not_cached(monkeypatch):
    stored = {}
    monkeypatch.setattr(ninja_client_module.cache, "get", lambda key, ttl_seconds=None: stored.get(key))
    monkeypatch.setattr(ninja_client_module.cache, "put", stored.__setitem__)
    monkeypatch.setattr(ninja_client_module, "_MIN_GAP_SECONDS", 0)
    response = mock.Mock()
    response.raise_for_status.side_effect = requests.HTTPError("503")
    session = mock.Mock(headers={})
    session.get.return_value = response

    assert NinjaClient(session).build_price_index("L").load_failed is True
    assert stored == {}
