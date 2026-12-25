"""Tests for stop / recover / restart advice (Phase 5)."""

import pytest

from app.builds.advice import advise
from app.builds.decision_tree import build_tree

STATE = {
    "baseId": "Body_Armours_dex",
    "level": 82,
    "rarity": "rare",
    "prefixes": [{"modId": "Body_Armours_dex/IncreasedLife", "tierName": "Prime"}],
    "suffixes": [{"modId": "Body_Armours_dex/FireResistance", "tierName": "of Tzteosh"}],
}

ACTIONS = [
    {
        "id": "exalt",
        "label": "Exalted Orb",
        "kind": "add",
        "available": True,
        "cost": {"priced": True, "amount": 0.05, "unit": "exalt-equivalent"},
    },
]

OUTCOMES = {
    "exalt": {
        "action": "exalt",
        "available": True,
        "kind": "exclusive",
        "total": 1.0,
        "outcomes": [
            {
                "key": "add:Life",
                "label": "Adds +(80-89) to maximum Life",
                "probability": 1.0,
                "kind": "exclusive",
                "add": {"modId": "Body_Armours_dex/IncreasedLife", "side": "prefix", "text": "+(80-89) to maximum Life"},
            },
        ],
    },
}

MARKOV_FEASIBLE = {"expectedCost": 0.1, "feasible": True, "bound": "exact"}
MARKOV_INFEASIBLE = {"expectedCost": None, "feasible": False, "bound": "upper"}


def tree(**markov_overrides):
    markov = dict(MARKOV_FEASIBLE)
    markov.update(markov_overrides)
    return build_tree(STATE, ACTIONS, OUTCOMES, markov)


def test_continue_when_feasible_and_cheap():
    t = tree(expectedCost=0.1, feasible=True)
    out = advise(t)
    assert len(out) == 1
    assert out[0].kind == "continue"


def test_stop_when_no_actions():
    t = build_tree(STATE, [], {}, MARKOV_FEASIBLE)
    out = advise(t)
    assert out[0].kind == "stop"
    assert "no supported currency" in out[0].reason


def test_stop_when_infeasible():
    t = tree(expectedCost=None, feasible=False)
    out = advise(t)
    assert out[0].kind == "stop"
    assert "unbounded" in out[0].reason


def test_restart_when_expected_cost_exceeds_base_cost():
    t = tree(expectedCost=5.0, feasible=True)  # 5 ex to finish
    out = advise(t, base_cost=1.0)
    kinds = [a.kind for a in out]
    assert "restart" in kinds
    assert any("exceeds a fresh base" in a.reason for a in out)


def test_stop_when_expected_cost_exceeds_item_value():
    t = tree(expectedCost=50.0, feasible=True)  # 50 ex to finish
    out = advise(t, item_value=10.0)
    kinds = [a.kind for a in out]
    assert "stop" in kinds
    assert any("exceeds the item's value" in a.reason for a in out)


def test_recover_when_confirmed_outcome_removed_a_target_mod():
    t = tree(expectedCost=0.5, feasible=True)
    last_outcome = {
        "key": "remove:Life",
        "label": "Removes +(80-89) to maximum Life",
        "remove": {"modId": "Body_Armours_dex/IncreasedLife", "text": "+(80-89) to maximum Life"},
    }
    out = advise(t, last_outcome=last_outcome, targets=["Body_Armours_dex/IncreasedLife"])
    kinds = [a.kind for a in out]
    assert "recover" in kinds
    assert any("target mod" in a.reason for a in out)


def test_no_recover_when_removed_mod_was_not_targeted():
    t = tree(expectedCost=0.5, feasible=True)
    last_outcome = {
        "key": "remove:FireRes",
        "label": "Removes +45% to Fire Resistance",
        "remove": {"modId": "Body_Armours_dex/FireResistance", "text": "+45% to Fire Resistance"},
    }
    out = advise(t, last_outcome=last_outcome, targets=["Body_Armours_dex/IncreasedLife"])
    kinds = [a.kind for a in out]
    assert "recover" not in kinds


def test_restart_takes_priority_over_continue():
    t = tree(expectedCost=5.0, feasible=True)
    out = advise(t, base_cost=1.0)
    assert out[0].kind == "restart"


UNKNOWN_TEXT = "The optimiser returned no result for this item, so the expected cost is unknown."
REMOVED_TARGET = {"remove": {"modId": "Body_Armours_dex/IncreasedLife", "text": "+(80-89) to maximum Life"}}


@pytest.mark.parametrize("markov", [None, {}])
def test_no_solve_result_is_unknown_not_unbounded(markov):
    t = build_tree(STATE, ACTIONS, OUTCOMES, markov)
    out = advise(t, base_cost=1.0, item_value=10.0)
    assert [(a.kind, a.reason) for a in out] == [("unknown", UNKNOWN_TEXT)]


def test_no_solve_result_keeps_recover_advice():
    t = build_tree(STATE, ACTIONS, OUTCOMES, None)
    out = advise(t, last_outcome=REMOVED_TARGET, targets=["Body_Armours_dex/IncreasedLife"])
    assert [a.kind for a in out] == ["recover", "unknown"]


def test_no_solve_result_and_no_actions_does_not_claim_the_craft_is_impossible():
    out = advise(build_tree(STATE, [], {}, None))
    assert [a.kind for a in out] == ["stop"]
    assert "no supported currency" in out[0].reason.lower()


@pytest.mark.parametrize("markov", [
    {"expectedCost": float("inf"), "feasible": True},
    {"expectedCost": float("nan"), "feasible": True},
    {"expectedCost": None, "feasible": True},
    {"expectedCost": 1.0, "feasible": False},
])
def test_stop_when_the_solve_result_says_unbounded(markov):
    out = advise(build_tree(STATE, ACTIONS, OUTCOMES, markov))
    assert [a.kind for a in out] == ["stop"]
    assert "unbounded" in out[0].reason


@pytest.mark.parametrize("markov, actions", [
    (MARKOV_FEASIBLE, []),
    (MARKOV_INFEASIBLE, []),
    (MARKOV_INFEASIBLE, ACTIONS),
    (MARKOV_FEASIBLE, ACTIONS),
    (None, ACTIONS),
])
def test_reasons_are_plain_sentences(markov, actions):
    t = build_tree(STATE, actions, OUTCOMES, markov)
    out = advise(t, last_outcome=REMOVED_TARGET, targets=["Body_Armours_dex/IncreasedLife"],
                 base_cost=0.01, item_value=0.01)
    assert out
    for a in out:
        assert " -- " not in a.reason and "\u2014" not in a.reason
