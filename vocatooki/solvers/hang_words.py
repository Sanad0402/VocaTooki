"""HANGWORDS: dress the figure with the clothes the sentence asks for.

Moved out of Activities/activitiesDemo.py (2026-09-22); every name is still
reachable as activitiesDemo.<name>. Since 01/12/2026 it waits for the board
(clothes marked correct on screen, the counter moving) instead of 5 s before every
read and 2 s after every press, with human floors (pace).
"""

import time

from alttester import By

from vocatooki import pace

ASM = "Assembly-CSharp"
BOARD_TIMEOUT = 10.0            # the next sentence's clothes to be on screen
ROUND_TIMEOUT = 6.0             # the counter to move once the clothes are on


def _progress(altdriver):
    try:
        a, b = altdriver.find_object(By.NAME, "ProgressText").get_text().split("/")
        return int(a), int(b)
    except Exception:                                # noqa: BLE001
        return 0, 0


def _sentence(altdriver):
    try:
        return altdriver.find_object(By.NAME, "Canvas").get_component_property(
            "HangWordsActivityManagement", "gameManager.sentance", ASM)
    except Exception:                                # noqa: BLE001
        return None


def _correct_clothes(altdriver):
    """The clothing pieces the game marks correct for the current sentence."""
    clothes = [o for o in altdriver.get_all_elements()
               if o.name.startswith("c") and "(Clone)" in o.name]
    out = []
    for c in clothes:
        try:
            if c.get_component_property("ClothesData", "isCorrect", ASM) is True:
                out.append(c)
        except Exception:                            # noqa: BLE001
            continue
    return out


def hang_words(altdriver):
    """Clicks all correct clothing items for each word."""
    done, total = _progress(altdriver)
    print(f"[INFO] HangWords: {done}/{total}")
    rounds = 0
    while total and done < total and rounds < total * 3 + 4:
        rounds += 1
        print("Current Sentence : ", _sentence(altdriver))
        correct = pace.wait_until(lambda: _correct_clothes(altdriver), timeout=BOARD_TIMEOUT,
                                  poll=0.5, floor=pace.THINK)
        if not correct:
            print("[WARN] HangWords: no correct clothes on screen; checking the counter")
            done, total = _progress(altdriver)
            continue
        for c in correct:
            c.click()
            time.sleep(pace.TAP_GAP)
        moved = pace.wait_until(lambda: _progress(altdriver)[0] > done, timeout=ROUND_TIMEOUT,
                                poll=0.4, floor=pace.AFTER_ANSWER)
        if not moved:
            print(f"[WARN] HangWords: the counter did not move (still {done}/{total}); re-reading the board")
        done, total = _progress(altdriver)
    print(f"[INFO] HangWords activity complete ({done}/{total})")
