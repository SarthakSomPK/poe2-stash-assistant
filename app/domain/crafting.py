"""Crafting advisor.

Important honesty note (also in app/data/crafting_reference.json): GGG does
not publish exact modifier weights, so this module does not claim a
numeric success percentage for "will I hit the mod I want" -- that would be
fabricated precision. Instead it gives a qualitative risk bucket (Low /
Medium / High) based on how constrained the craft is (how many open slots,
whether an Essence can guarantee the key mod, whether Annulment/Chaos-orb
randomness is involved), and a currency-cost estimate from poe.ninja prices.
The cost is None when any currency it needs has no price there.

success_probability is deliberately a short qualitative string, not a
fake-precise float.
"""
import json
from pathlib import Path

from app.config import RESOURCE_DIR

from app.clients.ninja_client import PriceIndex
from app.domain.models import CraftingPlan, CraftingStrategy, Item

_REFERENCE_PATH = RESOURCE_DIR / "app" / "data" / "crafting_reference.json"
_REFERENCE = json.loads(_REFERENCE_PATH.read_text(encoding="utf-8"))

MAX_TOTAL_EXPLICIT = _REFERENCE["affix_system"]["max_total_explicit"]


def open_affix_slots(item: Item) -> int:
    if item.corrupted:
        return 0
    return max(0, MAX_TOTAL_EXPLICIT - item.total_explicit_count)


def is_craftable_candidate(item: Item, current_chaos_value: float | None) -> bool:
    """A conservative, explainable gate: real open slots, a currently-rare
    item (crafting a normal/magic base is "upgrade", handled separately in
    the classifier), not corrupted, and not already so valuable that
    further rolls risk an Annulment/Chaos-orb mistake wiping a good item.
    """
    if item.rarity.lower() != "rare" or item.corrupted:
        return False
    slots = open_affix_slots(item)
    if slots == 0:
        return False
    if current_chaos_value is not None and current_chaos_value >= 200:
        # High-value items are a "sell as-is" call, not a casual craft target,
        # unless the player deliberately chooses to push further (out of scope
        # for an automatic recommendation).
        return False
    return True


def _currency_cost(uses: dict[str, int], price_index: PriceIndex) -> tuple[float | None, list[str]]:
    """Chaos cost of using each currency the given number of times. If any of
    them has no poe.ninja price the whole cost is unknown, with a note saying
    which: a partial sum would understate it.
    """
    total = 0.0
    missing = []
    for name, count in uses.items():
        if not count:
            continue
        chaos_each = price_index.chaos_per_unit(name)
        if chaos_each is None:
            missing.append(name)
        else:
            total += chaos_each * count
    if not missing:
        return round(total, 2), []
    names = " and ".join(filter(None, [", ".join(missing[:-1]), missing[-1]]))
    return None, [f"No poe.ninja price for {names}, so the cost is unknown."]


def build_crafting_plan(item: Item, current_chaos_value: float | None, price_index: PriceIndex) -> CraftingPlan:
    slots = open_affix_slots(item)
    worth_crafting = is_craftable_candidate(item, current_chaos_value)

    reasoning = []
    if not worth_crafting:
        reasoning.append(
            "Not recommended as a craft target: "
            + ("item is corrupted or has no open affix slots." if slots == 0 or item.corrupted
               else f"already worth ~{current_chaos_value:.0f}c -- further currency use risks the existing value for an uncertain gain.")
        )
        return CraftingPlan(worth_crafting=False, reasoning=reasoning, preserved_mods=[], target_mods=[], strategies=[])

    existing_mods = [m.text for m in item.explicit_mods]
    reasoning.append(f"{slots} open affix slot(s) out of {MAX_TOTAL_EXPLICIT}; current mods are worth preserving (don't Annul/Chaos-reroll blindly).")

    strategies = []

    # Budget: just fill open slots with Exalted Orbs (or Regal if coming from Magic).
    budget_cost, budget_notes = _currency_cost({"Exalted Orb": slots}, price_index)
    strategies.append(
        CraftingStrategy(
            name="Budget",
            steps=[
                f"Use {slots}x Exalted Orb to fill the remaining open affix slot(s). No mod targeting -- whatever rolls, rolls.",
                "Sell as-is once slots are full; don't gamble further currency on a budget item.",
            ],
            currency_cost_chaos=budget_cost,
            success_probability="Guaranteed to add a mod per use (that part is deterministic); whether it's a *good* mod is unweighted luck -- no numeric odds published by GGG.",
            expected_sell_price_chaos=None,
            expected_profit_chaos=None,
            risk_level="Low",
            notes=["Cheapest path; treat the outcome as a bonus on top of the item's current value, not a guaranteed upgrade.", *budget_notes],
        )
    )

    # Balanced: an Essence to guarantee one build-relevant mod, Exalted for the rest.
    essence_slots = min(1, slots)
    remaining_slots = slots - essence_slots
    balanced_cost, balanced_notes = _currency_cost({"Essence": essence_slots, "Exalted Orb": remaining_slots}, price_index)
    balanced_steps = []
    if essence_slots:
        balanced_steps.append("Use a (chosen-type) Essence on this item to guarantee one specific, build-relevant modifier in an open slot.")
    if remaining_slots:
        balanced_steps.append(f"Use {remaining_slots}x Exalted Orb for the remaining slot(s).")
    balanced_steps.append("Consider a Divine Orb only if the numeric rolls materially change the sale price (check comparable listings first).")
    strategies.append(
        CraftingStrategy(
            name="Balanced",
            steps=balanced_steps,
            currency_cost_chaos=balanced_cost,
            success_probability="The Essence mod is guaranteed by its own mechanic; the rest is unweighted luck, same caveat as Budget.",
            expected_sell_price_chaos=None,
            expected_profit_chaos=None,
            risk_level="Medium",
            notes=["Best risk-adjusted option for most sellable rares: one guaranteed good mod, modest extra cost.", *balanced_notes],
        )
    )

    # High-end: Essence + Omen targeting, Chaos-orb rerolls on a miss, Divine to finish.
    high_end_cost, high_end_notes = _currency_cost({"Essence": 2, "Chaos Orb": 2, "Divine Orb": 1}, price_index)
    strategies.append(
        CraftingStrategy(
            name="High-End",
            steps=[
                "Use an Essence + a matching Omen to bias toward a specific high-value mod combination (check the Omen's exact tooltip effect first -- they vary by type and patch).",
                "If the non-guaranteed mod(s) miss, use a Chaos Orb to reroll and try again, budgeting for several attempts.",
                "Once the combination is right, use a Divine Orb to maximise the numeric rolls.",
                "Stop and sell as soon as you hit a combination that's already sellable at your target price -- don't chase a theoretical perfect roll past the point of diminishing returns.",
            ],
            currency_cost_chaos=high_end_cost,
            success_probability="Highest variance: the targeted mod(s) beyond the Essence guarantee are still unweighted luck, and Chaos Orb rerolls can also remove a mod you wanted to keep. Budget for multiple attempts.",
            expected_sell_price_chaos=None,
            expected_profit_chaos=None,
            risk_level="High",
            notes=["Only worth it on bases with strong floor value (good base type, high ilvl, sockets), since a bad reroll run can still cost more than the item was worth.", *high_end_notes],
        )
    )

    return CraftingPlan(
        worth_crafting=True,
        reasoning=reasoning,
        preserved_mods=existing_mods,
        target_mods=[],
        strategies=strategies,
    )
