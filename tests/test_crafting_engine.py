import math

import app.domain.mod_data as mod_data
from app.domain.crafting_engine import (
    CraftItemState,
    RolledMod,
    expected_attempts,
    simulate_add_mod,
    simulate_annulment,
    simulate_divine,
    worst_case_attempts,
)

FAKE_POOL = {
    "body_armour": {
        "prefix": [
            {"id": "life1", "text": "+60 to maximum Life", "generation_type": "prefix", "groups": ["Life"], "required_level": 1, "stats": [], "name": None},
            {"id": "arm1", "text": "+50 to Armour", "generation_type": "prefix", "groups": ["IncreasedArmour"], "required_level": 1, "stats": [], "name": None},
            {"id": "phys1", "text": "+10% Physical Damage Reduction", "generation_type": "prefix", "groups": ["PhysReduction"], "required_level": 1, "stats": [], "name": None},
            {"id": "phys2", "text": "+15% Physical Damage Reduction", "generation_type": "prefix", "groups": ["PhysReduction"], "required_level": 50, "stats": [], "name": None},
        ],
        "suffix": [
            {"id": "res_fire1", "text": "+20% to Fire Resistance", "generation_type": "suffix", "groups": ["FireResistance"], "required_level": 1, "stats": [], "name": None},
            {"id": "flat_mana", "text": "+30 to maximum Mana", "generation_type": "suffix", "groups": ["Mana"], "required_level": 1, "stats": [], "name": None},
        ],
    }
}


def patch_pool(monkeypatch):
    monkeypatch.setattr(mod_data, "_load_mod_pool", lambda: FAKE_POOL)


def make_state(prefixes=None, suffixes=None, ilvl=90):
    return CraftItemState(
        base_type="Gilded Hauberk", tags=["body_armour"], ilvl=ilvl, rarity="Rare",
        prefixes=prefixes or [], suffixes=suffixes or [],
    )


def test_expected_attempts_matches_geometric_mean():
    assert expected_attempts(0.25) == 4.0
    assert expected_attempts(0.0) is None
    assert expected_attempts(1.0) == 1.0


def test_worst_case_attempts_is_higher_than_expected():
    p = 0.2
    expected = expected_attempts(p)
    worst = worst_case_attempts(p)
    assert worst > expected  # 95th percentile needs more tries than the mean


def test_simulate_add_mod_without_target_classifies_by_priority(monkeypatch, price_index):
    patch_pool(monkeypatch)
    state = make_state()
    result = simulate_add_mod(state, "Exalted Orb", price_index, priority_keywords=["life", "resistance"])
    labels = {b.label for b in result.branches}
    assert labels == {"Acceptable", "Filler"}
    total_p = sum(b.probability for b in result.branches)
    assert math.isclose(total_p, 1.0, abs_tol=0.01)


def test_simulate_add_mod_with_target_computes_exact_pool_odds(monkeypatch, price_index):
    patch_pool(monkeypatch)
    state = make_state()  # all 6 mods eligible at ilvl 90, both slot types open
    result = simulate_add_mod(state, "Exalted Orb", price_index, target_mod_id="life1")
    ideal = next(b for b in result.branches if b.label == "Ideal")
    assert math.isclose(ideal.probability, 1 / 6, abs_tol=0.001)
    assert result.expected_attempts_for_target == round(6.0, 2)


def test_simulate_add_mod_target_not_eligible_is_impossible(monkeypatch, price_index):
    patch_pool(monkeypatch)
    state = make_state(ilvl=10)  # phys2 needs ilvl 50
    result = simulate_add_mod(state, "Exalted Orb", price_index, target_mod_id="phys2")
    assert result.branches[0].label == "Impossible"
    assert result.expected_attempts_for_target is None


def test_simulate_add_mod_respects_occupied_groups(monkeypatch, price_index):
    patch_pool(monkeypatch)
    existing_life = RolledMod(mod_id="life1", text="+60 to maximum Life", groups=["Life"], generation_type="prefix")
    state = make_state(prefixes=[existing_life])
    result = simulate_add_mod(state, "Exalted Orb", price_index, target_mod_id="life1")
    # life1's group is already occupied -> not in the eligible pool anymore
    assert result.branches[0].label == "Impossible"


def test_simulate_add_mod_no_open_slots_is_empty(monkeypatch, price_index):
    patch_pool(monkeypatch)
    full_prefixes = [
        RolledMod(mod_id="life1", text="x", groups=["Life"], generation_type="prefix"),
        RolledMod(mod_id="arm1", text="x", groups=["IncreasedArmour"], generation_type="prefix"),
        RolledMod(mod_id="phys1", text="x", groups=["PhysReduction"], generation_type="prefix"),
    ]
    full_suffixes = [
        RolledMod(mod_id="res_fire1", text="x", groups=["FireResistance"], generation_type="suffix"),
        RolledMod(mod_id="flat_mana", text="x", groups=["Mana"], generation_type="suffix"),
        RolledMod(mod_id="extra", text="x", groups=["Extra"], generation_type="suffix"),
    ]
    state = make_state(prefixes=full_prefixes, suffixes=full_suffixes)
    result = simulate_add_mod(state, "Exalted Orb", price_index)
    assert result.branches == []
    assert "nothing can be added" in result.notes[0]


def test_simulate_annulment_exact_odds_over_current_mods(price_index):
    mods = [
        RolledMod(mod_id="life1", text="+60 to maximum Life", groups=["Life"], generation_type="prefix"),
        RolledMod(mod_id="res_fire1", text="+20% to Fire Resistance", groups=["FireResistance"], generation_type="suffix"),
    ]
    state = make_state(prefixes=[mods[0]], suffixes=[mods[1]])
    result = simulate_annulment(state, price_index)
    assert len(result.branches) == 2
    for b in result.branches:
        assert math.isclose(b.probability, 0.5)


def test_simulate_annulment_no_mods(price_index):
    state = make_state()
    result = simulate_annulment(state, price_index)
    assert result.branches == []


def test_simulate_divine_is_deterministic_single_branch(price_index):
    state = make_state()
    result = simulate_divine(state, price_index)
    assert len(result.branches) == 1
    assert result.branches[0].probability == 1.0
