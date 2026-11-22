"""3rd grade - LETTERS_BUBBLES: pop the bubbles holding the right letters.

Moved out of Activities/activitiesDemo.py unchanged (2026-09-22); every name is
still reachable as activitiesDemo.<name>.
"""

import logging
import time

from alttester import By

from vocatooki.solvers.third_grade.letters_search import (ASM, letters_activity_over,
                                                          letters_round)

# Voca Tooki's prefab, and Kideo Land's (same script, KL_ prefix).
BUBBLE_NAMES = ("LettersBubble(Clone)", "KL_LettersBubble(Clone)")
BUBBLE = "com.kideo.learn.english.LettersBubble"


def bubbels_activity_3rd(altdriver, timeout=180.0):
    """LETTERS_BUBBLES (3rd grade): pop every bubble whose letter or word starts
    with the round's target letter -- round after round until the GAME ends the
    activity.

    Rebuilt 2026-11-22: the old loop stopped the first time a scan found no
    matching bubble. Between rounds -- while the next round's bubbles float in
    -- that is always true, so it quit after round 1 of 3 (user: "there are 3
    rounds in search, bubbles and signs for 3rd grade"). The game calls EndGame
    only once every round is completed, so the result popup is the end.
    """
    logging.info("[Bubbles] Starting LettersBubbles activity")
    time.sleep(2)
    start = time.time()
    current, played, popped = None, [], 0
    target = ""
    while time.time() - start < timeout:
        if letters_activity_over(altdriver):
            break
        idx, total = letters_round(altdriver, "LettersBubblesGameManager")
        if idx != current or not target:
            current = idx
            try:
                raw = altdriver.find_objects(By.NAME, "WordPanel")[0].get_component_property(
                    "WordPanel", "Word.letter", ASM)
                target = (raw or "").strip().lower()
            except Exception:                        # noqa: BLE001 - board still building
                target = ""
            if target:
                played.append(target)
                logging.info(f"[Bubbles] round {idx} of {total} — target '{target}'")
            else:
                time.sleep(0.8)
                continue
        bubbles = []
        for name in BUBBLE_NAMES:
            try:
                bubbles = altdriver.find_objects(By.NAME, name)
            except Exception:                        # noqa: BLE001
                bubbles = []
            if bubbles:
                break
        for bubble in bubbles:
            text = ""
            for field in ("alphabet.letter", "alphabet.word"):
                try:
                    text = (bubble.get_component_property(BUBBLE, field, ASM) or "").strip().lower()
                except Exception:                    # noqa: BLE001
                    text = ""
                if text:
                    break
            if text and (text == target or text.startswith(target)):
                try:
                    bubble.click()
                    popped += 1
                    logging.debug(f"[Bubbles] popped '{text}'")
                except Exception:                    # noqa: BLE001 - it floated off / popped
                    pass
        time.sleep(0.6)                              # new bubbles float in between rounds

    over = letters_activity_over(altdriver)
    print(f"LETTERS_BUBBLES RESULT: {len(played)} round(s) played (targets {played}), "
          f"{popped} bubble(s) popped; "
          + ("the game ended the activity." if over else
             f"NOT finished — no result popup after {timeout:.0f}s."))
