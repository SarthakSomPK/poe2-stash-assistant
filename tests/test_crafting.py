from app.clients.ninja_client import PriceIndex
from app.domain.crafting import build_crafting_plan, is_craftable_candidate, open_affix_slots
from app.domain.item_parser import parse_fetch_entry


def test_open_affix_slots_counts_remaining(sample_entries):
    item = parse_fetch_entry(sample_entries[0])  # 3 explicit mods
    assert open_affix_slots(item) == 3


def test_open_affix_slots_zero_when_full(sample_entries):
    item = parse_fetch_entry(sample_entries[4])  # 6 explicit mods (full)
    assert open_affix_slots(item) == 0


def test_corrupted_item_has_zero_open_slots(sample_entries):
    item = parse_fetch_entry(sample_entries[0])
    item.corrupted = True
    assert open_affix_slots(item) == 0


def test_craftable_candidate_true_for_cheap_rare_with_open_slot(sample_entries):
    item = parse_fetch_entry(sample_entries[0])
    assert is_craftable_candidate(item, current_chaos_value=10.0) is True


def test_craftable_candidate_false_for_expensive_item(sample_entries):
    item = parse_fetch_entry(sample_entries[0])
    assert is_craftable_candidate(item, current_chaos_value=500.0) is False


def test_craftable_candidate_false_for_full_item(sample_entries):
    item = parse_fetch_entry(sample_entries[4])
    assert is_craftable_candidate(item, current_chaos_value=1.0) is False


def test_build_crafting_plan_produces_three_strategies(sample_entries, price_index):
    item = parse_fetch_entry(sample_entries[0])
    plan = build_crafting_plan(item, current_chaos_value=10.0, price_index=price_index)
    assert plan.worth_crafting is True
    assert len(plan.strategies) == 3
    names = [s.name for s in plan.strategies]
    assert names == ["Budget", "Balanced", "High-End"]
    for strategy in plan.strategies:
        assert strategy.currency_cost_chaos is None or strategy.currency_cost_chaos >= 0
        assert strategy.steps
        # Never a fabricated numeric success rate -- always a qualitative string.
        assert isinstance(strategy.success_probability, str)
        assert not strategy.success_probability.replace(".", "").isdigit()


def test_build_crafting_plan_not_worth_it_when_full(sample_entries, price_index):
    item = parse_fetch_entry(sample_entries[4])
    plan = build_crafting_plan(item, current_chaos_value=1.0, price_index=price_index)
    assert plan.worth_crafting is False
    assert plan.strategies == []


def _strategies(entry, index):
    plan = build_crafting_plan(parse_fetch_entry(entry), current_chaos_value=10.0, price_index=index)
    return {s.name: s for s in plan.strategies}


def test_essence_has_no_single_price_so_the_cost_is_unknown(sample_entries, price_index):
    by_name = _strategies(sample_entries[0], price_index)
    assert by_name["Budget"].currency_cost_chaos == 3.0  # 3 open slots x 1 chaos per Exalted
    for name in ("Balanced", "High-End"):
        assert by_name[name].currency_cost_chaos is None
        assert "No poe.ninja price for Essence, so the cost is unknown." in by_name[name].notes


def test_no_prices_at_all_names_each_missing_currency(sample_entries):
    by_name = _strategies(sample_entries[0], PriceIndex())
    assert all(s.currency_cost_chaos is None for s in by_name.values())
    assert "No poe.ninja price for Exalted Orb, so the cost is unknown." in by_name["Budget"].notes
    assert "No poe.ninja price for Essence and Exalted Orb, so the cost is unknown." in by_name["Balanced"].notes
    assert "No poe.ninja price for Essence, Chaos Orb and Divine Orb, so the cost is unknown." in by_name["High-End"].notes


def test_known_prices_give_a_cost_and_no_note(sample_entries, price_index):
    price_index.add_currency("essence", primary_value=0.25, primary_currency="divine", category="Essences")
    by_name = _strategies(sample_entries[0], price_index)
    assert by_name["Balanced"].currency_cost_chaos == 7.0  # 5 Essence + 2 x 1 Exalted
    assert by_name["High-End"].currency_cost_chaos == 32.0  # 2 x 5 Essence + 2 x 1 Chaos + 20 Divine
    assert not any("unknown" in n for s in by_name.values() for n in s.notes)
