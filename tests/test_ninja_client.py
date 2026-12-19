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
