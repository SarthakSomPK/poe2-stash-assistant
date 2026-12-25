"""Stop / recover / restart advice for a crafting decision tree.

Every rule is grounded in numbers the engine returns (expected cost,
feasibility, which mods were removed), never in fabricated odds or values.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from app.builds.decision_tree import Tree


@dataclass
class Advice:
    kind: str  # 'stop' | 'recover' | 'restart' | 'continue' | 'unknown'
    reason: str


def advise(
    tree: Tree,
    last_outcome: dict | None = None,
    targets: list[str] | None = None,
    base_cost: float | None = None,
    item_value: float | None = None,
) -> list[Advice]:
    """Return advice for the tree, most important first.

    - `last_outcome`: the outcome the player just confirmed (with `.remove.modId`
      when it removed a mod). Used for recover advice.
    - `targets`: mod ids the player is aiming for. If a confirmed outcome
      removed one, that's a recover situation.
    - `base_cost`: cost of a fresh base, in the tree's cost unit. When expected
      cost to finish exceeds it, restart is advised.
    - `item_value`: the item's estimated value, in the same unit. When expected
      cost to finish exceeds it, stop is advised.

    Without an optimiser result there is no expected cost, so no verdict that
    depends on it is given; a single 'unknown' advice says why.
    """
    out: list[Advice] = []

    expected_cost = tree.root_expected_cost

    # Nothing more to do.
    if not tree.branches:
        if tree.solve_available and not tree.root_feasible:
            out.append(
                Advice(
                    "stop",
                    "The craft can't be completed from here. Stop and sell the item as-is rather than spend more currency.",
                )
            )
        else:
            out.append(
                Advice(
                    "stop",
                    "Nothing more to do here. No supported currency can change this item now.",
                )
            )
        return out

    # The solve says infeasible / unbounded: stop, don't throw currency at it.
    # A null cost in a solve result is how JSON carries a non-finite one.
    if tree.solve_available and (
        not tree.root_feasible or expected_cost is None or not math.isfinite(expected_cost)
    ):
        out.append(
            Advice(
                "stop",
                "The expected cost is unbounded from here. Stop and sell as-is rather than spend more currency.",
            )
        )
        return out

    # Recover: the confirmed outcome removed a mod the player is aiming for.
    if last_outcome and last_outcome.get("remove"):
        removed = last_outcome["remove"].get("modId")
        if removed and targets and removed in targets:
            out.append(
                Advice(
                    "recover",
                    f"Your target mod {last_outcome['remove'].get('text', removed)} was just removed. "
                    "Re-aim for it and continue, or accept the loss and change the plan.",
                )
            )

    # No solve result: the cost is unknown, which is not the same as unbounded.
    if not tree.solve_available:
        out.append(
            Advice(
                "unknown",
                "The optimiser returned no result for this item, so the expected cost is unknown.",
            )
        )
        return out

    # Restart: finishing costs more than a fresh base.
    if base_cost is not None and expected_cost > base_cost:
        out.append(
            Advice(
                "restart",
                f"Expected cost to finish ({expected_cost:.2f} ex) exceeds a fresh base ({base_cost:.2f} ex). "
                "Start over with a new base.",
            )
        )

    # Stop: expected cost to finish exceeds the item's value.
    if item_value is not None and expected_cost > item_value:
        out.append(
            Advice(
                "stop",
                f"Expected cost to finish ({expected_cost:.2f} ex) exceeds the item's value "
                f"({item_value:.2f} ex). Stop and sell as-is.",
            )
        )

    if not out:
        out.append(
            Advice(
                "continue",
                "Keep going. The next step is within budget and the craft is still feasible.",
            )
        )
    return out
