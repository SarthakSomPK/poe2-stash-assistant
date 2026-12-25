"""Score a scanned stash item against the per-slot targets.

Each matched target adds weight by tier; mods whose text carries one of the
character's priority keywords (class/attributes, app/domain/character.py)
score higher. Returns a tiered recommendation plus a plain-English reason.

The item's slot is normally passed in (trade listings do not carry a slot);
slot_for_item() is a best-effort guess from the base type name and is only a
fallback -- never a price or stat claim.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable

from app.domain.character import CharacterProfile
from app.domain.models import Item

from app.builds.targets import (
    DERIVED_TIER,
    TargetMod,
    TargetStore,
    TargetTier,
    normalise_text,
    TIER_ORDER,
)

TIER_WEIGHT = {
    TargetTier.MANDATORY: 5,
    TargetTier.HIGH_PRIORITY: 4,
    TargetTier.DESIRABLE: 3,
    TargetTier.ALTERNATIVE: 2,
    TargetTier.UNWANTED: -2,
}

# A matched target that also carries one of the character's priority keywords
# is worth a little more.
PRIORITY_BONUS = 0.5

NO_TARGETS = "No targets set for this slot yet -- add some in the target editor."
NO_MATCH = "No target mods on this item."


@dataclass
class MatchedTarget:
    tier: TargetTier
    mod: TargetMod


@dataclass
class StashRecommendation:
    item_id: str
    item_name: str
    base_type: str
    slot: str
    score: float
    tier: TargetTier | None
    verdict: str
    matched: list[MatchedTarget] = field(default_factory=list)
    missing_mandatory: list[TargetMod] = field(default_factory=list)
    reason: str = ""
    priority_hits: int = 0

    def to_dict(self) -> dict:
        return {
            "item_id": self.item_id,
            "item_name": self.item_name,
            "base_type": self.base_type,
            "slot": self.slot,
            "score": self.score,
            "tier": self.tier.value if self.tier else None,
            "verdict": self.verdict,
            "matched": [{"tier": m.tier.value, "mod": m.mod.to_dict()} for m in self.matched],
            "missing_mandatory": [m.to_dict() for m in self.missing_mandatory],
            "reason": self.reason,
        }


def _item_mods(item: Item) -> list[str]:
    return [m.text for m in (item.explicit_mods or [])]


def _match_targets(
    item_mods: Iterable[str], targets_by_tier: dict[TargetTier, list[TargetMod]]
) -> tuple[list[MatchedTarget], list[TargetMod]]:
    """Greedy match by normalised text: each item mod and each target matches
    at most once. Mandatory targets left unmatched are reported separately."""
    available = list(item_mods)
    matched: list[MatchedTarget] = []
    missing_mandatory: list[TargetMod] = []
    for tier in TIER_ORDER:
        for target in targets_by_tier.get(tier, []):
            key = normalise_text(target.text)
            hit = next((i for i, t in enumerate(available) if normalise_text(t) == key), None)
            if hit is None:
                if tier == TargetTier.MANDATORY:
                    missing_mandatory.append(target)
            else:
                matched.append(MatchedTarget(tier=tier, mod=target))
                available.pop(hit)
    return matched, missing_mandatory


def _priority_hits(matched: list[MatchedTarget], keywords: list[str]) -> int:
    hits = 0
    for m in matched:
        lowered = m.mod.text.lower()
        if any(keyword in lowered for keyword in keywords):
            hits += 1
    return hits


def _verdict(tier: TargetTier | None, matched: bool, has_unwanted: bool) -> str:
    if not matched:
        return NO_MATCH
    if has_unwanted:
        return "Matches a target, but carries an unwanted mod for this slot"
    return f"{tier.value} target match" if tier else "Target match"


def slot_for_item(item: Item) -> str | None:
    """Best-effort slot guess from the base type name (no fabrication: when in
    doubt, returns None and the caller asks the player)."""
    name = (item.base_type or item.type_line or "").lower()
    if "amulet" in name:
        return "Amulet"
    if "ring" in name:
        return "Ring"
    if "belt" in name:
        return "Belt"
    if "boots" in name or any(key in name for key in ("greaves", "sabatons")):
        return "Boots"
    if "gloves" in name or "gauntlets" in name:
        return "Gloves"
    if any(key in name for key in ("helmet", "hood", "crown", "cap", "mask", "greathelm")):
        return "Helmet"
    if any(key in name for key in ("body armour", "hauberk", "robe", "vest", "tunic", "jack", "coat", "garb", "wrappings")):
        return "Body Armour"
    if "shield" in name:
        return "Shield"
    if any(key in name for key in ("sword", "axe", "dagger", "bow", "staff", "wand", "sceptre", "claw", "spear", "warstaff")):
        return "Weapon"
    return None


def recommend_stash_item(
    item: Item,
    slot: str | None,
    store: TargetStore,
    character: CharacterProfile | None = None,
) -> StashRecommendation:
    slot = slot or slot_for_item(item)
    slot_targets = store.slot(slot) if slot else None
    tiers = {tier: slot_targets.mods(tier) for tier in TIER_ORDER} if slot_targets else {}

    item_mods = _item_mods(item)
    matched, missing_mandatory = _match_targets(item_mods, tiers)
    keywords = character.priority_keywords if character else []
    priority_hits = _priority_hits(matched, keywords)

    score = round(sum(TIER_WEIGHT[m.tier] for m in matched) + priority_hits * PRIORITY_BONUS, 2)

    has_targets = any(tiers[tier] for tier in TIER_ORDER)
    has_unwanted = any(m.tier == TargetTier.UNWANTED for m in matched)

    matched_keys = {m.mod.key() for m in matched}
    # Highest tier whose targets are all covered, else highest tier of any
    # matched mod.
    tier: TargetTier | None = None
    for candidate in TIER_ORDER:
        tier_targets = tiers.get(candidate) or []
        if tier_targets and all(t.key() in matched_keys for t in tier_targets):
            tier = candidate
            break
    if tier is None:
        tier = next((m.tier for m in matched if m.tier != TargetTier.UNWANTED), None)

    verdict = _verdict(tier, bool(matched), has_unwanted)

    parts: list[str] = []
    if slot is None:
        parts.append("Couldn't tell this item's slot from its base type.")
    if not has_targets:
        parts.append(NO_TARGETS)
    else:
        if matched:
            parts.append(f"Matched {len(matched)} target mod(s).")
        if missing_mandatory:
            parts.append(
                "Missing mandatory: " + ", ".join(m.text for m in missing_mandatory)
            )
        if priority_hits:
            who = character.class_name if character else "your character"
            parts.append(f"Priority keywords for {who} boosted the score.")
        if has_unwanted:
            parts.append("It also carries an unwanted mod for this slot.")

    return StashRecommendation(
        item_id=item.id,
        item_name=item.name or item.type_line,
        base_type=item.base_type or item.type_line,
        slot=slot or "unknown",
        score=score,
        tier=tier,
        verdict=verdict,
        matched=matched,
        missing_mandatory=missing_mandatory,
        reason=" ".join(p for p in parts if p) or "No target mods on this item.",
        priority_hits=priority_hits,
    )
