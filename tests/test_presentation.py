from app.domain.models import Action
from app.domain.presentation import describe_action


def test_every_action_has_a_clear_label_and_reasoning():
    for action in Action:
        info = describe_action(action)
        assert info["label"]
        assert info["what_you_get"]
        assert info["why"]


def test_vendor_label_is_beginner_friendly():
    info = describe_action(Action.VENDOR)
    assert "npc" in info["label"].lower()
    assert "gold" in info["label"].lower()


def test_craft_text_does_not_promise_a_known_cost():
    assert "unknown" in describe_action(Action.CRAFT)["what_you_get"]
