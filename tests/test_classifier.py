from app.domain.classifier import ClassificationInput, classify
from app.domain.item_parser import parse_fetch_entry
from app.domain.models import Action, PriceEstimate


def test_high_value_rare_sells_immediately(sample_entries):
    item = parse_fetch_entry(sample_entries[0])
    price = PriceEstimate(chaos_value=120, source="listed_price", confidence="medium")
    rec = classify(ClassificationInput(item=item, price=price))
    assert rec.primary_action == Action.SELL_IMMEDIATELY


def test_low_value_rare_is_disenchanted(sample_entries):
    item = parse_fetch_entry(sample_entries[0])
    price = PriceEstimate(chaos_value=1.0, source="trade_comparables", confidence="low")
    rec = classify(ClassificationInput(item=item, price=price))
    assert rec.primary_action == Action.DISENCHANT


def test_unpriced_rare_with_many_mods_holds_for_manual_check(sample_entries):
    item = parse_fetch_entry(sample_entries[4])  # 6 explicit mods, ilvl 60 -- below ilvl 70 gate
    item.ilvl = 75
    price = PriceEstimate(chaos_value=None, source="none", confidence="uncertain")
    rec = classify(ClassificationInput(item=item, price=price))
    assert rec.primary_action == Action.HOLD


def test_craftable_rare_recommends_craft(sample_entries):
    item = parse_fetch_entry(sample_entries[0])  # 3 explicit mods -> 3 open slots
    price = PriceEstimate(chaos_value=20, source="listed_price", confidence="medium")
    rec = classify(ClassificationInput(item=item, price=price, craftable=True))
    assert rec.primary_action == Action.CRAFT


def test_currency_below_threshold_is_kept(sample_entries):
    item = parse_fetch_entry(sample_entries[1])
    price = PriceEstimate(chaos_value=1.0, source="poe.ninja", confidence="high")
    rec = classify(ClassificationInput(item=item, price=price))
    assert rec.primary_action == Action.KEEP


def test_currency_above_threshold_is_sold(sample_entries):
    item = parse_fetch_entry(sample_entries[1])
    price = PriceEstimate(chaos_value=50.0, source="poe.ninja", confidence="high")
    rec = classify(ClassificationInput(item=item, price=price))
    assert rec.primary_action == Action.SELL


def test_unique_with_thin_market_is_held(sample_entries):
    item = parse_fetch_entry(sample_entries[2])
    price = PriceEstimate(chaos_value=200, source="poe.ninja", confidence="medium", listing_count=1)
    rec = classify(ClassificationInput(item=item, price=price))
    assert rec.primary_action == Action.HOLD


def test_low_value_normal_item_is_vendored(sample_entries):
    item = parse_fetch_entry(sample_entries[3])
    price = PriceEstimate(chaos_value=None, source="none", confidence="uncertain")
    rec = classify(ClassificationInput(item=item, price=price))
    assert rec.primary_action == Action.VENDOR
