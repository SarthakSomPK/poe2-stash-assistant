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
        assert strategy.currency_cost_chaos >= 0
        assert strategy.steps
        # Never a fabricated numeric success rate -- always a qualitative string.
        assert isinstance(strategy.success_probability, str)
        assert not strategy.success_probability.replace(".", "").isdigit()


def test_build_crafting_plan_not_worth_it_when_full(sample_entries, price_index):
    item = parse_fetch_entry(sample_entries[4])
    plan = build_crafting_plan(item, current_chaos_value=1.0, price_index=price_index)
    assert plan.worth_crafting is False
    assert plan.strategies == []
