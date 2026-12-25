"""Per-slot target mods for crafting and stash recommendations.

A target is a modifier the player wants in one slot, tiered
Mandatory / High Priority / Desirable / Alternative / Unwanted. Targets are
derived from the items an imported build wears in each slot (Path of Building
exports via app/builds/pob.py) and are then editable per slot: promote,
demote, add or remove.

The store is one JSON file in the cache directory, the same pattern as
app/builds/library.py. A mod is identified by id (the crafting engine's mod
id, when one is known) plus human-readable text; scanned items are matched
against targets by normalised mod text, so matching works with or without
engine ids.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Iterable

from app.builds.model import BuildItem
from app.config import CACHE_DIR

_WS = re.compile(r"\s+")


class TargetTier(str, Enum):
    MANDATORY = "Mandatory"
    HIGH_PRIORITY = "High Priority"
    DESIRABLE = "Desirable"
    ALTERNATIVE = "Alternative"
    UNWANTED = "Unwanted"


TIER_ORDER = (
    TargetTier.MANDATORY,
    TargetTier.HIGH_PRIORITY,
    TargetTier.DESIRABLE,
    TargetTier.ALTERNATIVE,
    TargetTier.UNWANTED,
)

# Derived targets (from the build the player imported) start here: the build
# actually runs them, so they are worth aiming for in that slot -- but every
# derived target is editable, and nothing is ever forced.
DERIVED_TIER = TargetTier.DESIRABLE


def normalise_text(text: str) -> str:
    """Collapse whitespace and case -- two texts that normalise alike match."""
    return _WS.sub(" ", text or "").strip().lower()


@dataclass
class TargetMod:
    id: str = ""      # crafting engine mod id when known, otherwise ""
    text: str = ""    # human-readable mod text, e.g. "+40 to maximum Life"

    def key(self) -> str:
        """Store key: engine id when we have one, otherwise normalised text."""
        return self.id or normalise_text(self.text)

    def to_dict(self) -> dict[str, str]:
        return {"id": self.id, "text": self.text}

    @staticmethod
    def from_dict(data: dict) -> "TargetMod":
        return TargetMod(id=str(data.get("id") or ""), text=str(data.get("text", "")))


@dataclass
class SlotTargets:
    slot: str
    tiers: dict[TargetTier, dict[str, TargetMod]] = field(
        default_factory=lambda: {tier: {} for tier in TIER_ORDER}
    )

    def mods(self, tier: TargetTier) -> list[TargetMod]:
        return list(self.tiers.get(tier, {}).values())

    def all_mods(self) -> list[TargetMod]:
        out: list[TargetMod] = []
        for tier in TIER_ORDER:
            out.extend(self.tiers[tier].values())
        return out

    def add(self, mod: TargetMod, tier: TargetTier = DERIVED_TIER) -> None:
        self.tiers[tier][mod.key()] = mod

    def remove(self, key: str, tier: TargetTier) -> bool:
        if key in self.tiers.get(tier, {}):
            del self.tiers[tier][key]
            return True
        return False

    def to_dict(self) -> dict:
        return {
            "slot": self.slot,
            "tiers": {
                tier.value: [m.to_dict() for m in self.tiers[tier].values()]
                for tier in TIER_ORDER
            },
        }

    @staticmethod
    def from_dict(data: dict) -> "SlotTargets":
        slot_targets = SlotTargets(slot=str(data.get("slot", "")))
        for tier in TIER_ORDER:
            for entry in data.get("tiers", {}).get(tier.value, []) or []:
                slot_targets.add(TargetMod.from_dict(entry), tier)
        return slot_targets


def targets_path() -> Path:
    return CACHE_DIR / "targets.json"


class TargetStore:
    """Persistent, per-slot tiered target mods."""

    def __init__(self, path: Path | None = None) -> None:
        self.path = path or targets_path()
        self._slots: dict[str, SlotTargets] = {}
        self._loaded = False

    def _load(self) -> None:
        if self._loaded:
            return
        self._loaded = True
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        if isinstance(data, dict):
            for slot, entry in data.items():
                if isinstance(entry, dict):
                    self._slots[slot] = SlotTargets.from_dict(entry)

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(self.all_targets()), encoding="utf-8")
        os.replace(tmp, self.path)

    def slot(self, name: str) -> SlotTargets:
        self._load()
        slot_targets = self._slots.get(name)
        if slot_targets is None:
            slot_targets = self._slots[name] = SlotTargets(slot=name)
        return slot_targets

    def targets_for_slot(self, slot: str) -> dict[TargetTier, dict[str, TargetMod]]:
        return self.slot(slot).tiers

    def all_targets(self) -> dict[str, dict]:
        self._load()
        return {slot: st.to_dict() for slot, st in self._slots.items()}

    def replace_all(self, data: dict[str, dict]) -> None:
        self._slots = {}
        if isinstance(data, dict):
            for slot, entry in data.items():
                if isinstance(entry, dict):
                    self._slots[slot] = SlotTargets.from_dict(entry)
        self.save()

    def add_target(self, slot: str, tier: TargetTier, mod_id: str, text: str) -> TargetMod:
        mod = TargetMod(id=mod_id, text=text)
        self.slot(slot).add(mod, tier)
        self.save()
        return mod

    def remove_target(self, slot: str, tier: TargetTier, key: str) -> bool:
        removed = self.slot(slot).remove(key, tier)
        if removed:
            self.save()
        return removed

    def set_targets(self, slot: str, tier: TargetTier, mods: Iterable[dict]) -> None:
        slot_targets = self.slot(slot)
        slot_targets.tiers[tier] = {m.key(): m for m in (TargetMod.from_dict(e) for e in mods)}
        self.save()

    def clear_slot(self, slot: str) -> None:
        if slot in self._slots:
            del self._slots[slot]
            self.save()

    def merge_derived(self, derived: dict[str, dict[TargetTier, list[TargetMod]]]) -> None:
        """Add targets derived from an imported build without touching targets
        the player set themselves."""
        for slot, tiers in derived.items():
            slot_targets = self.slot(slot)
            for tier, mods in tiers.items():
                for mod in mods:
                    slot_targets.add(mod, tier)
        self.save()


def derive_targets(items: Iterable[BuildItem], tier: TargetTier = DERIVED_TIER) -> dict[str, dict[TargetTier, list[TargetMod]]]:
    """Derive per-slot targets from the items an imported build wears.

    Each equipped item's explicit mods become targets for its slot at the
    given tier: the build already runs them, so they are worth aiming for.
    Empty slots and items without explicit mods contribute nothing.
    """
    derived: dict[str, dict[TargetTier, list[TargetMod]]] = {}
    for item in items:
        if not item.slot or not item.explicits:
            continue
        mods = [TargetMod(id="", text=text) for text in item.explicits]
        derived.setdefault(item.slot, {tier: []})[tier].extend(mods)
    return derived
