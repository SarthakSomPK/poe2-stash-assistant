from app.domain.item_parser import parse_fetch_entry
from app.domain.pricing import (
    estimate_price,
    price_currency_or_stackable,
    price_from_listing,
    price_unique,
)


def test_price_currency_stack(sample_entries, price_index):
    item = parse_fetch_entry(sample_entries[1])  # 12x Exalted Orb
    estimate = price_currency_or_stackable(item, price_index)
    assert estimate is not None
    assert estimate.source == "poe.ninja"
    assert estimate.confidence == "high"
    # 12 * (0.05 divine * 20 chaos/divine) = 12 chaos
    assert estimate.chaos_value == 12.0


def test_price_unique_found(sample_entries, price_index):
    item = parse_fetch_entry(sample_entries[2])
    estimate = price_unique(item, price_index)
    assert estimate is not None
    assert estimate.chaos_value == 16.0  # 0.8 divine * 20 chaos/divine
    assert estimate.listing_count == 12


def test_price_unique_not_found(sample_entries, price_index):
    item = parse_fetch_entry(sample_entries[2])
    item.name = "Some Unlisted Unique"
    estimate = price_unique(item, price_index)
    assert estimate.source == "none"
    assert estimate.confidence == "uncertain"


def test_price_from_listing_known_currency(sample_entries, price_index):
    item = parse_fetch_entry(sample_entries[0])  # listed for 5 exalted
    estimate = price_from_listing(item, price_index)
    assert estimate.chaos_value == 5.0  # 5 * 0.05 divine * 20 chaos/divine = 5 chaos
    assert estimate.source == "listed_price"


def test_price_from_listing_unknown_currency(sample_entries, price_index):
    item = parse_fetch_entry(sample_entries[0])
    item.listed_price_currency = "some-made-up-currency"
    estimate = price_from_listing(item, price_index)
    assert estimate.chaos_value is None
    assert estimate.confidence == "low"


def test_estimate_price_prefers_poe_ninja_for_currency(sample_entries, price_index):
    item = parse_fetch_entry(sample_entries[1])
    estimate = estimate_price(item, price_index)
    assert estimate.source == "poe.ninja"


def test_estimate_price_no_evidence_for_unpriced_rare(sample_entries, price_index):
    item = parse_fetch_entry(sample_entries[4])  # no note, no trade client passed
    estimate = estimate_price(item, price_index)
    assert estimate.chaos_value is None
    assert estimate.confidence == "uncertain"
