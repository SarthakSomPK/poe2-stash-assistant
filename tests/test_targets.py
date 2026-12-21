"""Tests for per-slot target derivation and the tiered target store."""
from app.builds.model import BuildItem
from app.builds.targets import (
    DERIVED_TIER,
    TargetMod,
    TargetStore,
    TargetTier,
    derive_targets,
    normalise_text,
    TIER_ORDER,
)


def test_normalise_text_collapses_whitespace_and_case():
    assert normalise_text("  +40   to  Maximum  Life  ") == "+40 to maximum life"
    assert normalise_text("") == ""
    assert normalise_text(None) == ""


def test_target_tier_order_and_values():
    assert [t.value for t in TIER_ORDER] == [
        "Mandatory",
        "High Priority",
        "Desirable",
        "Alternative",
        "Unwanted",
    ]
    assert TargetTier.MANDATORY.value == "Mandatory"
    assert TargetTier.UNWANTED.value == "Unwanted"


def test_derive_targets_from_build_items():
    items = [
        BuildItem(slot="Helmet", explicits=["+40 to maximum Life", "+25% to Fire Resistance"]),
        BuildItem(slot="Body Armour", explicits=["+65 to maximum Life"]),
        BuildItem(slot="Ring", explicits=[]),  # no mods -> nothing derived
        BuildItem(slot="", explicits=["orphan mod"]),  # no slot -> skipped
    ]
    derived = derive_targets(items, DERIVED_TIER)
    assert set(derived) == {"Helmet", "Body Armour"}
    helm = derived["Helmet"][DERIVED_TIER]
    assert [m.text for m in helm] == ["+40 to maximum Life", "+25% to Fire Resistance"]
    assert all(m.id == "" for m in helm)
    assert derived["Body Armour"][DERIVED_TIER][0].text == "+65 to maximum Life"


def test_target_mod_key_prefers_engine_id():
    mod = TargetMod(id="mod.life", text="+40 to maximum Life")
    assert mod.key() == "mod.life"
    assert TargetMod(id="", text="+40 to maximum Life").key() == "+40 to maximum life"


def test_slot_targets_add_and_remove(tmp_path):
    from app.builds.targets import targets_path
    store = TargetStore(path=tmp_path / "targets.json")
    slot = store.slot("Helmet")
    mod = TargetMod(id="mod.life", text="+40 to maximum Life")
    slot.add(mod, TargetTier.MANDATORY)
    assert len(slot.mods(TargetTier.MANDATORY)) == 1
    assert slot.mods(TargetTier.MANDATORY)[0].text == "+40 to maximum Life"
    assert slot.remove(mod.key(), TargetTier.MANDATORY) is True
    assert slot.remove("does-not-exist", TargetTier.MANDATORY) is False
    assert len(slot.mods(TargetTier.MANDATORY)) == 0


def test_target_store_persists_and_reloads(tmp_path):
    path = tmp_path / "targets.json"
    store = TargetStore(path=path)
    store.add_target("Ring", TargetTier.HIGH_PRIORITY, "mod.res", "+30% to Cold Resistance")
    store.add_target("Ring", TargetTier.UNWANTED, "mod.thorns", "+X to Thorns")

    reloaded = TargetStore(path=path)
    tiers = reloaded.targets_for_slot("Ring")
    high = {m.text for m in tiers[TargetTier.HIGH_PRIORITY].values()}
    unwanted = {m.text for m in tiers[TargetTier.UNWANTED].values()}
    assert "+30% to Cold Resistance" in high
    assert "+X to Thorns" in unwanted
    assert len(tiers[TargetTier.MANDATORY]) == 0


def test_target_store_replace_all_and_clear(tmp_path):
    store = TargetStore(path=tmp_path / "targets.json")
    store.replace_all({
        "Helmet": {"slot": "Helmet", "tiers": {"Mandatory": [{"id": "", "text": "+40 to maximum Life"}]}},
    })
    assert len(store.targets_for_slot("Helmet")[TargetTier.MANDATORY]) == 1
    store.clear_slot("Helmet")
    assert len(store.targets_for_slot("Helmet")[TargetTier.MANDATORY]) == 0


def test_merge_derived_adds_without_touching_player_set(tmp_path):
    store = TargetStore(path=tmp_path / "targets.json")
    store.add_target("Helmet", TargetTier.MANDATORY, "", "+40 to maximum Life")
    derived = {
        "Helmet": {DERIVED_TIER: [TargetMod(id="", text="+25% to Fire Resistance")]},
    }
    store.merge_derived(derived)
    tiers = store.targets_for_slot("Helmet")
    mandatory = {m.text for m in tiers[TargetTier.MANDATORY].values()}
    desirable = {m.text for m in tiers[DERIVED_TIER].values()}
    assert "+40 to maximum Life" in mandatory
    assert "+25% to Fire Resistance" in desirable
