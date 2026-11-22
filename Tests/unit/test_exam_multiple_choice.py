"""Offline pins for the multiple-choice exam page (user, 2026-10-13: "sometimes
the click on the multiple choice exam missed" after presses became screen taps).

Run:  python -m pytest Tests/unit/test_exam_multiple_choice.py --noconftest -q
"""

import logging

import pytest

logging.disable(logging.WARNING)

from vocatooki import ui_actions  # noqa: E402
from vocatooki.solvers import exam_pages as E  # noqa: E402


class Toggle:
    def __init__(self, name, y, takes=True):
        self.name, self.x, self.y, self.on, self.takes, self.taps = name, 400.0, y, False, takes, 0

    def get_component_property(self, comp, field, asm):
        return self.on

    def update_object(self):
        return self


class Question:
    def __init__(self, answer, toggles):
        self.answer, self.toggles = answer, toggles

    def get_component_property(self, comp, field, asm):
        return self.answer

    def find_object_from_object(self, by, name):
        return self.toggles[name]


class Driver:
    """A list scrolled by Scroll View; anything below y=300 is under the Notebook."""

    def __init__(self, questions):
        self.questions, self.scrolls = questions, []
        self.view = self

    def find_objects(self, by, name):
        if name == "QuestionTemplate(Clone)":
            return self.questions
        return [q.toggles[name] for q in self.questions if name in q.toggles]

    def find_object(self, by, name):
        return self.view

    def get_application_screensize(self):
        return (2560, 1440)

    # the ScrollRect
    pos = 1.0

    def get_component_property(self, comp, field, asm):
        return self.pos

    def set_component_property(self, comp, field, asm, value):
        delta = value - self.pos
        self.pos = value
        self.scrolls.append(delta)
        for q in self.questions:                     # scrolling down moves content UP
            for t in q.toggles.values():
                t.y += -delta * 3000


@pytest.fixture(autouse=True)
def fake_screen(monkeypatch):
    monkeypatch.setattr(E.time, "sleep", lambda s: None)
    monkeypatch.setattr(ui_actions, "_live_position", lambda t: (t.x, t.y))
    monkeypatch.setattr(ui_actions, "what_is_at",
                        lambda d, p: "Notebook" if not 300 <= p[1] <= 1440 else "TOGGLE")
    monkeypatch.setattr(ui_actions, "_reaches", lambda hit, t: hit == "TOGGLE")

    def press(t, d):
        if 300 <= t.y <= 1440:                       # a finger only reaches what is visible
            t.taps += 1
            t.on = t.takes
    monkeypatch.setattr(ui_actions, "_press", press)


def _q(answer, ys, takes=True):
    return Question(answer, {f"Toggle{k}": Toggle(f"Toggle{k}", y, takes) for k, y in enumerate(ys)})


def test_a_question_under_the_notebook_is_scrolled_into_reach_first():
    q = _q(2, [250, 250, 200, 250])                  # all under the frame at the bottom
    d = Driver([q])
    E.exam_multiple_choice(d)
    assert q.toggles["Toggle2"].on and d.scrolls and d.scrolls[0] < 0   # scrolled down


def test_each_question_uses_its_own_toggle():
    q1, q2 = _q(1, [900, 900, 900, 900]), _q(3, [700, 700, 700, 700])
    E.exam_multiple_choice(Driver([q1, q2]))
    assert q1.toggles["Toggle1"].on and q2.toggles["Toggle3"].on
    assert not q1.toggles["Toggle3"].on and not q2.toggles["Toggle1"].on


def test_an_answer_that_does_not_register_is_retried_then_reported():
    q = _q(0, [900, 900, 900, 900], takes=False)
    with pytest.raises(AssertionError, match=r"question\(s\) \[1\]"):
        E.exam_multiple_choice(Driver([q]))
    assert q.toggles["Toggle0"].taps == 3
