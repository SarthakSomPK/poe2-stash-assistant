"""Tests for the optimiser decision tree (Phase 5).

The tree builder is pure: it takes engine output the frontend already fetched
and shapes it into a renderable tree. No engine, no worker, no DOM needed.
"""

from dataclasses import asdict

from app.builds.advice import advise
from app.builds.decision_tree import build_tree, confirm_outcome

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
    {
        "id": "annul",
        "label": "Annulment Orb",
        "kind": "annul",
        "available": True,
        "cost": {"priced": True, "amount": 0.02, "unit": "exalt-equivalent"},
    },
    {
        "id": "chaos",
        "label": "Chaos Orb",
        "kind": "chaos",
        "available": True,
        "cost": {"priced": True, "amount": 0.05, "unit": "exalt-equivalent"},
    },
    {
        "id": "divine",
        "label": "Divine Orb",
        "kind": "unsupported",
        "available": False,
        "reason": "Not supported by the crafting engine yet",
        "cost": {"priced": False, "note": "unsupported"},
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
                "probability": 0.6,
                "kind": "exclusive",
                "add": {"modId": "Body_Armours_dex/IncreasedLife", "side": "prefix", "text": "+(80-89) to maximum Life"},
            },
            {
                "key": "add:FireRes",
                "label": "Adds +45% to Fire Resistance",
                "probability": 0.4,
                "kind": "exclusive",
                "add": {"modId": "Body_Armours_dex/FireResistance", "side": "suffix", "text": "+45% to Fire Resistance"},
            },
        ],
    },
    "annul": {
        "action": "annul",
        "available": True,
        "kind": "exclusive",
        "total": 1.0,
        "outcomes": [
            {
                "key": "remove:Life",
                "label": "Removes +(80-89) to maximum Life",
                "probability": 0.5,
                "kind": "exclusive",
                "remove": {"modId": "Body_Armours_dex/IncreasedLife", "text": "+(80-89) to maximum Life"},
            },
            {
                "key": "remove:FireRes",
                "label": "Removes +45% to Fire Resistance",
                "probability": 0.5,
                "kind": "exclusive",
                "remove": {"modId": "Body_Armours_dex/FireResistance", "text": "+45% to Fire Resistance"},
            },
        ],
    },
    "chaos": {
        "action": "chaos",
        "available": True,
        "kind": "exclusive",
        "total": 0.3,
        "outcomes": [
            {
                "key": "remove:FireRes:add:Life",
                "label": "+45% to Fire Resistance becomes +(80-89) to maximum Life",
                "probability": 0.3,
                "kind": "exclusive",
                "remove": {"modId": "Body_Armours_dex/FireResistance", "text": "+45% to Fire Resistance"},
                "add": {"modId": "Body_Armours_dex/IncreasedLife", "side": "prefix", "text": "+(80-89) to maximum Life"},
            },
        ],
    },
}

MARKOV = {"expectedCost": 0.25, "feasible": True, "bound": "exact"}


def test_build_tree_includes_available_actions_only():
    tree = build_tree(STATE, ACTIONS, OUTCOMES, MARKOV)
    assert tree.root_state == STATE
    assert tree.root_expected_cost == 0.25
    assert tree.root_feasible is True
    assert tree.root_bound == "exact"
    ids = [b.action_id for b in tree.branches]
    assert ids == ["exalt", "annul", "chaos"]
    assert "divine" not in ids  # unsupported -> not available


def test_branch_outcomes_carry_probability_and_kind():
    tree = build_tree(STATE, ACTIONS, OUTCOMES, MARKOV)
    exalt = next(b for b in tree.branches if b.action_id == "exalt")
    assert exalt.action_label == "Exalted Orb"
    assert asdict(exalt.cost) == {"priced": True, "amount": 0.05, "unit": "exalt-equivalent", "note": None}
    assert [o.label for o in exalt.outcomes] == [
        "Adds +(80-89) to maximum Life",
        "Adds +45% to Fire Resistance",
    ]
    probs = [o.probability for o in exalt.outcomes]
    assert abs(sum(probs) - 1.0) < 1e-9
    assert exalt.outcomes[0].kind == "exclusive"
    assert exalt.outcomes[0].add["modId"] == "Body_Armours_dex/IncreasedLife"


def test_unavailable_action_is_skipped():
    tree = build_tree(STATE, ACTIONS, OUTCOMES, MARKOV)
    assert all(b.action_id != "divine" for b in tree.branches)


def test_missing_outcomes_for_available_action_is_skipped():
    actions = [dict(ACTIONS[0])]  # exalt only, but no outcomes entry
    tree = build_tree(STATE, actions, {}, MARKOV)
    assert tree.branches == []


def test_confirm_outcome_rebuilds_from_new_state():
    new_state = {
        "baseId": "Body_Armours_dex",
        "level": 82,
        "rarity": "rare",
        "prefixes": [
            {"modId": "Body_Armours_dex/IncreasedLife", "tierName": "Prime"},
            {"modId": "Body_Armours_dex/BaseSpirit", "tierName": "Queen's"},
        ],
        "suffixes": [],
    }
    tree = confirm_outcome(new_state, ACTIONS, OUTCOMES, MARKOV)
    assert tree.root_state == new_state
    assert tree.root_expected_cost == 0.25


def test_build_tree_with_outcomes_as_list():
    tree = build_tree(STATE, ACTIONS, list(OUTCOMES.values()), MARKOV)
    assert [b.action_id for b in tree.branches] == ["exalt", "annul", "chaos"]


def test_tree_records_whether_a_solve_result_was_supplied():
    solved = build_tree(STATE, ACTIONS, OUTCOMES, MARKOV)
    assert solved.solve_available is True
    assert solved.to_dict()["solve_available"] is True
    for markov in (None, {}):
        unsolved = build_tree(STATE, ACTIONS, OUTCOMES, markov)
        assert unsolved.solve_available is False
        assert unsolved.to_dict()["solve_available"] is False
        assert unsolved.root_expected_cost is None
