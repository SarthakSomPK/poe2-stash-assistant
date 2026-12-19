"""Budget / Balanced / High-End strategy comparison for the crafting
workstation's overview panel -- built on the same real eligible-pool data
and cost model as the step-by-step engine (crafting_engine.py), not a
separate set of numbers.
"""
from dataclasses import dataclass

from app.clients.ninja_client import PriceIndex
from app.domain.crafting_engine import CraftItemState, expected_attempts, worst_case_attempts
from app.domain.mod_data import PoolMod, eligible_mods


@dataclass
class StrategyOption:
    name: str
    steps: list[str]
    target_mods: list[str]
    expected_cost_chaos: float
    worst_case_cost_chaos: float | None
    risk_level: str
    notes: list[str]


def _add_mod_currency_for(rarity: str) -> str:
    return {"Normal": "Orb of Transmutation", "Magic": "Orb of Augmentation", "Rare": "Exalted Orb"}.get(rarity, "Exalted Orb")


def _priority_matches(pool: list[PoolMod], priority_keywords: list[str]) -> list[PoolMod]:
    if not priority_keywords:
        return []
    return [m for m in pool if any(k in m.text.lower() for k in priority_keywords)]


def build_strategy_comparison(
    state: CraftItemState, priority_keywords: list[str], price_index: PriceIndex
) -> list[StrategyOption]:
    open_slots = state.open_prefix_slots + state.open_suffix_slots
    if open_slots == 0 or state.corrupted:
        return []

    pool = (
        eligible_mods(state.tags, state.ilvl, "prefix", state.occupied_groups)
        + eligible_mods(state.tags, state.ilvl, "suffix", state.occupied_groups)
    )
    pool_size = len(pool)
    # poe.ninja tracks Exalted/Chaos/Divine directly; it does not track
    # Transmutation/Augmentation/Regal/Essence as priced currencies at all
    # (they're low/negligible-value basics in the real PoE2 economy, not
    # fabricated zeros) -- untracked ones are costed at 0 with a note,
    # rather than inventing a plausible-looking number for them.
    untracked_notes: list[str] = []

    def cost_of(name: str) -> float:
        value = price_index.chaos_per_unit(name)
        if value is None:
            untracked_notes.append(f"{name}'s cost isn't tracked by poe.ninja (treated as 0/negligible here, not a real zero price).")
            return 0.0
        return value

    essence_cost = cost_of("Essence")
    chaos_cost = cost_of("Chaos Orb")
    divine_cost = cost_of("Divine Orb")
    add_mod_currency = _add_mod_currency_for(state.rarity)
    add_mod_cost = cost_of(add_mod_currency)

    strategies = [
        StrategyOption(
            name="Budget",
            steps=[f"Use {add_mod_currency} x{open_slots} to fill every open slot. No targeting."],
            target_mods=[],
            expected_cost_chaos=round(add_mod_cost * open_slots, 2),
            worst_case_cost_chaos=round(add_mod_cost * open_slots, 2),  # deterministic cost, no retries
            risk_level="Low",
            notes=["Guaranteed to fill the slots; which mods land is unweighted luck over the eligible pool."] + untracked_notes,
        )
    ]

    priority_pool = _priority_matches(pool, priority_keywords)
    if priority_pool and pool_size:
        top_target = priority_pool[0]
        remaining_slots = max(0, open_slots - 1)
        balanced_cost = essence_cost + add_mod_cost * remaining_slots
        strategies.append(
            StrategyOption(
                name="Balanced",
                steps=[
                    f"Use an Essence to guarantee: {top_target.text}",
                    f"Use {add_mod_currency} x{remaining_slots} for the remaining slot(s)." if remaining_slots else "No slots remain after the Essence.",
                ],
                target_mods=[top_target.text],
                expected_cost_chaos=round(balanced_cost, 2),
                worst_case_cost_chaos=round(balanced_cost, 2),  # the Essence part is guaranteed; no retries modelled here
                risk_level="Medium",
                notes=["Best risk-adjusted pick when one specific mod matters more than the rest."] + untracked_notes,
            )
        )

        if len(priority_pool) > 1 and pool_size > 1:
            second_target = priority_pool[1]
            p_second = 1 / (pool_size - 1)  # one slot already filled by the Essence mod
            expected_tries = expected_attempts(p_second) or 1
            worst_tries = worst_case_attempts(p_second) or expected_tries
            high_end_expected = essence_cost + (chaos_cost + add_mod_cost) * expected_tries + divine_cost
            high_end_worst = essence_cost + (chaos_cost + add_mod_cost) * worst_tries + divine_cost
            strategies.append(
                StrategyOption(
                    name="High-End",
                    steps=[
                        f"Use an Essence to guarantee: {top_target.text}",
                        f"Repeatedly use Chaos Orb + {add_mod_currency} targeting: {second_target.text} (expected ~{expected_tries:.1f} attempts, 95% chance within {worst_tries})",
                        "Finish with a Divine Orb once both target mods are present.",
                    ],
                    target_mods=[top_target.text, second_target.text],
                    expected_cost_chaos=round(high_end_expected, 2),
                    worst_case_cost_chaos=round(high_end_worst, 2),
                    risk_level="High",
                    notes=[
                        "The retry count for the second target treats it as the only remaining open slot, independent of the first -- a simplification, not an exact joint probability across both targets landing together.",
                    ] + untracked_notes,
                )
            )

    return strategies
