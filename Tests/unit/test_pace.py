"""vocatooki.pace: state-driven waits that never go under the human floor."""

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from vocatooki import pace  # noqa: E402


def test_wait_until_returns_as_soon_as_the_state_is_there_but_not_under_the_floor():
    start = time.time()
    assert pace.wait_until(lambda: "ready", timeout=5, floor=0.3) == "ready"
    assert 0.3 <= time.time() - start < 1.0


def test_wait_until_gives_up_at_the_timeout_and_tolerates_errors():
    calls = []

    def check():
        calls.append(1)
        raise RuntimeError("not yet")

    start = time.time()
    assert not pace.wait_until(check, timeout=0.4, poll=0.1)
    assert len(calls) >= 3 and time.time() - start < 1.5


def test_wait_for_change_wants_a_new_non_empty_value():
    values = iter(["q1", "q1", "", "q2"])
    got = pace.wait_for_change(lambda: next(values), "q1", timeout=3, poll=0.01, floor=0)
    assert got == "q2"
    assert pace.wait_for_change(lambda: "same", "same", timeout=0.2, poll=0.05, floor=0) == "same"


def test_floors_are_human_not_machine():
    assert pace.THINK >= 1.0 and pace.TAP_GAP >= 0.4 and pace.TYPE_GAP >= 0.25
    assert pace.AFTER_ANSWER >= 0.5 and pace.DRAG_S >= 0.5
    assert pace.typing_time("hello") >= 0.6
