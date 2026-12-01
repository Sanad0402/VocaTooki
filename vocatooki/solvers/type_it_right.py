"""TYPE_IT_RIGHT: type the word letter by letter.

Moved out of Activities/activitiesDemo.py (2026-09-22); every name is still
reachable as activitiesDemo.<name>. Since 01/12/2026 it waits for the next word
(the quiz's current word changes) instead of 2.5 s per round, and spends the
time a person needs to type the word before pressing Check (pace).
"""

import time

from alttester import By

from vocatooki import pace
from vocatooki.solvers.text_utils import is_rtl, normalize_text
from vocatooki.ui_actions import click_by_name


# Voca Tooki's name first, then Kideo Land's: KL prefixes the prefab with `KL_`.
QUIZ_NAMES = ("ContextTypingItQuiz(Clone)", "KL_ContextTypingItQuiz(Clone)")
ASM = "Assembly-CSharp"
QUIZ = "com.kideo.learn.english.ContextAudioTypingQuiz"
NEXT_TIMEOUT = 8.0


def _quiz(altdriver, timeout=15):
    """The typing quiz object, under whichever game's name is on screen."""
    deadline = time.time() + timeout
    while True:
        for name in QUIZ_NAMES:
            try:
                return altdriver.find_object(By.NAME, name)
            except Exception:
                continue
        if time.time() >= deadline:
            raise AssertionError(f"TYPE_IT_RIGHT: none of {QUIZ_NAMES} is on screen")
        time.sleep(0.5)


def _progress(altdriver):
    try:
        a, b = altdriver.find_object(By.NAME, "ProgressText").get_text().split("/")
        return int(a), int(b)
    except Exception:                                # noqa: BLE001
        return 0, 0


def _answer(altdriver):
    return _quiz(altdriver, timeout=1).get_component_property(QUIZ, "currentWord_.word", ASM)


def type_it_right(altdriver):
    """Types the correct word into the input, reversing only Arabic."""
    done, total = _progress(altdriver)
    previous = None
    rounds = 0
    while total and done < total and rounds < total * 2 + 4:
        rounds += 1
        raw_answer = pace.wait_for_change(lambda: _answer(altdriver), previous,
                                          timeout=NEXT_TIMEOUT, floor=pace.THINK)
        if not raw_answer:
            raise AssertionError("TYPE_IT_RIGHT: the current word is not readable")
        previous = raw_answer
        normalized = normalize_text(raw_answer)
        # Reverse ONLY Arabic
        final_to_type = normalized[::-1] if is_rtl(normalized) else normalized

        input_field = altdriver.find_object(By.NAME, "InputField")
        input_field.set_text(final_to_type)
        print(f"[DEBUG] Typed: '{final_to_type}' (original: '{raw_answer}')")
        time.sleep(pace.typing_time(final_to_type))  # what typing it would have taken

        click_by_name(altdriver, "QuizCheckButton")
        moved = pace.wait_until(lambda: _progress(altdriver)[0] > done, timeout=5.0, poll=0.3,
                                floor=pace.AFTER_ANSWER)
        if not moved:
            print(f"[WARN] TypeItRight: the counter did not move after Check (still {done}/{total})")
        done, total = _progress(altdriver)
        if done < total:
            click_by_name(altdriver, "QuizNextButton")

    print(f"[INFO] TypeItRight activity complete ({done}/{total})")
