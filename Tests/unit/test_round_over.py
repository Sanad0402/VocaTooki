"""A screen press under the game's result popup ends the solver (ui_actions.RoundOver)."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from vocatooki import ui_actions  # noqa: E402


class FakeObj:
    def __init__(self, name, parent=None):
        self.name, self._parent = name, parent

    def get_parent(self):
        if self._parent is None:
            raise RuntimeError("root")
        return self._parent


def test_result_popup_over_finds_the_popup_up_the_tree():
    popup = FakeObj("FailureFeedbackPopup(Clone)")
    panel = FakeObj("Panel", popup)
    label = FakeObj("Text", panel)
    assert ui_actions._result_popup_over(label) == "FailureFeedbackPopup(Clone)"
    assert ui_actions._result_popup_over(popup) == "FailureFeedbackPopup(Clone)"


def test_result_popup_over_ignores_ordinary_blockers():
    stick = FakeObj("Stick", FakeObj("Board", FakeObj("Canvas")))
    assert ui_actions._result_popup_over(stick) == ""
    assert ui_actions._result_popup_over(None) == ""


def test_round_over_names_target_and_popup():
    err = ui_actions.RoundOver("FireButton", "FeedbackPopup(Clone)")
    assert err.target == "FireButton" and err.popup == "FeedbackPopup(Clone)"
    assert "round is over" in str(err)
    with pytest.raises(RuntimeError):            # it is an ordinary error for every catcher
        raise err
