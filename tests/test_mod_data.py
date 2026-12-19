import app.domain.mod_data as mod_data

FAKE_POOL = {
    "body_armour": {
        "prefix": [
            {"id": "life1", "name": "of the Whale", "text": "+60 to maximum Life", "generation_type": "prefix", "groups": ["Life"], "required_level": 1, "stats": []},
            {"id": "life2", "name": "of the Leviathan", "text": "+90 to maximum Life", "generation_type": "prefix", "groups": ["Life"], "required_level": 40, "stats": []},
            {"id": "arm1", "name": "of the Fortress", "text": "+50 to Armour", "generation_type": "prefix", "groups": ["IncreasedArmour"], "required_level": 1, "stats": []},
        ],
        "suffix": [
            {"id": "res_fire1", "name": "of Embers", "text": "+20% to Fire Resistance", "generation_type": "suffix", "groups": ["FireResistance"], "required_level": 1, "stats": []},
            {"id": "res_cold1", "name": "of Frost", "text": "+20% to Cold Resistance", "generation_type": "suffix", "groups": ["ColdResistance"], "required_level": 1, "stats": []},
        ],
    }
}

FAKE_BASE_TYPES = {
    "Gilded Hauberk": {"item_class": "Body Armour", "tags": ["body_armour", "str_armour", "armour"], "required_level": 65, "implicits": []},
}


def test_eligible_mods_respects_ilvl(monkeypatch):
    monkeypatch.setattr(mod_data, "_load_mod_pool", lambda: FAKE_POOL)
    eligible = mod_data.eligible_mods(["body_armour"], ilvl=20, generation_type="prefix", occupied_groups=set())
    ids = {m.id for m in eligible}
    assert ids == {"life1", "arm1"}  # life2 needs ilvl 40


def test_eligible_mods_excludes_occupied_groups(monkeypatch):
    monkeypatch.setattr(mod_data, "_load_mod_pool", lambda: FAKE_POOL)
    eligible = mod_data.eligible_mods(["body_armour"], ilvl=90, generation_type="prefix", occupied_groups={"Life"})
    ids = {m.id for m in eligible}
    assert ids == {"arm1"}  # both life mods excluded, only one other group left


def test_eligible_mods_unknown_tag_returns_empty(monkeypatch):
    monkeypatch.setattr(mod_data, "_load_mod_pool", lambda: FAKE_POOL)
    eligible = mod_data.eligible_mods(["nonexistent_tag"], ilvl=90, generation_type="prefix", occupied_groups=set())
    assert eligible == []


def test_find_mod_by_text(monkeypatch):
    monkeypatch.setattr(mod_data, "_load_mod_pool", lambda: FAKE_POOL)
    found = mod_data.find_mod_by_text(["body_armour"], ilvl=90, query="fire resistance")
    assert found is not None
    assert found.id == "res_fire1"


FAKE_TIERED_POOL = {
    "body_armour": {
        "prefix": [
            {"id": "arm_t1", "text": "+(16-27) to [Armour|Armour]", "generation_type": "prefix", "groups": ["IncreasedArmour"], "required_level": 1, "stats": []},
            {"id": "arm_t2", "text": "+(57-77) to [Armour|Armour]", "generation_type": "prefix", "groups": ["IncreasedArmour"], "required_level": 33, "stats": []},
        ],
        "suffix": [],
    }
}


def test_normalize_mod_text_strips_numbers_and_rich_text_brackets():
    assert mod_data.normalize_mod_text("12% increased [CriticalDamageBonus|Critical Damage Bonus]") == "increased critical damage bonus"
    assert mod_data.normalize_mod_text("+(16-27) to [Armour|Armour]") == "to armour"
    assert mod_data.normalize_mod_text("+24 to [Armour|Armour]") == "to armour"


def test_match_item_mod_disambiguates_tiers_by_resolved_value(monkeypatch):
    monkeypatch.setattr(mod_data, "_load_mod_pool", lambda: FAKE_TIERED_POOL)
    low_tier = mod_data.match_item_mod(["body_armour"], "+20 to Armour")
    high_tier = mod_data.match_item_mod(["body_armour"], "+70 to Armour")
    assert low_tier.id == "arm_t1"
    assert high_tier.id == "arm_t2"


def test_match_item_mod_returns_none_when_nothing_lines_up(monkeypatch):
    monkeypatch.setattr(mod_data, "_load_mod_pool", lambda: FAKE_TIERED_POOL)
    assert mod_data.match_item_mod(["body_armour"], "this stat does not exist") is None
