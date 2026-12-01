"""GAP_GURU: choose the missing word for each gap.

Moved out of Activities/activitiesDemo.py (2026-09-22); every name is still
reachable as activitiesDemo.<name>. Since 01/12/2026 it waits for the game's
state (the next context) instead of fixed sleeps, with human floors (pace).
"""

import time

from alttester import By

from vocatooki import pace
from vocatooki.solvers.text_utils import normalize_text
from vocatooki.ui_actions import click_by_name

ASM = "Assembly-CSharp"
QUIZ = "com.kideo.learn.english.ContextFillMissingWordQuiz"
NAMES = ("ContextGapGuruQuiz(Clone)", "KL_ContextGapGuruQuiz(Clone)")
NEXT_TIMEOUT = 8.0


def _progress(altdriver):
    try:
        a, b = altdriver.find_object(By.NAME, "ProgressText").get_text().split("/")
        return int(a), int(b)
    except Exception:                                # noqa: BLE001
        return 0, 0


def _quiz(altdriver):
    for name in NAMES:
        objs = altdriver.find_objects(By.NAME, name)
        if objs:
            return objs[0]
    return None


def _question(altdriver):
    """(context, missing word) of the question on screen, or None."""
    quiz = _quiz(altdriver)
    if quiz is None:
        return None
    context = quiz.get_component_property(QUIZ, "currentContext_.context", ASM)
    word = quiz.get_component_property(QUIZ, "missingWord_", ASM)
    return (context, word) if word else None


def gap_guru(altdriver):
    """Solves the GapGuru quiz by choosing the correct missing word."""
    done, total = _progress(altdriver)
    print(f"[INFO] GapGuru: {done}/{total} questions")
    previous = None
    rounds = 0
    while total and done < total and rounds < total * 2 + 4:
        rounds += 1
        question = pace.wait_for_change(lambda: _question(altdriver), previous,
                                        timeout=NEXT_TIMEOUT, floor=pace.THINK)
        if not question:
            raise Exception("No quiz object found")
        previous = question
        context, correct_word = question
        print(f"[STEP] question {done + 1}/{total}: {context}  -> {correct_word}")
        pressed = False
        for opt in altdriver.find_objects(By.NAME, "QuizWordToggle(Clone)"):
            try:
                word = opt.get_component_property("com.kideo.learn.english.QuizWordToggle", "text.text", ASM)
            except Exception:                        # noqa: BLE001
                continue
            if normalize_text(word) == normalize_text(correct_word):
                opt.click()
                pressed = True
                print(f"[INFO] Clicked: {word}")
                break
        if not pressed:
            print(f"[WARN] GapGuru: no option reads '{correct_word}'")
        time.sleep(pace.AFTER_ANSWER)                # the toggle settles before Check
        click_by_name(altdriver, "QuizCheckButton")
        moved = pace.wait_until(lambda: _progress(altdriver)[0] > done, timeout=5.0, poll=0.3,
                                floor=pace.AFTER_ANSWER)
        if not moved:
            print(f"[WARN] GapGuru: the counter did not move after Check (still {done}/{total})")
        done, total = _progress(altdriver)
        if done < total:
            click_by_name(altdriver, "QuizNextButton")
    print(f"\n[INFO] GapGuru completed ({done}/{total})")
