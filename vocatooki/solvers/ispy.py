"""ISPY: find the object that matches the word.

Moved out of Activities/activitiesDemo.py (2026-09-22); every name is still
reachable as activitiesDemo.<name>. Since 01/12/2026 it waits for the next
question (the game's current word changes) instead of 5 s per item, and for the
counter after a press instead of 2 s, with human floors (pace).
"""

import time

from alttester import By

from vocatooki import pace

ASM = "Assembly-CSharp"
TEXT_VARIANTS = ('GridElementWithText(Clone)', 'GridElementWithText white(Clone)',
                 'GridElementWithText brown(Clone)')
IMAGE_VARIANTS = ('GridElementWithImage(Clone)', 'GridElementWithImage white(Clone)',
                  'GridElementWithImage brown(Clone)')
NEXT_TIMEOUT = 8.0
# How long after the word changes the grid takes a tap. Measured 01/12/2026
# (22:25): the grid is still and in place after 3 s and a tap then is swallowed;
# a tap at 5 s counts. So the old 5 s stays as the floor here.
READY_S = 5.0


def _progress(altdriver):
    try:
        a, b = altdriver.find_object(By.NAME, "ProgressText").get_text().split("/")
        return int(a), int(b)
    except Exception:                                # noqa: BLE001
        return 0, 0


def _current_word(altdriver):
    try:
        return altdriver.find_object(By.NAME, 'Canvas').get_component_property(
            'ISpyLevelGenerator', 'currentQuestion.word.word', ASM)
    except Exception:                                # noqa: BLE001
        return None


def _first_available(altdriver, variants):
    for name in variants:
        objs = altdriver.find_objects(By.NAME, name)
        if objs:
            return objs
    return []


def _grid_still(altdriver, timeout=5.0, poll=0.3):
    """Wait until the grid elements stop moving: a new grid animates in with
    every word, and a tap made 3 s after the word changed was swallowed every
    second item (01/12/2026 21:02). Two listings in a row at the same places."""
    deadline = time.time() + timeout
    last = None
    while time.time() < deadline:
        elements = _first_available(altdriver, TEXT_VARIANTS) + _first_available(altdriver, IMAGE_VARIANTS)
        now = sorted((round(float(e.x)), round(float(e.y))) for e in elements)
        if now and now == last:
            return True
        last = now
        time.sleep(poll)
    return False


def ispy(altdriver):
    """Solves the Ispy activity by pressing the grid element the game marks correct."""
    print("[INFO] Starting Ispy activity...")
    done, total = _progress(altdriver)
    print(f"[INFO] Total items to find: {total} (done {done})")
    previous = None
    rounds = 0
    while total and done < total and rounds < total * 2 + 4:
        rounds += 1
        word = pace.wait_for_change(lambda: _current_word(altdriver), previous,
                                    timeout=NEXT_TIMEOUT, floor=0.0)
        previous = word
        print(f"[INFO] Solving item {done + 1} of {total}: {word}")
        time.sleep(READY_S)                          # counted from the word's change, not the wait's start
        _grid_still(altdriver)
        answers = _first_available(altdriver, TEXT_VARIANTS) + _first_available(altdriver, IMAGE_VARIANTS)
        pressed = False
        for answer in answers:
            try:
                handler = answer.get_component_property('ClickHandeler', 'onClick.Method.Name', ASM)
            except Exception as e:                   # noqa: BLE001
                print(f"[WARN] Error processing answer: {e}")
                continue
            if handler == 'OnCorrectClick':
                answer.click()
                pressed = True
                print("[INFO] Correct answer clicked")
                break
        if not pressed:
            print(f"[WARN] Ispy: no correct element among {len(answers)} on screen")
        moved = pace.wait_until(lambda: _progress(altdriver)[0] > done, timeout=5.0, poll=0.3,
                                floor=pace.AFTER_ANSWER)
        if not moved:
            print(f"[WARN] Ispy: the counter did not move after the press (still {done}/{total})")
        done, total = _progress(altdriver)
    print(f"[INFO] Ispy activity complete ({done}/{total})")
