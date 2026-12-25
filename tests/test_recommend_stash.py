"""Tests for scoring scanned stash items against per-slot targets."""
from app.builds.recommend_stash import (
    NO_MATCH,
    NO_TARGETS,
    recommend_stash_item,
    slot_for_item,
)
from app.builds.targets import (
    TargetMod,
    TargetStore,
    TargetTier,
)
from app.domain.character import CharacterProfile
from app.domain.models import Item, ModLine


def _item(mod_texts, slot="", **overrides):
    mods = [ModLine(text=t) for t in mod_texts]
    data = dict(
        id="i1", name="Ring of Fire", type_line="Ring of Fire", base_type="Ring",
        rarity="Rare", identified=True, ilvl=82, corrupted=False, quality=None,
        sockets=0, stack_size=None, implicit_mods=[], explicit_mods=mods,
        note=None, icon=None,
    )
    data.update(overrides)
    return Item(**data)


def test_matched_targets_score_by_tier(tmp_path):
    store = TargetStore(path=tmp_path / "t.json")
    store.add_target("Ring", TargetTier.MANDATORY, "", "+40 to maximum Life")
    store.add_target("Ring", TargetTier.DESIRABLE, "", "+30% to Cold Resistance")
    item = _item(["+40 to maximum Life", "+30% to Cold Resistance"])
    rec = recommend_stash_item(item, "Ring", store)
    assert rec.slot == "Ring"
    assert rec.score == 5 + 3  # mandatory + desirable
    assert {m.mod.text for m in rec.matched} == {"+40 to maximum Life", "+30% to Cold Resistance"}
    assert rec.tier == TargetTier.MANDATORY  # all mandatory covered
    assert "Matched 2 target mod(s)" in rec.reason


def test_priority_keyword_boost(tmp_path):
    store = TargetStore(path=tmp_path / "t.json")
    store.add_target("Body Armour", TargetTier.DESIRABLE, "", "+65 to maximum Life")
    # Strength class -> "life" is a priority keyword -> bonus
    character = CharacterProfile(class_name="Warrior")
    item = _item(["+65 to maximum Life"], base_type="Hauberk")
    rec = recommend_stash_item(item, "Body Armour", store, character=character)
    assert rec.priority_hits == 1
    assert rec.score == 3 + 0.5  # desirable weight + priority bonus
    assert "Priority keywords for Warrior boosted the score" in rec.reason


def test_missing_mandatory_reported(tmp_path):
    store = TargetStore(path=tmp_path / "t.json")
    store.add_target("Ring", TargetTier.MANDATORY, "", "+40 to maximum Life")
    item = _item(["+30% to Cold Resistance"])
    rec = recommend_stash_item(item, "Ring", store)
    assert rec.matched == []
    assert rec.missing_mandatory[0].text == "+40 to maximum Life"
    assert "Missing mandatory" in rec.reason


def test_no_targets_for_slot(tmp_path):
    store = TargetStore(path=tmp_path / "t.json")
    item = _item(["+40 to maximum Life"])
    rec = recommend_stash_item(item, "Ring", store)
    assert rec.reason == NO_TARGETS or NO_TARGETS in rec.reason
    assert rec.score == 0


def test_no_match_returns_no_match(tmp_path):
    store = TargetStore(path=tmp_path / "t.json")
    store.add_target("Ring", TargetTier.DESIRABLE, "", "+40 to maximum Life")
    item = _item(["+30% to Cold Resistance"])
    rec = recommend_stash_item(item, "Ring", store)
    assert rec.verdict == NO_MATCH
    assert rec.tier is None


def test_unwanted_mod_affects_verdict(tmp_path):
    store = TargetStore(path=tmp_path / "t.json")
    store.add_target("Ring", TargetTier.DESIRABLE, "", "+40 to maximum Life")
    store.add_target("Ring", TargetTier.UNWANTED, "", "+X to Thorns")
    item = _item(["+40 to maximum Life", "+X to Thorns"])
    rec = recommend_stash_item(item, "Ring", store)
    assert rec.verdict == "Matches a target, but carries an unwanted mod for this slot"


def test_slot_for_item_guesses_from_base_type():
    assert slot_for_item(_item([], base_type="Greathelm")) == "Helmet"
    assert slot_for_item(_item([], base_type="Iron Ring")) == "Ring"
    assert slot_for_item(_item([], base_type="Leather Belt")) == "Belt"
    assert slot_for_item(_item([], base_type="Gilded Hauberk")) == "Body Armour"
    assert slot_for_item(_item([], base_type="Iron Greaves")) == "Boots"
    assert slot_for_item(_item([], base_type="Iron Gauntlets")) == "Gloves"
    assert slot_for_item(_item([], base_type="Kite Shield")) == "Shield"
    assert slot_for_item(_item([], base_type="Winged Dagger")) == "Weapon"
    assert slot_for_item(_item([], base_type="Something Weird")) is None
