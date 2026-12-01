"""SEARCH: find the word's missing letters in the letter grid.

Moved out of Activities/activitiesDemo.py (2026-09-22); every name is still
reachable as activitiesDemo.<name>. Since 01/12/2026:

  * the grid's letters are read ONCE per word (SearchObj.letter never changes
    within a word; it was re-read for every letter, ~20 round trips a tap);
  * the cover to tap for a letter is the CoverObj nearest a grid letter with that
    character, re-listed before each tap (a tapped cover is gone);
  * the next word is waited for (the masked text changes) instead of 5 s.
"""

import time

from alttester import By

from vocatooki import pace
from vocatooki.solvers.text_utils import is_rtl

ASM = "Assembly-CSharp"
NEXT_TIMEOUT = 8.0


def _progress(altdriver):
    try:
        a, b = altdriver.find_object(By.NAME, "ProgressText").get_text().split("/")
        return int(a), int(b)
    except Exception:                                # noqa: BLE001
        return 0, 0


def _word(altdriver):
    """(full word, masked text as shown) or None while the board changes."""
    try:
        full = altdriver.find_object(By.NAME, "WordPanel").get_component_property("WordPanel", "Word.ToLower", ASM)
        shown = altdriver.find_object(By.NAME, "RTLTMPWordPanel").get_component_property("TMProWordPanel", "Text", ASM)
    except Exception:                                # noqa: BLE001
        return None
    return (full, shown) if full and shown else None


def _grid(altdriver):
    """[(letter, x, y)] for the grid's letters, read once per word."""
    out = []
    for obj in altdriver.find_objects(By.NAME, "SearchObj(Clone)"):
        try:
            letter = (obj.get_component_property("com.kideo.learn.english.SearchObj", "letter", ASM) or "").lower()
        except Exception:                            # noqa: BLE001
            continue
        if letter:
            out.append((letter, float(obj.x), float(obj.y)))
    return out


def _cover_for(altdriver, grid, letter, tapped):
    """The still-present cover nearest a grid letter reading ``letter``."""
    covers = altdriver.find_objects(By.NAME, "CoverObj")
    spots = [(x, y) for l, x, y in grid if l == letter and (x, y) not in tapped]
    best, best_d, best_spot = None, float("inf"), None
    for cover in covers:
        for sx, sy in spots:
            d = (cover.x - sx) ** 2 + (cover.y - sy) ** 2
            if d < best_d:
                best, best_d, best_spot = cover, d, (sx, sy)
    return best, best_spot


def search(altdriver):
    """Automates the Search activity by matching and tapping letters."""
    done, total = _progress(altdriver)
    previous = None
    rounds = 0
    while total and done < total and rounds < total * 2 + 4:
        rounds += 1
        word = pace.wait_for_change(lambda: _word(altdriver), previous, timeout=NEXT_TIMEOUT, floor=pace.THINK)
        if not word:
            print("[WARN] Search: no word on the board; checking the counter")
            done, total = _progress(altdriver)
            continue
        previous = word
        full_text, current_text = word
        # Hebrew/Arabic: the RTL panel reports its Text in visual (reversed)
        # order while WordPanel.Word is logical order, so reverse current_text
        # to align the underscores with full_text before diffing.
        if is_rtl(full_text):
            current_text = current_text[::-1]
        differences = [c2 for c1, c2 in zip(current_text, full_text) if c1 == "_" and c2 != "_"]
        print(f"[INFO] Search: '{full_text}' shown as '{current_text}', missing {differences}")

        grid = _grid(altdriver)
        tapped = set()
        for letter in differences:
            cover, spot = _cover_for(altdriver, grid, letter, tapped)
            if cover is None:
                print(f"[WARN] Search: no covered '{letter}' on the grid")
                continue
            cover.tap(count=1, interval=0.5, wait=True)
            tapped.add(spot)
            time.sleep(pace.TAP_GAP)

        moved = pace.wait_until(lambda: _progress(altdriver)[0] > done, timeout=6.0, poll=0.4,
                                floor=pace.AFTER_ANSWER)
        if not moved:
            print(f"[WARN] Search: the counter did not move (still {done}/{total}); re-reading the word")
        done, total = _progress(altdriver)

    print(f"[INFO] Search activity complete ({done}/{total})")
