"""MISSING_BUBBLE: pop the bubbles holding the missing letters of the word.

Rewritten 2026-11-30 after a WebGL run stopped at 6/9 while the solver believed it
had done 9/9. The old loop ran exactly N turns (N from ProgressText) with a fixed
4.5s sleep and never checked the game, so:
  * a pop that missed left the SAME word on screen and the next "turn" only
    finished it - 'friend' and 'pencil' each took two turns, 9 turns ran out at 6/9;
  * floating bubbles move between reading a position and the tap landing (worse
    on WebGL), and nothing verified the letter actually filled in;
  * for repeated letters ('s','s' / 'o','o') the second one matched the bubble it
    had just popped, from a stale list - a tap on an empty spot (or a neighbour).

Now everything is read from the game, one letter at a time:
  * loop until ProgressText reads N/N (or the FeedbackPopup is up); give up only after
    STALL_S with no progress (no letter popped, no word done) - a fixed total limit
    (240s) cut a healthy but slow WebGL run off at 7/9;
  * every pass re-reads the word and its blanks, so a missed letter is simply
    asked for again;
  * a fresh bubble list before each tap; the game is asked for the label that SHOWS
    the letter (By.TEXT) and that label's parent bubble is tapped - never by list order;
  * after a tap, wait for the blanks to shrink before the next letter; a tap that
    changed nothing is retried with the bubble's new position.

Hard mode has a COUNTDOWN and 3 hearts (BubblesActivityLevels: withTime, withLife;
a wrong bubble costs a heart), so every AltTester round trip counts - on WebGL each
one can take a second or more. The confirm and the word wait therefore read ONE
object (the shown word); BubblesGameManager.newWord is read only when the shown
word changed, and the result popup only when the counter is unreadable.
"""

import time

import alttester
from alttester import By

from vocatooki.solvers.text_utils import normalize_text

THEMED_BUBBLES = ("FairyTales(Clone)", "Moon(Clone)", "Candy(Clone)")
LABEL_NAME = "Text_1"
STALL_S = 90              # no letter popped / word done for this long -> give up
HARD_CAP_S = 900          # absolute safety cap for the whole activity
WORD_READY_S = 15         # a new word to appear after the previous one is complete
TAP_CONFIRM_S = 3.0       # a popped letter to show up in the word (fly animation 0.4s)
MAX_MISSES_PER_WORD = 12  # taps that changed nothing before re-reading the whole board
RESULT_WAIT_S = 25        # after the last word: rocket take-off (3s) + score window load


def _progress(altdriver):
    """(done, total) from ProgressText, or (None, None) when it is not readable."""
    try:
        done, total = altdriver.find_object(By.NAME, "ProgressText").get_text().split("/")
        return int(done.strip()), int(total.strip())
    except Exception:                                # noqa: BLE001 - between words / closing
        return None, None


def _finished(altdriver):
    done, total = _progress(altdriver)
    if done is not None and total and done >= total:
        return True
    if done is not None:
        return False                                 # counter readable and short: still playing
    try:
        return any(o.enabled for o in altdriver.find_objects(By.NAME, "FeedbackPopup(Clone)"))
    except Exception:                                # noqa: BLE001
        return False


def _partial(altdriver):
    """The word as shown ('f_i_n_'), one round trip; None while the board rebuilds."""
    try:
        return altdriver.find_object(By.NAME, "text").get_text() or None
    except Exception:                                # noqa: BLE001
        return None


def _new_word(altdriver):
    try:
        return altdriver.find_object(By.NAME, "BubblesGameManager").get_component_property(
            "com.kideo.learn.english.BubblesGameManager", "newWord", "Assembly-CSharp") or None
    except Exception:                                # noqa: BLE001
        return None


def _consistent(full, partial):
    """The shown word belongs to ``full``: same length, every shown letter matches.

    Between words the display and BubblesGameManager.newWord switch at different
    moments (seen live 2026-11-30: newWord still 'father' while the board already
    showed 'ca__') - pairing them then asks for the wrong letters.
    """
    if not full or not partial or len(full) != len(partial):
        return False
    return all(p == "_" or normalize_text(p) == normalize_text(f) for p, f in zip(partial, full))


def _missing(full, partial):
    return [c2 for c1, c2 in zip(partial, full) if c1 == "_" and c2 != "_"]


def _bubble_name(altdriver):
    try:
        bg = altdriver.find_object(By.NAME, "bubbles_activity").get_component_property(
            "com.kideo.learn.english.BubblesActivityManagerScript", "currentBackground_.name",
            "Assembly-CSharp")
    except Exception:                                # noqa: BLE001
        bg = ""
    return f"Bubble_{bg}" if bg in THEMED_BUBBLES else "Bubble(Clone)"


def _find_bubble_for(altdriver, bubble_name, letter):
    """A live bubble whose own label reads ``letter``, or None. Two round trips."""
    bubbles = altdriver.find_objects(By.NAME, bubble_name)
    by_id = {b.id: b for b in bubbles}
    target = normalize_text(letter)
    hits = [o for o in altdriver.find_objects(By.TEXT, letter) if o.name == LABEL_NAME]
    if not hits and target != letter:
        hits = [o for o in altdriver.find_objects(By.TEXT, target) if o.name == LABEL_NAME]
    for label in hits:
        owner = by_id.get(getattr(label, "transformParentId", None))
        if owner is not None:
            return owner
    if hits and not any(getattr(h, "transformParentId", None) in by_id for h in hits):
        # Labels not parented to their bubble in this theme: order-based pairing,
        # only when the two lists line up one to one.
        labels = altdriver.find_objects(By.NAME, LABEL_NAME)
        if len(labels) == len(bubbles):
            hit_ids = {h.id for h in hits}
            for label, owner in zip(labels, bubbles):
                if label.id in hit_ids:
                    return owner
    return None


def _wait_for_word(altdriver, timeout=WORD_READY_S):
    """(full, partial) of the word on the board that still has blanks and whose newWord
    agrees with the display; (None, None) on timeout / when the game is over.
    A completed word shows no blanks, so the next word needs no bookkeeping."""
    end = time.time() + timeout
    last_check = 0.0
    while time.time() < end:
        partial = _partial(altdriver)
        if partial and "_" in partial:
            full = _new_word(altdriver)
            if _consistent(full, partial):
                return full, partial
        if time.time() - last_check > 4:            # the game may have ended / shown Try Again
            last_check = time.time()
            if _finished(altdriver):
                return None, None
        time.sleep(0.5)
    return None, None


def bubbels(altdriver):
    """Solve Missing Bubble from the game's own state (see the module docstring)."""
    print("[INFO] Starting Bubbels activity...")
    done, total = _progress(altdriver)
    print(f"[INFO] Total words to solve: {total} (done {done})")
    bubble_name = _bubble_name(altdriver)
    started = time.time()
    last_progress = started
    words = 0

    def alive():
        now = time.time()
        return now - last_progress < STALL_S and now - started < HARD_CAP_S

    while alive() and not _finished(altdriver):
        full, partial = _wait_for_word(altdriver)
        if full is None:
            if _finished(altdriver):
                break
            print("[WARN] No new word on the board yet, waiting...")
            continue
        missing = _missing(full, partial)
        done, total = _progress(altdriver)
        print(f"[INFO] Solving word {(done or 0) + 1} of {total}: '{full}' shown as '{partial}', "
              f"missing {missing}")
        misses = 0
        while missing and misses < MAX_MISSES_PER_WORD and alive():
            letter = missing[0]
            try:
                bubble = _find_bubble_for(altdriver, bubble_name, letter)
            except alttester.exceptions.NotFoundException:
                bubble = None
            if bubble is None:
                misses += 1
                time.sleep(0.4)          # bubbles still spawning / drifting in
                continue
            try:
                bubble.click()           # a real screen tap at its live position (parrot_guard)
            except alttester.exceptions.NotFoundException:
                pass                     # popped / gone between finding and tapping
            # Did that letter land? ONE read per poll: the shown word.
            before = len(missing)
            end = time.time() + TAP_CONFIRM_S
            moved_on = False
            while time.time() < end:
                now_partial = _partial(altdriver)
                if now_partial is None or len(now_partial) != len(full) or (
                        "_" not in now_partial and now_partial != partial):
                    moved_on = True      # word complete / next word building
                    break
                if _consistent(full, now_partial):
                    missing = _missing(full, now_partial)
                    partial = now_partial
                    if len(missing) < before:
                        break
                else:
                    moved_on = True      # a different word is on the board already
                    break
                time.sleep(0.3)
            if moved_on:
                missing = []
            elif len(missing) >= before:
                misses += 1
                print(f"[WARN] tap on '{letter}' did not register (bubble moved?) - retrying")
            else:
                last_progress = time.time()
                print(f"[INFO] Popped '{letter}'")
        if missing:
            print(f"[WARN] '{full}' still missing {missing} after {misses} misses - re-reading the board")
        else:
            words += 1
            last_progress = time.time()
            print(f"[INFO] Word '{full}' completed")

    # Prove the end: after the last word the game plays the timer's rocket take-off
    # (3s) and then loads the score window, so the counter is unreadable for a few
    # seconds while nothing is on screen yet. Wait for N/N or the result popup here,
    # or the activity runner's short result check records a finished-but-unproven run.
    end = time.time() + RESULT_WAIT_S
    finished = _finished(altdriver)
    while not finished and time.time() < end:
        time.sleep(1.0)
        finished = _finished(altdriver)
    done, total = _progress(altdriver)
    state = "complete (result screen / N/N seen)" if finished else f"NOT complete ({done}/{total})"
    print(f"[INFO] Bubbels activity {state} - {words} word(s) solved this attempt")
