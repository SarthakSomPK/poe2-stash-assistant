"""Build a renderable decision tree from an engine solve result.

Every number here comes from POE2_HTC: step probabilities from
`stepProbability`, step costs from the price sheet, expected cost from the
MDP's true-cost model. Nothing is estimated or fabricated locally.

The tree is built entirely from data the frontend already fetched from the
engine worker (`actions`, `outcomes`, `solve`/`markov`), so this module has
no engine dependency of its own and stays trivially testable.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class Cost:
    """A step's cost, as the engine's price sheet reports it."""

    priced: bool
    amount: float | None = None
    unit: str | None = None
    note: str | None = None

    @classmethod
    def from_engine(cls, c: dict | None) -> "Cost":
        if not c:
            return cls(priced=False, note="No price for this step on the price sheet.")
        return cls(
            priced=bool(c.get("priced")),
            amount=c.get("amount"),
            unit=c.get("unit") or "exalt-equivalent",
            note=c.get("note"),
        )

    def to_dict(self) -> dict:
        return {
            "priced": self.priced,
            "amount": self.amount,
            "unit": self.unit,
            "note": self.note,
        }


@dataclass
class TreeOutcome:
    """One possible result of taking a branch (an action)."""

    key: str
    label: str
    probability: float
    kind: str  # 'exclusive' | 'marginal' | 'choice'
    add: dict | None = None
    remove: dict | None = None
    next_state: dict | None = None  # the item state this outcome leaves behind

    def to_dict(self) -> dict:
        return {
            "key": self.key,
            "label": self.label,
            "probability": self.probability,
            "kind": self.kind,
            "add": self.add,
            "remove": self.remove,
            "next_state": self.next_state,
        }


@dataclass
class TreeBranch:
    """One action the player can take from the current state."""

    action_id: str
    action_label: str
    cost: Cost
    outcomes: list[TreeOutcome] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "action_id": self.action_id,
            "action_label": self.action_label,
            "cost": self.cost.to_dict(),
            "outcomes": [o.to_dict() for o in self.outcomes],
        }


@dataclass
class Tree:
    """A decision tree: root state, branches (actions), leaves (outcomes)."""

    root_state: dict
    root_expected_cost: float | None
    root_feasible: bool
    root_bound: str | None
    branches: list[TreeBranch] = field(default_factory=list)
    solve_available: bool = False  # True only when the optimiser sent a result

    def to_dict(self) -> dict:
        return {
            "root_state": self.root_state,
            "root_expected_cost": self.root_expected_cost,
            "root_feasible": self.root_feasible,
            "root_bound": self.root_bound,
            "solve_available": self.solve_available,
            "branches": [b.to_dict() for b in self.branches],
        }


def _outcomes_map(payload: Any) -> dict[str, dict]:
    """Accept outcomes as either {actionId: result} or a list of results."""
    if isinstance(payload, dict):
        return payload
    if isinstance(payload, list):
        return {r.get("action"): r for r in payload if isinstance(r, dict) and r.get("action")}
    return {}


def build_tree(
    state: dict,
    actions: list[dict],
    outcomes: Any,
    markov: dict | None = None,
) -> Tree:
    """Build the decision tree for `state`.

    `actions` is the engine `actions(state)` result (list of action rows).
    `outcomes` is `{actionId: outcomesResult}` or a list of outcomes results.
    `markov` is the `markov` half of an `item` solve result, which carries
    the expected cost, feasibility and bound for finishing from `state`.
    Without it those are unknown and `solve_available` is False.
    """
    solve_available = bool(markov)
    markov = markov or {}
    expected_cost = markov.get("expectedCost")
    feasible = bool(markov.get("feasible", False))
    bound = markov.get("bound")

    outcomes_by_action = _outcomes_map(outcomes)

    branches: list[TreeBranch] = []
    for row in actions:
        if not isinstance(row, dict) or not row.get("available"):
            continue
        aid = row.get("id")
        res = outcomes_by_action.get(aid)
        if not isinstance(res, dict) or not res.get("available"):
            continue
        branch = TreeBranch(
            action_id=aid,
            action_label=row.get("label", aid),
            cost=Cost.from_engine(row.get("cost")),
        )
        for o in res.get("outcomes", []) or []:
            if not isinstance(o, dict):
                continue
            branch.outcomes.append(
                TreeOutcome(
                    key=o.get("key", ""),
                    label=o.get("label", ""),
                    probability=float(o.get("probability", 0) or 0),
                    kind=o.get("kind", "exclusive"),
                    add=o.get("add"),
                    remove=o.get("remove"),
                    # next_state is filled in by the caller when it knows the
                    # confirmed outcome's resulting item (engine.apply already
                    # computed it); the tree renderer can then pre-wire the
                    # next node.
                ),
            )
        branches.append(branch)

    return Tree(
        root_state=state,
        root_expected_cost=expected_cost,
        root_feasible=feasible,
        root_bound=bound,
        branches=branches,
        solve_available=solve_available,
    )


def confirm_outcome(
    state: dict,
    actions: list[dict],
    outcomes: Any,
    markov: dict | None = None,
) -> Tree:
    """Recalculate the tree from the item the player actually has now.

    `state` is the real (simulated) item after the confirmed outcome was
    applied. The caller re-solves from it via the engine worker and passes the
    fresh result in; this function rebuilds the tree from that state, so the
    plan always restarts from the real item, never from a guess.
    """
    return build_tree(state, actions, outcomes, markov)
