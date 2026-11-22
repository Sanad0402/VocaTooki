"""3rd grade - LETTERS_SEARCH: find the letters in the grid.

Moved out of Activities/activitiesDemo.py unchanged (2026-09-22); every name is
still reachable as activitiesDemo.<name>.
"""

import time

from alttester import By

from vocatooki import ui_actions

# The shared 3rd-grade letters base class (LettersActivityBaseManager.cs): it
# owns the round list. Read through the base class, it answers for every
# letters activity (search, bubbles, signs).
ROUNDS_BASE = "com.kideo.learn.english.LettersActivityBaseManager"
ASM = "Assembly-CSharp"
DONE_POPUPS = ("FeedbackPopup(Clone)", "FailureFeedbackPopup(Clone)")


def letters_round(altdriver, manager_component):
    """(currentRoundIndex, number of rounds) of a letters activity, or (None, None)."""
    try:
        mgr = altdriver.find_object(By.COMPONENT, manager_component)
    except Exception:                                # noqa: BLE001
        return None, None
    try:
        idx = int(mgr.get_component_property(ROUNDS_BASE, "currentRoundIndex", ASM))
    except Exception:                                # noqa: BLE001
        idx = None
    try:
        total = len(mgr.get_component_property(ROUNDS_BASE, "availableRounds", ASM, max_depth=1) or [])
    except Exception:                                # noqa: BLE001
        total = None
    return idx, total


def letters_activity_over(altdriver):
    """The game ends a letters activity only when ALL its rounds are done (EndGame)."""
    return ui_actions.find_any(altdriver, DONE_POPUPS[0]) is not None \
        or ui_actions.find_any(altdriver, DONE_POPUPS[1]) is not None


def _uncover(altdriver, panel):
    """Drag the cover off ``panel`` the way a player does. True once a touch at
    the panel reaches the panel itself.

    Each letter hides under a CoverObject that is a DragHandler, not a button
    (LettersSearchObject.cs): a tap lands on the cover and does nothing -- the
    old solver tapped "under 'CoverObject'" every time, the round never moved,
    and each blocked tap cost ~8s of searching for a free point. The cover
    slides back on a timer, so the letter is tapped right after.
    """
    try:
        covers = altdriver.find_objects(By.NAME, "CoverObject")
    except Exception:                                # noqa: BLE001
        covers = []
    if not covers:
        return True                                  # nothing hides it
    width, height = ui_actions.screen_size(altdriver)
    width, height = width or 1280, height or 720
    step = height * 0.22

    def exposed():
        hit = ui_actions.what_is_at(altdriver, (panel.x, panel.y))
        return hit is not None and ui_actions._reaches(hit, panel)

    if exposed():
        return True
    # One direction is not always enough (live: 'clown' stayed covered after an
    # upward drag), so try the others before giving up on this pass.
    for dx, dy in ((0, step), (0, -step), (step, 0), (-step, 0)):
        try:
            covers = altdriver.find_objects(By.NAME, "CoverObject")
        except Exception:                            # noqa: BLE001
            covers = []
        if not covers:
            return exposed()
        cover = min(covers, key=lambda c: (c.x - panel.x) ** 2 + (c.y - panel.y) ** 2)
        end = [min(max(cover.x + dx, width * 0.05), width * 0.95),
               min(max(cover.y + dy, height * 0.08), height * 0.92)]
        try:
            altdriver.swipe(start=[cover.x, cover.y], end=end, duration=0.4)
        except Exception as e:                       # noqa: BLE001
            print(f"[WARN] search_3rd: could not drag the cover: {e}")
            continue
        time.sleep(0.25)
        if exposed():
            return True
    return False


def _solved(panel):
    """The game's own verdict on this letter (LettersSearchObject.solved on the
    panel's parent), or None when it cannot be read."""
    try:
        holder = panel.get_parent()
        value = holder.get_component_property("com.kideo.learn.english.LettersSearchObject",
                                              "solved", ASM)
    except Exception:                                # noqa: BLE001
        return None
    return value is True or str(value).strip().lower() == "true"


def search_3rd(altdriver, timeout=180.0):
    """LETTERS_SEARCH (3rd grade): click every word that matches, starts with or
    contains the round's target letter -- round after round until the GAME ends
    the activity.

    Rebuilt 2026-11-22: the old solver guessed the round count from the play
    mode (1 or 2) while the game plays its own round list -- 3 rounds here --
    so it stopped after round 1, printed "complete", and the retry started it
    over (user: "there are 3 rounds in search, bubbles and signs for 3rd
    grade"). The game calls EndGame only once every round is completed, so the
    result popup is the end; the round index says when a new round began.
    """
    time.sleep(2)
    start = time.time()
    current, clicked, played = None, set(), []
    target = ""
    while time.time() - start < timeout:
        if letters_activity_over(altdriver):
            break
        idx, total = letters_round(altdriver, "LettersSearchGameManager")
        if idx != current:
            current, clicked = idx, set()
            time.sleep(1.5)                          # the round's board animates in
            try:
                raw = altdriver.find_objects(By.NAME, "WordPanel")[0].get_component_property(
                    "WordPanel", "Word.letter", ASM)
                target = (raw or "").strip().lower()
            except Exception as e:                   # noqa: BLE001
                print(f"[WARN] search_3rd: target letter not readable yet ({e})")
                target = ""
            played.append(target or "?")
            print(f"[INFO] search_3rd: round {idx} of {total} — target '{target}'")
        if not target:
            time.sleep(0.8)
            current = None                           # read the target again
            continue
        try:
            panels = altdriver.find_objects(By.NAME, "WordPanel")[1:]   # [0] shows the target
        except Exception:                            # noqa: BLE001
            panels = []
        for i, panel in enumerate(panels, start=1):
            if panel.id in clicked:
                continue
            try:
                text = (panel.get_component_property("TMProWordPanel", "Word.word", ASM) or "").lower()
            except Exception:                        # noqa: BLE001
                continue
            if text and (text == target or text.startswith(target) or target in text):
                if _solved(panel):
                    clicked.add(panel.id)            # the game already counts it
                    continue
                if not _uncover(altdriver, panel):
                    # A tap through the cover does nothing: leave it for the
                    # next pass instead of tapping blind and counting it.
                    print(f"[WARN] search_3rd: word {i} '{text}' still covered — next pass")
                    continue
                panel.click()
                time.sleep(0.4)
                verdict = _solved(panel)
                if verdict is False:
                    print(f"[WARN] search_3rd: word {i} '{text}' tapped but not counted — next pass")
                    continue
                clicked.add(panel.id)
                print(f"[INFO] Clicked word {i}: '{text}'")
                time.sleep(0.3)
        time.sleep(0.8)

    over = letters_activity_over(altdriver)
    print(f"LETTERS_SEARCH RESULT: {len(played)} round(s) played (targets {played}); "
          + ("the game ended the activity." if over else
             f"NOT finished — no result popup after {timeout:.0f}s."))
