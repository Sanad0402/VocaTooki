"""The "build the sentence from word tiles" quizzes: ECHO_ORDER and TRANSLATION_WIZ.

Both are a ContextBuilderQuiz: ``correctAnswer_`` is the sentence, the tiles are
``Text`` objects inside tile buttons, QuizCheckButton checks, QuizNextButton moves
on. Shared since 01/12/2026 and driven by the game's state:

  * the next sentence is waited for (``correctAnswer_`` changes), not slept for
    (it was 2-2.5 s per sentence plus 1 s after Next);
  * a tile is pressed THROUGH THE SCREEN at its label's position, so its parent
    button takes the tap without a get_parent() round trip per tile on screen
    (a sentence of 6 words among 12 tiles cost 24 extra calls);
  * presses keep a person's gap (pace.TAP_GAP), and the check waits a full second
    after the last tile: the game marks a correct answer WRONG when Check lands
    while the last tile is still flying in (translation-wiz-check-race, 0.2 s).
"""

import time

from alttester import By

from vocatooki import pace, ui_actions
from vocatooki.solvers.text_utils import normalize_text

ASM = "Assembly-CSharp"
QUIZ = "com.kideo.learn.english.ContextBuilderQuiz"
# How long the next sentence may take to come up after Next.
NEXT_TIMEOUT = 8.0
# The last tile's fly-in before Check may be pressed (the check race).
BEFORE_CHECK = 1.0


def _progress(altdriver):
    try:
        a, b = altdriver.find_object(By.NAME, "ProgressText").get_text().split("/")
        return int(a), int(b)
    except Exception:                                # noqa: BLE001
        return 0, 0


def _sentence(altdriver, names):
    for name in names:
        objs = altdriver.find_objects(By.NAME, name)
        if objs:
            return objs[0].get_component_property(QUIZ, "correctAnswer_", ASM) or ""
    return ""


def _tiles(altdriver):
    """{normalized word: [Text objects]} for the word tiles on screen."""
    try:
        width, height = (float(v) for v in altdriver.get_application_screensize())
    except Exception:                                # noqa: BLE001
        width = height = 0.0
    out = {}
    for t in altdriver.find_objects(By.NAME, "Text"):
        if width and not (0 <= t.x <= width and 0 <= t.y <= height):
            continue                                 # a hidden copy presses nothing
        try:
            word = normalize_text(t.get_text() or "")
        except Exception:                            # noqa: BLE001
            continue
        if word:
            out.setdefault(word, []).append(t)
    return out


def _press_tile(altdriver, label_obj):
    """Tap the tile at its label's live position; the button owning the label takes it."""
    outcome = ui_actions.press_on_screen(altdriver, label_obj, label=getattr(label_obj, "name", "Text"))
    if not outcome:
        try:
            label_obj.get_parent().click()           # the object press, when the screen could not be used
        except Exception:                            # noqa: BLE001
            pass


def solve(altdriver, names, label, tap_gap=pace.TAP_GAP):
    """Build every sentence of the quiz whose object is one of ``names``."""
    done, total = _progress(altdriver)
    print(f"[INFO] {label}: {done}/{total} sentences")
    previous = ""
    rounds = 0
    while total and done < total and rounds < total * 2 + 4:
        rounds += 1
        sentence = pace.wait_for_change(lambda: _sentence(altdriver, names), previous,
                                        timeout=NEXT_TIMEOUT, floor=pace.THINK)
        if not sentence:
            print(f"[WARN] {label}: no sentence to build for question {done + 1}")
            done, total = _progress(altdriver)
            continue
        if sentence == previous:
            print(f"[WARN] {label}: the sentence did not change after Next; checking the counter")
        previous = sentence
        print(f"[INFO] {label}: sentence {done + 1}/{total}: {sentence}")
        words = [normalize_text(w) for w in sentence.split() if w.strip()]
        tiles = _tiles(altdriver)
        used = {}
        for word in words:
            pool = tiles.get(word) or []
            n = used.get(word, 0)
            if n >= len(pool):
                print(f"[WARN] {label}: no tile for '{word}'")
                continue
            _press_tile(altdriver, pool[n])
            used[word] = n + 1
            time.sleep(tap_gap)
        time.sleep(max(0.0, BEFORE_CHECK - tap_gap))  # the last tile lands before Check
        ui_actions.click_by_name(altdriver, "QuizCheckButton")
        moved = pace.wait_until(lambda: _progress(altdriver)[0] > done, timeout=5.0, poll=0.3,
                                floor=pace.AFTER_ANSWER)
        if not moved:
            print(f"[WARN] {label}: the counter did not move after Check (still {done}/{total})")
        done, total = _progress(altdriver)
        if done < total:
            ui_actions.click_by_name(altdriver, "QuizNextButton")
    print(f"[INFO] {label} activity complete ({done}/{total})")
    return done, total
