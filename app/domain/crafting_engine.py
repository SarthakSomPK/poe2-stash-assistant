"""Deterministic PoE2 crafting engine.

This replaces the old qualitative-only advisor (app/domain/crafting.py,
still used for the quick stash-scan teaser) with real combinatorics over
the actual eligible-modifier pool for an item (app/domain/mod_data.py,
built from datamined game data), plus real currency costs from poe.ninja.

What's exact vs. estimated (spelled out because the brief specifically
asked never to blur this line):

- EXACT: which mods are eligible at all (tags, item level, mutually
  exclusive modifier groups), which slots are open, what Annulment Orb's
  removal odds are (uniform over your item's *actual* current mod count --
  that one really is 1/N, no estimation involved).
- ESTIMATED, clearly labelled: the odds of hitting a *specific* mod when
  adding a new one. GGG does not publish real relative spawn weights, and
  neither does the community datamine this app uses (see
  app/domain/mod_data.py's docstring) -- every eligible mod is treated as
  equally likely. This is a documented modelling assumption, not measured
  drop-rate data.
- QUALITATIVE: Omens. Their exact mechanical bias varies by omen and
  patch and isn't in the dataset, so they're described in words
  ("favours X"), never given a fake probability.
"""
import math
from dataclasses import dataclass, field
from typing import Optional

from app.clients.ninja_client import PriceIndex
from app.domain.mod_data import PoolMod, eligible_mods, find_mod_by_text

CONFIDENCE_LEVEL = 0.95  # for the "worst-case" (95th percentile) attempts figure


@dataclass
class RolledMod:
    mod_id: str
    text: str
    groups: list[str]
    generation_type: str


@dataclass
class CraftItemState:
    base_type: str
    tags: list[str]
    ilvl: int
    rarity: str  # "Normal" | "Magic" | "Rare"
    prefixes: list[RolledMod] = field(default_factory=list)
    suffixes: list[RolledMod] = field(default_factory=list)
    corrupted: bool = False

    MAX_PREFIXES = 3
    MAX_SUFFIXES = 3

    @property
    def open_prefix_slots(self) -> int:
        return max(0, self.MAX_PREFIXES - len(self.prefixes))

    @property
    def open_suffix_slots(self) -> int:
        return max(0, self.MAX_SUFFIXES - len(self.suffixes))

    @property
    def occupied_groups(self) -> set[str]:
        groups = set()
        for m in self.prefixes + self.suffixes:
            groups.update(m.groups)
        return groups


@dataclass
class OutcomeBranch:
    label: str  # "Ideal" | "Acceptable" | "Filler" | "Removed: <mod text>" | ...
    probability: float
    description: str
    is_target_hit: bool = False
    resulting_state: Optional[CraftItemState] = None


@dataclass
class ActionResult:
    action: str
    currency_cost_chaos: Optional[float]
    branches: list[OutcomeBranch]
    expected_attempts_for_target: Optional[float]
    worst_case_attempts_for_target: Optional[int]
    notes: list[str] = field(default_factory=list)


def _combined_eligible_pool(state: CraftItemState) -> list[PoolMod]:
    pool: list[PoolMod] = []
    if state.open_prefix_slots > 0:
        pool.extend(eligible_mods(state.tags, state.ilvl, "prefix", state.occupied_groups))
    if state.open_suffix_slots > 0:
        pool.extend(eligible_mods(state.tags, state.ilvl, "suffix", state.occupied_groups))
    return pool


def _classify(mod: PoolMod, priority_keywords: Optional[list[str]]) -> str:
    if not priority_keywords:
        return "Eligible"
    text_lower = mod.text.lower()
    return "Acceptable" if any(k in text_lower for k in priority_keywords) else "Filler"


def _currency_chaos_cost(name: str, price_index: PriceIndex) -> Optional[float]:
    """None (never a made-up number) when poe.ninja isn't currently
    tracking this currency at all -- true for low-value basics like
    Transmutation/Augmentation/Regal/Annulment in the real PoE2 economy
    data, which don't appear in its Currency exchange overview.
    """
    info = price_index.lookup_currency(name)
    return price_index.to_chaos(info["primary_value"]) if info else None


def expected_attempts(p: float) -> Optional[float]:
    if p <= 0:
        return None
    return 1.0 / p


def worst_case_attempts(p: float, confidence: float = CONFIDENCE_LEVEL) -> Optional[int]:
    if p <= 0:
        return None
    if p >= 1:
        return 1
    return math.ceil(math.log(1 - confidence) / math.log(1 - p))


def _round_or_none(value: Optional[float]) -> Optional[float]:
    return round(value, 2) if value is not None else None


UNTRACKED_COST_NOTE = "poe.ninja doesn't currently track a price for this currency (common for basic/low-value orbs) -- treat its cost as small/vendor-level rather than zero."


def simulate_add_mod(
    state: CraftItemState,
    currency_name: str,
    price_index: PriceIndex,
    target_mod_id: Optional[str] = None,
    priority_keywords: Optional[list[str]] = None,
) -> ActionResult:
    """The shared primitive behind Transmutation/Augmentation/Regal/Exalted:
    add one random mod from the combined eligible pool to an open slot.
    """
    pool = _combined_eligible_pool(state)
    cost = _currency_chaos_cost(currency_name, price_index)

    if not pool:
        return ActionResult(
            action=currency_name, currency_cost_chaos=cost, branches=[],
            expected_attempts_for_target=None, worst_case_attempts_for_target=None,
            notes=["No open slot or no eligible mods at this item level -- nothing can be added."],
        )

    pool_size = len(pool)
    branches: list[OutcomeBranch] = []
    expected = worst_case = None

    if target_mod_id:
        hit = next((m for m in pool if m.id == target_mod_id), None)
        p_hit = (1 / pool_size) if hit else 0.0
        remaining = [m for m in pool if m.id != target_mod_id]
        p_acceptable = sum(1 for m in remaining if _classify(m, priority_keywords) == "Acceptable") / pool_size
        p_filler = 1 - p_hit - p_acceptable
        if hit:
            branches.append(OutcomeBranch("Ideal", round(p_hit, 4), f"Hits your target mod: {hit.text}", is_target_hit=True))
        if p_acceptable > 0:
            branches.append(OutcomeBranch("Acceptable", round(p_acceptable, 4), "Hits a different mod that still matches your priorities"))
        if p_filler > 0:
            branches.append(OutcomeBranch("Filler", round(p_filler, 4), "Hits an eligible mod with no particular relevance to your build"))
        expected = expected_attempts(p_hit)
        worst_case = worst_case_attempts(p_hit)
        if not hit:
            branches = [OutcomeBranch("Impossible", 0.0, "Your target mod is not eligible on this base/item level/remaining slots right now.")]
    else:
        acceptable_mods = [m for m in pool if _classify(m, priority_keywords) == "Acceptable"]
        p_acceptable = len(acceptable_mods) / pool_size
        p_filler = 1 - p_acceptable
        if p_acceptable > 0:
            branches.append(OutcomeBranch("Acceptable", round(p_acceptable, 4), f"One of {len(acceptable_mods)} eligible mods matching your class priorities"))
        if p_filler > 0:
            branches.append(OutcomeBranch("Filler", round(p_filler, 4), f"One of {pool_size - len(acceptable_mods)} other eligible mods"))

    notes = [f"{pool_size} eligible mod(s) right now, assumed equally likely (see module docstring)."]
    if cost is None:
        notes.append(UNTRACKED_COST_NOTE)
    return ActionResult(
        action=currency_name, currency_cost_chaos=_round_or_none(cost), branches=branches,
        expected_attempts_for_target=round(expected, 2) if expected else None,
        worst_case_attempts_for_target=worst_case,
        notes=notes,
    )


def simulate_annulment(state: CraftItemState, price_index: PriceIndex) -> ActionResult:
    """Removing a mod is the one case where real exact odds are
    straightforward: uniform over the item's *actual* current mods, which
    we know for certain (no estimation at all).
    """
    current = state.prefixes + state.suffixes
    cost = _currency_chaos_cost("Orb of Annulment", price_index)
    if not current:
        return ActionResult("Orb of Annulment", _round_or_none(cost), [], None, None, notes=["No mods to remove."])
    p_each = 1 / len(current)
    branches = [
        OutcomeBranch(f"Removes: {m.text}", round(p_each, 4), f"1 in {len(current)} chance this specific mod is the one removed")
        for m in current
    ]
    notes = ["Exact odds -- this is uniform over your item's real current mod count, not an estimate."]
    if cost is None:
        notes.append(UNTRACKED_COST_NOTE)
    return ActionResult("Orb of Annulment", _round_or_none(cost), branches, None, None, notes=notes)


def simulate_divine(state: CraftItemState, price_index: PriceIndex) -> ActionResult:
    cost = _currency_chaos_cost("Divine Orb", price_index)
    notes = ["No pool/probability model applies -- this doesn't add or remove mods, only re-rolls numbers already present."]
    if cost is None:
        notes.append(UNTRACKED_COST_NOTE)
    return ActionResult(
        "Divine Orb", _round_or_none(cost),
        [OutcomeBranch("Reroll", 1.0, "Re-rolls the numeric value of every existing mod within its own tier's range. Which mods are present never changes.")],
        None, None,
        notes=notes,
    )


def resolve_target_mod(state: CraftItemState, query: str) -> Optional[PoolMod]:
    return find_mod_by_text(state.tags, state.ilvl, query)
