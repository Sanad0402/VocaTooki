"""Running activities: opening them, the solver table, finish-to-pass, evidence frames.

Moved out of Utilities/utilsdemo.py unchanged (2026-09-22); every name is still
reachable as utilsdemo.<name>.
"""

import contextlib
from datetime import datetime
import itertools
import logging
import time
from alttester import By

from vocatooki import instructions_parrot, login_session, pace, scene_names, scenes, ui_actions


FAILED_ACTIVITIES = set()


activity_report = []


def handle_level_flow(altdriver):
    """Play every activity of the open level, from the activity selection.

    Arrival is WAITED for (the scene settles, the thumbs exist) before anything
    is read, and after every activity the activity list is waited for again
    before the next thumb is pressed — a thumb press made while the result
    popup is still up lands on the popup, and the level then died with "list
    index out of range" after ONE activity (live, 2026-10-06). The list is one
    press away from a finished activity; the map is never visited in between.
    """
    from vocatooki import map_navigation           # same layer: import late
    scenes.wait_for_scene_ready(altdriver, label="level")
    current_scene = scenes._current_scene(altdriver)

    if current_scene == scene_names.ACTIVITY_SELECTION_SCENE:
        print("[INFO] Executing opened level flow")
    else:
        print("[INFO] Handling not-yet-opened level flow")
        ui_actions.click_by_name(altdriver, "nextButton")
        assert scenes.wait_for_scene(altdriver, map_navigation.VENDING_SCENE, timeout=20), \
            f"[FAIL] Expected vending scene (on {scenes._current_scene(altdriver)})"
        assert map_navigation.pick_vending_prize(altdriver), \
            f"[FAIL] Expected activity selection after the vending machine (on {scenes._current_scene(altdriver)})"

    assert wait_for_activity_list(altdriver), \
        f"[FAIL] the activity list did not appear (on {scenes._current_scene(altdriver)})"
    activities = altdriver.find_objects(By.NAME, "ActivityThumb")
    assert len(activities) == 3, f"[FAIL] Expected 3 activities, found {len(activities)}"
    total = len(activities)

    for i in range(total):
        run_activity(altdriver, activities[i])
        # Out of the activity and back on ITS list — proven, not assumed.
        if not when_finish_activity(altdriver):
            leave_activity(altdriver)
        assert wait_for_activity_list(altdriver), \
            f"[FAIL] the activity list did not come back after activity {i + 1}/{total} " \
            f"(on {scenes._current_scene(altdriver)})"
        activities = altdriver.find_objects(By.NAME, "ActivityThumb")
        assert len(activities) >= total, \
            f"[FAIL] only {len(activities)} thumbs after activity {i + 1}/{total}"


# How long the activity selection may take to come back after an activity,
# counting the result popup's close animation and the list rebuilding.
ACTIVITY_LIST_TIMEOUT = 25


def _on_activity_list(altdriver):
    """On the activity selection, with its thumbs — not inside an activity."""
    scene = scenes._current_scene(altdriver)
    if scene is not None and scene != scene_names.ACTIVITY_SELECTION_SCENE:
        return False
    return ui_actions.find_any(altdriver, scene_names.ACTIVITY_SELECTION_SCENE_MARKER) is not None


def wait_for_activity_list(altdriver, timeout=ACTIVITY_LIST_TIMEOUT):
    """Wait for the activity selection to be back AND settled. Bool.

    The scene flips before the thumbs are rebuilt, and the thumbs exist before
    the screen has finished arranging itself — a press in either window is
    swallowed. So: the scene, then the thumbs, then the scene stops growing.
    """
    end = time.time() + timeout
    while time.time() < end:
        if _on_activity_list(altdriver):
            scenes.wait_for_scene_ready(altdriver, label=scene_names.ACTIVITY_SELECTION_SCENE)
            return True
        time.sleep(0.5)
    return _on_activity_list(altdriver)

def _get_current_activity_with_retry(altdriver, prev_scene=None, max_attempts=10, waits=(1, 2, 3, 5, 8, 13, 20, 30)):
    """
    Polls AltTesterUtils.GetCurrentActivity until it returns a non-empty value
    and (optionally) different from prev_scene. Returns the scene string or None.
    """
    import time

    last_err = None
    for attempt in range(1, max_attempts + 1):
        try:
            scene = ui_actions.call_method(altdriver, "AltTesterUtils", "GetCurrentActivity")
            if scene:
                # If we know what we were before, ensure it changed
                if prev_scene is None or scene != prev_scene:
                    print(f"[DEBUG] GetCurrentActivity attempt {attempt}: '{scene}'")
                    return scene
                else:
                    print(f"[DEBUG] attempt {attempt}: scene still '{scene}' (same as before), retrying...")
            else:
                print(f"[DEBUG] attempt {attempt}: empty scene, retrying...")
        except Exception as e:
            last_err = e
            print(f"[WARN] GetCurrentActivity attempt {attempt} failed: {e}")

        # wait before next attempt
        wait = waits[attempt - 1] if attempt - 1 < len(waits) else waits[-1]
        time.sleep(wait)

    print(f"[ERROR] Could not obtain a new activity after {max_attempts} attempts.")
    if last_err:
        print(f"[ERROR] Last error: {last_err}")
    return None


# How long to keep clearing an activity's intro before giving up on it.
ACTIVITY_INTRO_TIMEOUT = 20


# How long nothing may need clearing before the intro counts as over. The bubble
# can scale up a beat AFTER the blocker goes, so "nothing right now" is not the
# same as "nothing coming". Where SceneHints is read the game flags the talk
# before it lowers the blocker, so there is no gap and this is only a margin.
ACTIVITY_INTRO_QUIET = 1.0


# How long an activity is given to fetch its lesson files and build its board.
ACTIVITY_LOAD_TIMEOUT = 60


def wait_for_activity_board(altdriver, scene="", timeout=ACTIVITY_LOAD_TIMEOUT):
    """Wait until the activity's OWN board exists, not just its scene name.

    An activity reports its scene about a second after it is opened and then
    sits on a loading screen -- "טוען... מוריד קבצי שיעור" with a download size,
    measured live entering SEARCH -- while it fetches the lesson files. Nothing
    of the activity is on screen yet, so anything that asks "is the parrot up?"
    in that window is answered "no" about a screen that has not been built, and
    the intro then arrives AFTER the check has passed.

    The activity's own distinctive objects are the honest signal. An activity
    with no entry in ACTIVITY_UI_MARKERS falls back to the scene settling.
    """
    markers = activity_markers(scene)
    if markers and ui_actions.wait_for_any(altdriver, markers, timeout=timeout):
        return True
    return scenes.wait_for_scene_ready(altdriver, label=scene or "activity")


def clear_activity_intro(altdriver, scene="", timeout=ACTIVITY_INTRO_TIMEOUT,
                         quiet_for=ACTIVITY_INTRO_QUIET, poll=0.5):
    """Get the instructions parrot off the board BEFORE a solver touches it.

    Two separate things arrive with an opening activity and they do NOT arrive
    together: the full-screen `BlockScreenWithoutClick`, and the parrot's own
    bubble, which can scale up a second or two after the blocker has gone.
    Clearing once on entry therefore hands the solver a board with the parrot
    still on it -- every press lands on the intro and the activity scores
    nothing, which reads exactly like a solver that cannot play.

    Waits for the BOARD first (see wait_for_activity_board): declaring the intro
    over while the activity is still downloading is the same mistake in a
    different coat.

    Then keeps clearing until the blocker, the bubble AND the instruction WORDS
    have all stayed away for `quiet_for` seconds -- the parrot speaks its
    instructions and only then goes, so a solver must not start while there is
    still text on the board (user, 2026-09-01).
    Returns True when it had to clear something.
    """
    wait_for_activity_board(altdriver, scene)
    # Let the screen settle before the first read: a bubble caught while it is
    # still scaling in, or words caught mid-typing, are not a state to act on.
    time.sleep(instructions_parrot.READ_SETTLE)
    deadline = time.time() + timeout
    acted, quiet_since = False, None
    st = {}
    while time.time() < deadline:
        # One observer, shared with the parrot guard: the blocker is clicked at
        # once, a bubble whose words are still changing is left to finish, and
        # the icon is pressed only once a finished bubble has outstayed its
        # patience -- pressing it mid-sequence toggles the bubble open and
        # shut against the intro (seen live 2026-10-06, four times per activity).
        busy = instructions_parrot.observe(altdriver, st, blocker_tries=3, blocker_settle=1.0)
        if busy:
            acted, quiet_since = True, None
        else:
            quiet_since = quiet_since or time.time()
            if time.time() - quiet_since >= quiet_for:
                if acted:
                    logging.info("[Activity] intro cleared — the board is free")
                return acted
        time.sleep(poll)
    logging.warning(f"[Activity] the intro was still appearing after {timeout}s; "
                    f"solving anyway")
    return acted


# The three frames every solved activity leaves behind: the board as it opened,
# the board once the solver finished with it, and the result screen. Three is
# enough to see WHAT was played and that the game accepted it, and few enough
# that a ten-lesson run does not bury the report.
ACTIVITY_FRAMES = ("1-start", "2-mid", "3-feedback")


# The MID frame is taken while the solver plays, not after it: before every
# click/tap (parrot_guard.ACTION_HOOKS) the progress counter is read, at most
# once a second, and the first time it reaches HALF (4/8) the frame is shot.
# An activity with no counter gets it 15s into the solve instead. (User,
# 2026-09-22: frames 2 and 3 used to be taken seconds apart at the end.)
MID_FRAME_FALLBACK_SECONDS = 15.0


# The result popup animates in (stars, score) -- a frame shot the instant it
# appears catches it half-drawn. Wait this long before the feedback frame
# (user, 2026-09-29).
FEEDBACK_FRAME_DELAY = 2.0


_MID = {"driver": None, "scene": "", "taken": False, "checked": 0.0, "since": 0.0}


def _mid_activity_frame(driver):
    """ACTION_HOOK: shoot the mid frame once the activity is half done."""
    st = _MID
    if st["taken"] or st["driver"] is None or st["driver"] is not driver:
        return
    now = time.time()
    if now - st["checked"] < 1.0:
        return
    st["checked"] = now
    done, total = read_activity_progress(driver)
    halfway = bool(total) and done >= max(1, total // 2)
    no_counter_late = not total and now - st["since"] >= MID_FRAME_FALLBACK_SECONDS
    if halfway or no_counter_late:
        st["taken"] = True
        activity_frame(driver, st["scene"], ACTIVITY_FRAMES[1])
        logging.info(f"[shots] mid frame for {st['scene']}"
                     + (f" at {done}/{total}" if total else " (no counter, 15s in)"))


def _watch_mid_frame(driver, scene):
    """Arm (scene given) or disarm (scene None) the mid-frame hook."""
    _MID.update(driver=driver if scene else None, scene=scene or "",
                taken=False, checked=0.0, since=time.time())


# What proves the game itself accepted the activity. FeedbackPopup(Clone) is the
# shared result screen; "prev" is the older marker and is kept as a fallback,
# though it is weak -- the side toolbar carries one during play too.
ACTIVITY_RESULT_MARKERS = ("FeedbackPopup(Clone)", "ResultPanel", "WinDialog",
                           "KideoLandFeedbackPopup(Clone)")


# The end-of-activity popups in BOTH games. Kideo Land ships the same popups as
# prefab variants named after the game; Voca Tooki never shows those names, so
# looking for them changes nothing there.
SUCCESS_POPUPS = ("FeedbackPopup(Clone)", "KideoLandFeedbackPopup(Clone)")
FAILURE_POPUPS = ("FailureFeedbackPopup(Clone)", "KideoLandFailureFeedbackPopup(Clone)")


def _any_present(altdriver, names):
    """True when any of ``names`` is on screen."""
    return any(ui_actions.find_any(altdriver, name) is not None for name in names)


# Short on purpose: this is only used to LABEL the last frame, so a long wait
# would add dead time to every activity that ends some other way.
ACTIVITY_RESULT_TIMEOUT = 8


# Which level the activities being played belong to. The lesson runs set it
# around each level (level_context); without it every play of an activity in a
# run shared ONE frame folder, so a medium/hard row showed whichever frames the
# browser loaded first (the easy ones), and the report GUESSED the level from
# how often the activity had appeared (user, 2026-10-12).
_LEVEL = {"lesson": None, "level": ""}
_PLAYS = itertools.count(1)


@contextlib.contextmanager
def level_context(lesson=None, level=""):
    """Activities played inside this block are filed under this lesson + level."""
    previous = dict(_LEVEL)
    _LEVEL.update(lesson=lesson, level=str(level or ""))
    try:
        yield
    finally:
        _LEVEL.update(previous)


def play_key(activity, level=None, lesson=None):
    """One key per PLAY of an activity: 'PUZZLES-hard-L5-007'. Its frames get
    their own folder, so no later play overwrites them."""
    level = _LEVEL["level"] if level is None else level
    lesson = _LEVEL["lesson"] if lesson is None else lesson
    parts = [activity] + ([level] if level else []) + ([f"L{lesson}"] if lesson is not None else [])
    return "-".join(str(p) for p in parts) + f"-{next(_PLAYS):03d}"


def play_fields(key, level=None):
    """What a report row needs to show THIS play's frames and its real level."""
    try:
        from runner import screenshots as _screenshots   # local: runner imports us
        fields = {"shots_run": _screenshots.evidence_run_id(key)}
    except Exception:                                    # noqa: BLE001
        fields = {}
    level = _LEVEL["level"] if level is None else level
    if level:
        fields["difficulty"] = str(level).title()
    return fields


def activity_frame(altdriver, scene, phase):
    """Save one numbered frame for an activity. Never raises, never blocks."""
    try:
        from runner import screenshots as _screenshots   # local: runner imports us
        return _screenshots.evidence(altdriver, phase, tc_id=scene)
    except Exception as e:                              # noqa: BLE001
        logging.debug(f"[shots] frame '{phase}' for {scene} not taken: {e}")
        return None


def wait_for_activity_result(altdriver, timeout=25, poll=1.0):
    """True once the activity's result screen is up.

    The solver returning only says the SOLVER finished; this says the GAME
    accepted it. An activity that never reaches its result screen is not a pass
    (see the never-pass-without-verifying rule).
    """
    deadline = time.time() + timeout
    while time.time() < deadline:
        for marker in ACTIVITY_RESULT_MARKERS:
            if ui_actions.find_any(altdriver, marker) is not None:
                return True
        time.sleep(poll)
    return False


# 3rd-grade letters activities are played as THREE ENTRIES from the activity
# list: the game does not move on to the next part by itself -- the player goes
# back and opens the activity again (the 2nd entry holds two inner rounds,
# which the solver plays until the game's result popup). PASSED only when all
# entries ended with the game's result, each with its own evidence frame
# (user, 2026-11-22).
MULTI_ENTRY_ACTIVITIES = {"LETTERS_SEARCH": 3, "LETTERS_BUBBLES": 3, "LETTERS_SORTING": 3}

# Where the thumb that opened the activity being played sits (its x on the list).
# Set by run_activity; a solver that restarts a stuck board (TETRIS) re-opens the
# activity by this position when the thumb titles are localised and no title matches.
CURRENT_THUMB_X = None


def _thumb_at(altdriver, x):
    """The activity thumb nearest ``x`` on the list. Thumb titles are localised
    (Arabic on some accounts), the layout is not -- so position finds it."""
    try:
        thumbs = altdriver.find_objects(By.NAME, "ActivityThumb")
    except Exception:                                # noqa: BLE001
        return None
    return min(thumbs, key=lambda t: abs(t.x - x)) if thumbs else None


def _open_activity_again(altdriver, scene, thumb_x):
    """Open ``scene`` from the activity list. True once it is open.

    Neither title nor position can be trusted alone: titles are localised, and
    the thumbs can come back in another order (live 2026-11-22: the thumb that
    had opened LETTERS_SEARCH opened LETTERS_SLIDER_TRACING on the next visit).
    So the nearest thumb is tried first and the scene that ACTUALLY opens
    decides; a wrong one is left by one back press and the next thumb tried.
    """
    try:
        count = len(altdriver.find_objects(By.NAME, "ActivityThumb"))
    except Exception:                                # noqa: BLE001
        count = 0
    for i in range(max(count, 1)):
        try:
            thumbs = sorted(altdriver.find_objects(By.NAME, "ActivityThumb"),
                            key=lambda t: abs(t.x - thumb_x))
        except Exception:                            # noqa: BLE001
            return False
        if i >= len(thumbs) or not ui_actions._press(thumbs[i], altdriver):
            return False
        deadline = time.time() + 60
        opened = ""
        while time.time() < deadline:
            opened = scenes._current_scene(altdriver)
            if opened and opened != scene_names.ACTIVITY_SELECTION_SCENE:
                break
            time.sleep(1)
        if opened == scene:
            scenes.wait_for_scene(altdriver, scene, timeout=20)     # let it finish building
            return True
        logging.info(f"[Activity] that thumb opened {opened or 'nothing'}, not {scene} — "
                     f"back to the list for the next one")
        if not back_to_activity_list(altdriver) or not wait_for_activity_list(altdriver):
            return False
    return False


def _play_more_entries(altdriver, scene, solver, play, thumb_x, total):
    """Entries 2..``total`` of a multi-entry activity: back to the list, open the
    same thumb, solve until the game's result popup, one frame per entry.
    Raises AssertionError naming the entry that did not end."""
    for entry in range(2, total + 1):
        if not when_finish_activity(altdriver):
            leave_activity(altdriver)
        if not wait_for_activity_list(altdriver):
            raise AssertionError(f"{scene} entry {entry}/{total}: the activity list did not "
                                 f"come back (scene {scenes._current_scene(altdriver)})")
        if not _open_activity_again(altdriver, scene, thumb_x):
            raise AssertionError(f"{scene} entry {entry}/{total}: no thumb on the list opened "
                                 f"it again (scene {scenes._current_scene(altdriver)})")
        instructions_parrot.dismiss_replay_popup(altdriver)
        clear_activity_intro(altdriver, scene)
        print(f"[INFO] {scene}: entry {entry}/{total}")
        for attempt in range(1, 4):
            try:
                solver(altdriver)
            except Exception as e:                   # noqa: BLE001
                print(f"[WARN] {scene} entry {entry} failed on attempt {attempt}/3: {e}")
                if attempt == 3:
                    raise
                time.sleep(2)
                continue
            if wait_for_activity_result(altdriver, timeout=ACTIVITY_RESULT_TIMEOUT):
                break
            if attempt == 3:
                raise AssertionError(f"{scene} entry {entry}/{total} was not played to the end: "
                                     f"no result screen after 3 attempts")
            print(f"[WARN] {scene} entry {entry}: no result yet (attempt {attempt}/3)")
        time.sleep(FEEDBACK_FRAME_DELAY)
        activity_frame(altdriver, play, f"entry-{entry}-of-{total}-done")
    print(f"{scene} RESULT: {total}/{total} entries played, each ended with the game's "
          f"result screen (one evidence frame per entry)")


def _reopen_if_left(altdriver, scene, thumb_x, attempt):
    """Before another attempt: if the game is on the activity list (the solver left
    the activity), open it again by the thumb's POSITION (titles are localised).
    Raises when it cannot, so the next attempt is not spent solving nothing."""
    if not _on_activity_list(altdriver):
        return
    if thumb_x is None or not _open_activity_again(altdriver, scene, thumb_x):
        raise AssertionError(f"{scene}: left on the activity list after attempt {attempt}/3 "
                             f"and it could not be opened again")
    clear_activity_intro(altdriver, scene)
    logging.info(f"[Activity] {scene} opened again for attempt {attempt + 1}/3")


def run_activity(altdriver, activity):
    import time
    from datetime import datetime
    import traceback
    try:
        thumb_x = activity.x                         # to open the same activity again
    except Exception:                                # noqa: BLE001
        thumb_x = None
    global CURRENT_THUMB_X
    CURRENT_THUMB_X = thumb_x
    # --- capture previous scene before clicking ---
    try:
        prev_scene = ui_actions.call_method(altdriver, "AltTesterUtils", "GetCurrentActivity")
    except Exception as e:
        print(f"[WARN] Failed to get previous scene (before click): {e}")
        prev_scene = None

    time.sleep(pace.THINK)                           # a person looks at the list, then taps
    if not ui_actions._press(activity, altdriver):
        # No press could be delivered at all (off screen and no object press
        # either). Say so, rather than wait 20 minutes for an activity that
        # was never asked for.
        last = ui_actions.INPUT_FINDINGS[-1] if ui_actions.INPUT_FINDINGS else {}
        record_failure(altdriver, "ACTIVITY THUMB",
                       f"the activity thumb could not be pressed: {last.get('kind', '?')}"
                       + (f" by '{last['blocker']}'" if last.get("blocker") else ""))
        return
    # The activity scene loads in 2-4 s; it used to be a flat 10 s here plus
    # 5/8/15/40/120/240 s between polls (23 minutes on a board that never opened,
    # 01/12/2026). Poll from 2 s on, backing off to ~2.5 minutes in all.
    time.sleep(2)

    # --- get new scene with retries ---
    scene = _get_current_activity_with_retry(altdriver, prev_scene=prev_scene, max_attempts=12,
                                             waits=(1, 1, 2, 2, 3, 5, 8, 13, 20, 30, 30))
    if not scene:
        # We never detected a new activity; treat as unmapped/not detected
        activity_report.append({
            "activity": "UNMAPPED_OR_NOT_DETECTED",
            "status": "SKIPPED",
            "error": "Could not detect new activity after click (GetCurrentActivity timed out).",
            "duration": "0s",
            "platform": getattr(altdriver, "platform", "Unknown")
        })
        print("[SKIPPED] No new activity detected after click.")
        return

    start_time = datetime.now()

    if scene in FAILED_ACTIVITIES:
        print(f"[SKIPPED] Previously failed activity: {scene}")
        activity_report.append({
            "activity": scene,
            "status": "SKIPPED",
            "error": "Previously failed",
            "duration": "0s",
            "platform": getattr(altdriver, "platform", "Unknown")
        })
        return

    # THE scene -> solver table (vocatooki/solvers/registry.py) - one table for every path.
    activity_map = get_activity_solver_map()

    if scene not in activity_map:
        print(f"[WARN] Unknown activity '{scene}' — marking as UNMAPPED.")
        activity_report.append({
            "activity": scene,
            "status": "SKIPPED",
            "error": "No mapping defined",
            "duration": "0s",
            "platform": getattr(altdriver, "platform", "Unknown")
        })
        return

    print(f"[INFO] Running activity: {scene}")
    play = play_key(scene)                  # this play's own frame folder
    # --- Handle optional "Last Attempt" popup (PlaceHolder only) ---
    try:
        placeholder = None
        try:
            placeholder = altdriver.find_object(By.NAME, "PlaceHolder")
        except Exception:
            pass

        if placeholder:
            try:
                is_active = placeholder.get_component_property(
                    "UnityEngine.GameObject", "activeInHierarchy", "UnityEngine.CoreModule"
                )
            except Exception:
                is_active = True  # fallback: if found, assume active

            if is_active:
                print("[INFO] 'Last Attempt' popup detected — clicking 'Yes'.")
                try:
                    ui_actions._press(altdriver.find_object(By.NAME, "Yes"), altdriver)
                    time.sleep(0.3)  # quick settle
                except Exception as e:
                    print(f"[WARN] Could not click 'Yes': {e}")
    except Exception as popup_err:
        print(f"[WARN] Could not process 'Last Attempt' popup: {popup_err}")

    # The instructions parrot covers the board with BlockScreenWithoutClick when
    # an activity opens; until it is clicked away every press lands on it.
    # Wait the parrot OUT, do not just knock once: the bubble can arrive after
    # the blocker leaves, and a solver that starts under it scores nothing.
    clear_activity_intro(altdriver, scene)
    activity_frame(altdriver, play, ACTIVITY_FRAMES[0])       # the board as it opened
    _watch_mid_frame(altdriver, play)                         # frame 2 is shot mid-solve

    try:
        if scene == 'CROSSWORD2':
            # The board builds its grid and keyboard after the scene opens; wait
            # for them (it was a flat 15 s, most of it idle).
            ready = pace.wait_until(
                lambda: altdriver.find_objects(By.NAME, "FillLetter") and altdriver.find_objects(By.NAME, "Letter"),
                timeout=15, poll=0.5, floor=pace.THINK)
            print("[INFO] CROSSWORD2 board " + ("ready" if ready else "not seen within 15 s - playing anyway"))

        # THREE attempts before this counts as a failure — the same rule the
        # guest walk and the exams follow. Solvers re-read the board, so a
        # second run finishes what a lost drag left behind instead of failing
        # the whole lesson (and burning the activity into FAILED_ACTIVITIES,
        # which makes every later lesson skip it).
        #
        # A lesson run must play the activity TO THE END (user, 2026-09-22):
        # FROGGER was reported PASSED after 2:06 with blanks still empty,
        # because "the solver returned" was all that was checked. So after each
        # attempt the game itself is asked whether it finished; an unfinished
        # activity is played again, and after three it FAILS with the reason.
        for attempt in range(1, 4):
            try:
                activity_map[scene](altdriver)
            except Exception as solver_error:
                # The solver may have tripped over the game's result popup
                # (ui_actions.RoundOver): a WON round is simply finished.
                finished, note = activity_finished(altdriver, settle=1.0)
                if finished:
                    print(f"[INFO] {scene}: the solver stopped on the result screen ({note})")
                    break
                print(f"[WARN] {scene} failed on attempt {attempt}/3: {solver_error}")
                if attempt == 3:
                    raise
                retry_lost_activity(altdriver)                 # a LOST round: Retry first
                _reopen_if_left(altdriver, scene, thumb_x, attempt)
                time.sleep(2)
                continue

            finished, note = activity_finished(altdriver)
            if finished is None and _on_activity_list(altdriver):
                # The solver came back ON THE ACTIVITY LIST: it left the game (TETRIS
                # with a stuck board it could not re-enter, 01/12/2026) and nothing
                # was finished. "No counter to judge by" must never read as a pass
                # when the activity is not even open any more.
                finished, note = False, "the solver left the activity and came back on the activity list"
            if finished is not False:            # True, or no counter to judge by
                if attempt > 1:
                    print(f"[INFO] {scene} solved on attempt {attempt}/3")
                if finished is None:
                    logging.warning(f"[Activity] {scene}: {note} — cannot prove it "
                                    f"was played to the end; not counted as a failure")
                break
            print(f"[WARN] {scene} not finished on attempt {attempt}/3: {note}")
            if attempt == 3:
                raise AssertionError(f"{scene} was not played to the end: {note}")
            retry_lost_activity(altdriver)
            _reopen_if_left(altdriver, scene, thumb_x, attempt)
            time.sleep(2)


        _watch_mid_frame(altdriver, None)                     # solving is over
        # OBSERVED, NOT ENFORCED -- and that was a hard-won distinction.
        #
        # Requiring a result screen here looked right ("the solver finishing is
        # not the same as the game accepting it") but it FAILED A WORKING
        # ACTIVITY: TURTLE_ISLAND solved for 4m12s, finished normally, and was
        # then failed for not showing any of these three names. It had been
        # passing for months. Worse, the failure put it in FAILED_ACTIVITIES, so
        # every later lesson skipped it untried.
        #
        # The marker list was only ever confirmed for the tracing activities, so
        # it cannot speak for the rest. Until there is a per-activity list built
        # from what each one really shows, a missing result screen is worth
        # SAYING and nothing more.
        result_seen = wait_for_activity_result(altdriver, timeout=ACTIVITY_RESULT_TIMEOUT)
        if result_seen:
            time.sleep(FEEDBACK_FRAME_DELAY)       # let the popup finish drawing
        else:
            logging.warning(
                f"[Activity] {scene}: no result screen seen in "
                f"{ACTIVITY_RESULT_TIMEOUT}s (looked for "
                f"{', '.join(ACTIVITY_RESULT_MARKERS)}). The solver finished, so "
                f"this is NOT counted as a failure — but nothing here proves the "
                f"game accepted it.")
        entries = MULTI_ENTRY_ACTIVITIES.get(scene, 1)
        if entries > 1:
            if not result_seen:
                raise AssertionError(f"{scene} entry 1/{entries} ended without the game's "
                                     f"result screen")
            activity_frame(altdriver, play, f"entry-1-of-{entries}-done")
            if thumb_x is None:
                raise AssertionError(f"{scene}: the thumb's position was not read, so "
                                     f"entries 2-{entries} could not be opened")
            _play_more_entries(altdriver, scene, activity_map[scene], play, thumb_x, entries)
        else:
            activity_frame(altdriver, play, ACTIVITY_FRAMES[2])    # the final feedback

        end_time = datetime.now()
        activity_report.append({
            "activity": scene,
            "status": "PASSED",
            "error": "",
            "duration": str(end_time - start_time),
            "platform": getattr(altdriver, "platform", "Unknown"),
            **play_fields(play),
        })

    except Exception as e:
        error_msg = traceback.format_exc()
        _watch_mid_frame(altdriver, None)
        print(f"[EXCEPTION] Activity {scene} failed: {e}")
        FAILED_ACTIVITIES.add(scene)

        # Three attempts are spent: photograph the screen BEFORE the recovery
        # below navigates away from it.
        shot = ui_actions.capture_failure_screenshot(altdriver, f"activity_{scene}")

        end_time = datetime.now()
        activity_report.append({
            "activity": scene,
            "status": "FAILED",
            "error": error_msg,
            "duration": str(end_time - start_time),
            "screenshot": shot,
            "platform": getattr(altdriver, "platform", "Unknown"),
            **play_fields(play),
        })

        # --- Recovery flow (unchanged, with safety checks) ---
        try:
            print(f"[INFO] Trying to exit activity '{scene}' after failure...")
            when_finish_activity(altdriver)
        except Exception as exit_err:
            print(f"[WARN] Could not click Back after failure: {exit_err}")
            print(f"[RECOVERY] Attempting full recovery flow...")

            try:
                ui_actions.call_method(altdriver, "AltTesterUtils", "Logout")
                time.sleep(5)
                login_session.login(altdriver)
                time.sleep(5)
                ui_actions.click_by_name(altdriver, "GO-Map")
                time.sleep(5)
                print("[RECOVERY] Recovery flow completed.")
            except Exception as recovery_err:
                print(f"[CRITICAL] Recovery flow failed: {recovery_err}")
                print("[CRITICAL] Attempting to restart the App...")
                try:
                    altdriver.stop()
                    time.sleep(5)
                    if hasattr(altdriver, "start"):
                        altdriver.start()
                    time.sleep(10)
                    login_session.login(altdriver)
                    time.sleep(5)
                    ui_actions.click_by_name(altdriver, "GO-Map")
                    time.sleep(5)
                    print("[RECOVERY] App Restart recovery completed.")
                except Exception as restart_err:
                    print(f"[FATAL] App Restart failed: {restart_err}")
                    print("[FATAL] Test execution cannot proceed after multiple recovery attempts.")


def leave_activity(altdriver, marker=None, scene=None, timeout=10):
    """Leave the open activity the way a user does; the scene load is a recorded last resort.

    Presses the activity's own exits (``back_to_activity_list``: prev, back,
    close) and waits for ``marker`` (an object) or ``scene`` to show. Only
    when that fails is ``AltTesterUtils.LoadPreviousScene`` called, and that
    is recorded as a ``bypassed`` finding — the app's own exit was not what
    got us out, and the report says so. Returns True when out.
    """
    marker = marker or scene_names.ACTIVITY_SELECTION_SCENE_MARKER

    def out():
        if scene is not None:
            return scenes._current_scene(altdriver) == scene
        return ui_actions.find_any(altdriver, marker) is not None

    if out():
        return True
    back_to_activity_list(altdriver, timeout=timeout)
    if out():
        return True
    ui_actions.record_finding("bypassed", "LoadPreviousScene",
                              note=f"the activity's own exits did not bring back "
                                   f"{scene or marker}; the scene was loaded directly")
    try:
        ui_actions.call_method(altdriver, "AltTesterUtils", "LoadPreviousScene")
    except Exception as e:                           # noqa: BLE001
        logging.warning(f"[Activity] LoadPreviousScene failed: {e}")
        when_finish_activity(altdriver)
    end = time.time() + timeout
    while time.time() < end:
        if out():
            return True
        time.sleep(0.5)
    return out()


# The end-of-activity popups, won or lost. Each carries its own ExitButton,
# and each sits OVER the side toolbar: a touch on 'prev' under one lands on
# the popup (live 2026-10-06, every activity), so the popup is closed FIRST.
RESULT_POPUPS = ("FeedbackPopup(Clone)", "KideoLandFeedbackPopup(Clone)",
                 "FailureFeedbackPopup(Clone)")


def _close_result_popup(altdriver):
    """Press the result popup's own ExitButton if one is up. Returns the popup's name or ""."""
    for popup_name in RESULT_POPUPS:
        popup = ui_actions.find_any(altdriver, popup_name)
        if popup is None:
            continue
        try:
            exit_button = popup.find_object_from_object(By.NAME, "ExitButton")
        except Exception:                            # noqa: BLE001 - a popup without one
            continue
        if ui_actions._press(exit_button, altdriver):
            logging.info(f"[Activity] closed '{popup_name}' with its ExitButton")
            return popup_name
    return ""


def when_finish_activity(altdriver, retries=3, delay=1, timeout=ACTIVITY_LIST_TIMEOUT):
    """Leave the finished activity the way a user does, and PROVE the list is back.

    Order: the result popup's own ExitButton (it covers everything else), then
    the toolbar's 'prev' / the activity's back controls if the board is what is
    left. After every press the activity selection is waited for — thumbs on
    screen and the scene settled — so the next thumb press never lands on a
    popup or a half-built list. Returns True once the list is back.
    """
    logging.info("Attempting to exit activity")
    deadline = time.time() + max(float(timeout), retries * 8.0)
    while time.time() < deadline:
        if _on_activity_list(altdriver):
            scenes.wait_for_scene_ready(altdriver, label=scene_names.ACTIVITY_SELECTION_SCENE)
            logging.info("Back on the activity list.")
            return True
        pressed = _close_result_popup(altdriver)
        if not pressed:
            for name in ACTIVITY_EXITS:
                obj = ui_actions.find_any(altdriver, name)
                if obj is not None and ui_actions._press(obj, altdriver):
                    logging.info(f"[Activity] pressed '{name}' to leave the activity")
                    pressed = name
                    break
        if not pressed:
            scene = scenes._current_scene(altdriver)
            if scene == scene_names.MAP_SCENE:
                logging.info("Already out on the map — nothing to exit.")
                return False
            time.sleep(delay)
            continue
        ui_actions.wait_for_any(altdriver, scene_names.ACTIVITY_SELECTION_SCENE_MARKER, timeout=8)

    logging.error(f"Failed to exit the activity in {timeout}s "
                  f"(on {scenes._current_scene(altdriver)})")
    return False


# ---------------------------------------------------------------------------
# Reusable primitives for Rally-generated activity tests (additive only —
# nothing above is changed). A generated test composes these:
#   login -> enter_level_number -> open_level_to_activities
#         -> solve_activity_in_level -> Logout
# ---------------------------------------------------------------------------
def get_activity_solver_map():
    """Scene name -> solver function: THE table, from vocatooki/solvers/registry.py.

    run_activity, the guest walk, Treasure Island and the generated activity
    tests all dispatch through it. Returns a copy, so a caller can never change
    the table for everyone else.
    """
    # Imported here, not at the top: the solvers import from this module.
    from vocatooki.solvers.registry import SOLVERS
    return dict(SOLVERS)


ACTIVITY_EXITS = ("prev", "BackButton", "X", "CloseButton", "Close")


# What each activity puts on screen, taken from the objects its own solver
# drives. Only DISTINCTIVE names are listed: "Canvas", "Button" and "Text"
# exist in every scene and would prove nothing. An activity missing from this
# map is checked against the generic marker instead — and never fails a run on
# that basis, because absence of a marker we never established is not evidence.
ACTIVITY_UI_MARKERS = {
    "BEE_CAREFUL": ("BeeCareful_activity", "WordPanel"),
    "BRICKOUT": ("Paddle", "Ball"),
    "CROSSWORD": ("CrosswordActivity", "WordsToFindPanel"),
    "CROSSWORD2": ("FillLetter", "RTLTMPWordPanel"),
    "FROGGER": ("FroggerGameManager", "Frogger"),
    "GAP_GURU": ("QuizWordToggle(Clone)",),
    "LETTERS_BUBBLES": ("LettersBubbles_activity", "LettersBubble(Clone)"),
    "LETTERS_SEARCH": ("LettersSearch_activity", "WordPanel"),
    "LISTEN_FIND": ("ListenFind_activity", "ListenFindGameManager"),
    "MEMMORY_CARDS": ("ImageCardPrefab(Clone)", "TextCardPrefab(Clone)"),
    "MISSING_BUBBLE": ("BubblesGameManager", "bubbles_activity"),
    "PARASHOOT": ("ParashootGameManager", "FireButton"),
    "PUZZLES": ("PuzzlesManager",),
    "RADAR": ("radarObj", "Radar_activity"),
    "SEARCH": ("SearchObj(Clone)", "WordPanel"),
    "SENTENCE_COMPLETION_QUIZ": ("RTLTMPWordPanel",),
    "TETRIS": ("LeftArrow", "DownArrow"),
    "TRANSLATION_WIZ": ("ContextTranslationWizQuiz(Clone)",),
    "TURTLE_ISLAND": ("RTLTMPWordPanel",),
    "TYPE_IT_RIGHT": ("ContextTypingItQuiz(Clone)", "InputField"),
}


def activity_markers(scene):
    """The scene's markers from ACTIVITY_UI_MARKERS, each prefab name followed by
    its Kideo Land twin, or () when the scene has none.

    Kideo Land ships the same activity prefabs with a `KL_` prefix
    (`ContextTranslationWizQuiz(Clone)` is `KL_ContextTranslationWizQuiz(Clone)`).
    Without the twin, a KL board never matches and the board wait sits out its
    whole timeout before falling back. Only `(Clone)` names are prefabs; the
    rest are scene objects and are left alone.
    """
    out = []
    for name in ACTIVITY_UI_MARKERS.get(scene or "", ()):
        out.append(name)
        if name.endswith("(Clone)") and not name.startswith("KL_"):
            out.append("KL_" + name)
    return tuple(out)


# The progress counter ("3/6") is up in nearly every activity, so it stands in
# for the scenes above that have nothing distinctive of their own.
ACTIVITY_GENERIC_MARKERS = ("ProgressText",)


def validate_activity_ui(altdriver, scene, timeout=8):
    """``(ok, known, note)`` — are THIS activity's own elements on screen?

    "The scene changed" only says the app navigated; it does not say the
    activity drew itself. This looks for the objects the activity's own solver
    drives, so a scene that loads empty is caught here rather than as a solver
    failure later.

    ``known`` is False when the scene has no markers established for it — the
    caller must not fail a run on that, since it would be reporting our own
    ignorance as a defect.
    """
    known = scene in ACTIVITY_UI_MARKERS
    markers = activity_markers(scene) or ACTIVITY_GENERIC_MARKERS

    found, deadline = set(), time.time() + timeout
    while True:
        for marker in markers:
            if marker not in found and ui_actions.find_any(altdriver, marker) is not None:
                found.add(marker)
        if found or time.time() >= deadline:
            break
        time.sleep(0.5)

    # A prefab counts as found under either game's name; never report the twin
    # of one that was found as "missing".
    present = found | {"KL_" + m for m in found} | {m[3:] for m in found if m.startswith("KL_")}
    missing = [m for m in markers if m not in present]
    if not found:
        return False, known, f"none of {list(markers)} are on screen"
    return True, known, (f"found {sorted(found)}"
                         + (f" (missing {missing})" if missing else ""))


def back_to_activity_list(altdriver, timeout=10):
    """Leave the open activity and land back on ITS activity list. Bool.

    Used by BOTH flows — a logged-in user's activity walk pays the same round
    trip as a guest's. Waits on the thumbs rather than a scene name or a flat
    sleep: they are what the next thumb press needs, and they prove the list is
    rebuilt and ready, usually well before a fixed wait would have expired.
    """
    if ui_actions.find_any(altdriver, scene_names.ACTIVITY_SELECTION_SCENE_MARKER) is not None:
        return True
    for name in ACTIVITY_EXITS:
        obj = ui_actions.find_any(altdriver, name)
        if obj is None or not ui_actions._press(obj):
            continue
        logging.info(f"[Guest] left the activity via '{name}'")
        if ui_actions.wait_for_any(altdriver, scene_names.ACTIVITY_SELECTION_SCENE_MARKER, timeout=timeout):
            return True
    return ui_actions.find_any(altdriver, scene_names.ACTIVITY_SELECTION_SCENE_MARKER) is not None


def _infer_scene_from_title(title):
    """The activity scene a printed thumb title stands for, or ""."""
    from runner.test_generator import RallyTestGenerator      # local: avoids a cycle
    hay = (title or "").strip().lower()
    best = ""
    for keyword, scene in RallyTestGenerator.ACTIVITY_SCENES.items():
        if keyword in hay and len(keyword) > len(best or ""):
            best, best_scene = keyword, scene
    return best_scene if best else ""


def _solve_open_activity(altdriver, scene, label="", settle_tries=10):
    """Play the activity that is ALREADY open; True once the game shows its
    finish feedback.

    Playing it in place is what avoids ``LastAttempetPopUp``: backing out and
    re-entering the same activity raises the "last attempt" notice over the
    board, the solver then plays against a blocked screen, and the attempt
    scores nothing. Some activities also open on an intro scene
    ("WordsMatchingOpenningScene") before the playable one, so the scene is
    given a chance to settle into something the solver map knows.
    """
    solvers = get_activity_solver_map()
    solver = solvers.get(scene)
    for _ in range(settle_tries):
        if solver is not None:
            break
        time.sleep(2.5)
        now = scenes._current_scene(altdriver)
        if now and now != scene and now in solvers:
            logging.info(f"[Guest] '{scene}' settled into '{now}'")
            scene, solver = now, solvers[now]
    if solver is None:
        logging.warning(f"[Guest] no solver mapped for scene '{scene}' ({label})")
        return False

    instructions_parrot.dismiss_replay_popup(altdriver)
    # The instructions parrot blocks the whole screen until it is clicked, and
    # every press the solver makes would land on the blocker, not the board.
    instructions_parrot.dismiss_screen_blocker(altdriver)
    try:
        solver(altdriver)
    except Exception as e:                       # noqa: BLE001
        logging.error(f"[Guest] the {scene} solver raised: {str(e)[:140]}")
        return False
    return wait_for_finish_feedback(altdriver, timeout=40)


def read_activity_progress(altdriver):
    """(done, total) from the activity's ProgressText, or (0, 0) if unreadable."""
    try:
        a, b = altdriver.find_object(By.NAME, "ProgressText").get_text().split("/")
        return int(a), int(b)
    except Exception:
        return 0, 0


def activity_finished(altdriver, settle=8.0):
    """Did the game reach the END of this activity? Returns (True/False/None, note).

    True  - the success screen is up, or the progress counter reached its total
    False - the game was lost, or the counter stopped short ("stopped at 3/8")
    None  - no counter and no result screen: nothing to judge by (TURTLE_ISLAND
            ends on neither), so the caller must not call that a failure

    Gives the game ``settle`` seconds first: the last answer animates before the
    counter ticks and the feedback screen opens.
    """
    deadline = time.time() + settle
    done = total = 0
    while True:
        if _any_present(altdriver, FAILURE_POPUPS):
            return False, "the game was lost (Try Again screen)"
        if _any_present(altdriver, SUCCESS_POPUPS):
            return True, "the success screen is showing"
        done, total = read_activity_progress(altdriver)
        if total and done >= total:
            return True, f"progress {done}/{total}"
        if time.time() >= deadline:
            break
        time.sleep(0.5)
    if total:
        return False, f"stopped at {done}/{total}"
    return None, "no progress counter or result screen"


def retry_lost_activity(altdriver):
    """On the Try Again screen, press Retry so the next attempt has a board."""
    if _any_present(altdriver, FAILURE_POPUPS) and \
            ui_actions.find_any(altdriver, "RetryButton") is not None:
        ui_actions.press_object(altdriver, "RetryButton", settle=4.0)
        logging.info("[Activity] the game was lost — pressed Retry for the next attempt")


def wait_for_finish_feedback(altdriver, timeout=25):
    """True once the activity's final feedback screen is showing.

    On successful completion the game plays the score/feedback screen, whose
    exit button is named "prev" — the same one when_finish_activity clicks.
    Its appearance is the observable proof the game REGISTERED the completion,
    which "the solver returned" alone does not prove.
    """
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            if altdriver.find_object(By.NAME, "prev"):
                return True
        except Exception:
            pass
        time.sleep(1.5)
    return False


# Unity activity scene -> the title printed on its thumb in
# ActivitySelectionScene. Read off the live app: the thumbs are all named
# "ActivityThumb", but each one has a title label above it, so the target
# activity can be picked directly instead of opening them one by one.
ACTIVITY_UI_TITLES = {
    "PIPES": ("pipes",),
    "BRICKOUT": ("break out", "brickout", "breakout"),
    "RINGS": ("rings",),
    "PARASHOOT": ("parashoot", "parachute"),
    "TURTLE_ISLAND": ("turtle island", "turtle"),
    "PUZZLES": ("puzzle", "puzzles"),
    "CROSSWORD": ("crossword",),
    "CROSSWORD2": ("crossword",),
    "MISSING_BUBBLE": ("missing bubble", "bubble"),
    "GAP_GURU": ("gap guru",),
    "TYPE_IT_RIGHT": ("type it right",),
    "FROGGER": ("frogger", "frog"),
    "RADAR": ("radar",),
    "TETRIS": ("tetris",),
    "MEMMORY_CARDS": ("memory", "memory cards"),
    "LISTEN_FIND": ("listen", "listen & find", "listen and find"),
    "SEARCH": ("search",),
    "HANGWORDS": ("hangwords", "hang words"),
    "BEE_CAREFUL": ("bee careful", "bee"),
    "ISPY": ("i spy", "ispy"),
    "ECHO_ORDER": ("echo order", "echo"),
    "TRANSLATION_WIZ": ("translation wiz", "translation"),
    "UNSCRAMBLE_QUIZ": ("unscramble", "lexi match"),
}


# The lesson title sits well above the thumb row; activity titles are printed
# directly over their own thumb, so a title belongs to the thumb it lines up
# with horizontally — within a share of the thumbs' own spacing. This pixel
# value is only the fallback when a single thumb gives no spacing to read.
_TITLE_X_TOLERANCE = 60


def list_level_activities(altdriver):
    """Read ActivitySelectionScene: which activity is on which thumb.

    Every thumb is named "ActivityThumb" and every label "Text - RTLTMP", but
    a label shares its thumb's x position, so they pair up by proximity.

    Returns ``[{"title": "Break Out", "thumb": <AltObject>, "x": 792}, ...]``
    in on-screen (left-to-right) order. Titles that cannot be read come back
    empty rather than raising — the caller falls back to probing.
    """
    try:
        thumbs = altdriver.find_objects(By.NAME, "ActivityThumb")
    except Exception as e:  # noqa: BLE001
        logging.warning(f"[Activity] could not list thumbs: {e}")
        return []

    labels = []
    try:
        for t in altdriver.find_objects(By.NAME, "Text - RTLTMP"):
            try:
                text = (t.get_text() or "").strip()
            except Exception:
                continue
            if text:
                labels.append((t.x, text))
    except Exception as e:  # noqa: BLE001
        logging.warning(f"[Activity] could not read activity titles: {e}")

    out = []
    reach = ui_actions.cluster_tolerance([o.x for o in thumbs],
                                         fallback=ui_actions.scaled(altdriver, _TITLE_X_TOLERANCE, 720))
    for th in sorted(thumbs, key=lambda o: o.x):
        best, best_dx = "", None
        for x, text in labels:
            dx = abs(x - th.x)
            if dx <= reach and (best_dx is None or dx < best_dx):
                best, best_dx = text, dx
        out.append({"title": best, "thumb": th, "x": th.x})
    return out


def find_activity_thumb(altdriver, target_scene, title_hint=None):
    """The thumb whose printed title is ``target_scene``'s activity, or None.

    ``title_hint`` is the exact label seen when the test was generated (e.g.
    "Break Out"); it is tried first, then the aliases in ACTIVITY_UI_TITLES.
    Returning None is normal (older builds, unlabelled thumbs) and makes the
    caller fall back to opening thumbs one by one.
    """
    activities = list_level_activities(altdriver)
    if not activities:
        return None

    wanted = [str(title_hint).strip().lower()] if title_hint else []
    wanted += [a for a in ACTIVITY_UI_TITLES.get(target_scene, ())]
    # Last resort: the scene name itself ("PIPES" -> "pipes").
    wanted.append(str(target_scene).replace("_", " ").lower())

    seen = [a["title"] for a in activities]
    logging.info(f"[Activity] this level offers: {seen}")
    for want in wanted:
        if not want:
            continue
        for a in activities:
            title = (a["title"] or "").strip().lower()
            if not title:
                continue
            if title == want or want in title or title in want:
                logging.info(f"[Activity] '{a['title']}' matches {target_scene} — clicking it directly")
                return a["thumb"]
    logging.info(f"[Activity] no printed title matches {target_scene} ({seen}) — probing thumbs")
    return None


def _play_activity(altdriver, target_scene, solvers, result):
    """Solve the activity that is already open and fill in ``result``.

    Shared by both selection paths (title match / thumb probing) so the
    completion checks are identical either way.
    """
    result["found"] = True
    instructions_parrot.dismiss_replay_popup(altdriver)          # replayed activities are blocked by it
    instructions_parrot.dismiss_screen_blocker(altdriver)        # so is the instructions parrot
    solvers[target_scene](altdriver)
    time.sleep(2)
    done, tot = read_activity_progress(altdriver)
    result["done"], result["total"] = done, tot
    if tot > 0 and done < tot:
        logging.error(f"[Activity] {target_scene} INCOMPLETE at {done}/{tot} "
                      f"— staying on the activity for the failure screenshot")
        return result
    result["feedback"] = wait_for_finish_feedback(altdriver)
    if not result["feedback"]:
        logging.error(f"[Activity] {target_scene} reached {done}/{tot} but the "
                      f"final feedback screen never appeared")
        return result
    when_finish_activity(altdriver)
    time.sleep(2)
    return result


def activity_completed(result):
    """Did this activity really finish? (the one definition, used everywhere)

    A result dict is always truthy, so completion is judged on its fields: the
    activity was reached, its progress ran to the end, and the game showed the
    feedback screen that registers it.
    """
    result = result or {}
    total = result.get("total")
    return bool(result.get("found") and total
                and result.get("done") == total and result.get("feedback"))


def solve_activity_in_level(altdriver, target_scene, title_hint=None, attempts=3):
    """Solve an activity, RETRYING before it counts as a failure.

    Every flow in the project reaches an activity through here — the guest
    walk, the lesson-range modes and the generated Rally tests — so the retry
    rule lives here rather than in any one caller: a lost drag, or a press that
    landed while a screen was still animating, is not the same thing as an
    activity that cannot be completed. Between attempts it goes back to the
    activity list, so the activity is played from the top instead of resuming a
    half-finished board.
    """
    result = {"found": False, "done": 0, "total": 0, "feedback": False}
    for attempt in range(1, max(1, attempts) + 1):
        if attempt > 1:
            logging.warning(
                f"[Activity] '{target_scene}' not completed "
                f"(found={result.get('found')} "
                f"{result.get('done')}/{result.get('total')} "
                f"feedback={result.get('feedback')}) — attempt {attempt}/{attempts}")
            back_to_activity_list(altdriver)
        result = _solve_activity_once(altdriver, target_scene, title_hint=title_hint)
        if activity_completed(result):
            if attempt > 1:
                logging.info(f"[Activity] '{target_scene}' completed on attempt {attempt}")
            return result
    # Out of attempts: photograph the screen it could not get past. Nothing is
    # navigated afterwards, so this is the state a human would need to see.
    result["screenshot"] = ui_actions.capture_failure_screenshot(
        altdriver, f"activity_{target_scene}")
    logging.error(f"[Activity] '{target_scene}' not completed after {attempts} attempts "
                  f"(progress {result.get('done')}/{result.get('total')})")
    return result


def _solve_activity_once(altdriver, target_scene, title_hint=None):
    """One attempt: open ``target_scene``'s activity in the current level,
    solve AND VERIFY it.

    Picks the right activity by the title printed on its thumb (see
    ``find_activity_thumb``). Only when no title matches does it fall back to
    the old behaviour of opening each thumb in turn and asking the game which
    activity it landed on.

    Returns a result dict — callers must assert on its fields, not on
    truthiness (a dict is always truthy):
        found    the target activity was reached
        done/total  the activity's final progress ("6/6"); a solver that stops
                 short (e.g. 1/6) is NOT completion even though it returned
        feedback the final feedback screen appeared (the game registered it)
    On failure nothing is exited/navigated, so a failure screenshot captures
    the actual stuck screen.
    """
    result = {"found": False, "done": 0, "total": 0, "feedback": False}
    solvers = get_activity_solver_map()
    if target_scene not in solvers:
        logging.error(f"[Activity] No solver mapped for '{target_scene}'")
        return result

    # Preferred path: click the thumb whose printed title is the target.
    thumb = find_activity_thumb(altdriver, target_scene, title_hint=title_hint)
    if thumb is not None:
        try:
            prev_scene = ui_actions.call_method(altdriver, "AltTesterUtils", "GetCurrentActivity")
        except Exception:
            prev_scene = None
        thumb.click()
        time.sleep(2)                                # the scene loads in 2-4 s; the poll does the rest
        scene = _get_current_activity_with_retry(altdriver, prev_scene=prev_scene)
        if scene == target_scene:
            return _play_activity(altdriver, target_scene, solvers, result)
        # The label promised one activity and the game opened another: don't
        # solve the wrong game — go back and fall through to probing.
        logging.warning(f"[Activity] title matched but the game opened '{scene}', "
                        f"not {target_scene} — falling back to probing")
        leave_activity(altdriver)

    thumbs = altdriver.find_objects(By.NAME, "ActivityThumb")
    total = len(thumbs)
    logging.info(f"[Activity] {total} activities in this level; hunting {target_scene}")

    for i in range(total):
        thumbs = altdriver.find_objects(By.NAME, "ActivityThumb")
        if i >= len(thumbs):
            break
        try:
            prev_scene = ui_actions.call_method(altdriver, "AltTesterUtils", "GetCurrentActivity")
        except Exception:
            prev_scene = None
        thumbs[i].click()
        time.sleep(2)
        scene = _get_current_activity_with_retry(altdriver, prev_scene=prev_scene)
        if scene == target_scene:
            logging.info(f"[Activity] Found {target_scene} at thumb {i}; solving")
            return _play_activity(altdriver, target_scene, solvers, result)
        # Not the one — back out to the activity SELECTION and try the next.
        # Never out to the map: that would cost a level re-entry per thumb.
        logging.info(f"[Activity] thumb {i} opened '{scene}', not {target_scene}; going back")
        leave_activity(altdriver)
        # Wait for the thumbs instead of a flat sleep — the list is usually
        # back well inside a second, and when it is not, pressing the exit
        # ourselves beats sleeping and hoping.
        if not ui_actions.wait_for_any(altdriver, scene_names.ACTIVITY_SELECTION_SCENE_MARKER, timeout=8):
            back_to_activity_list(altdriver)

    logging.error(f"[Activity] {target_scene} not found among {total} thumbs")
    return result


def record_failure(altdriver, label, error, difficulty=None):
    """One FAILED row, with a screenshot of the screen it failed on.

    For the flows that used to catch an exception and only LOG it: a level
    that could not be left, an exam that raised, a probe that found the map
    dead. A row is what the run's verdict and the report are built from; a
    log line is not.
    """
    shot = ui_actions.capture_failure_screenshot(altdriver, label) if altdriver is not None else ""
    row = {"activity": label, "status": "FAILED", "error": str(error)[:600],
           "duration": "0s", "screenshot": shot,
           "platform": getattr(altdriver, "platform", "Unknown")}
    if difficulty:
        row["difficulty"] = str(difficulty).title()
    activity_report.append(row)
    return row


def write_activity_report(f, lesson_num=None, lesson_id=None):
    difficulty_labels = ["Easy", "Medium", "Hard"]
    activity_occurrences = {}  # Tracks occurrence count for each activity

    f.write("📊 ACTIVITY EXECUTION REPORT\n")
    f.write("=" * 40 + "\n\n")

    for entry in activity_report:
        activity = entry['activity']
        platform = entry.get('platform', 'Unknown')
        count = activity_occurrences.get(activity, 0)

        # A row that KNOWS its difficulty says so (Kideo Land's rows do); the
        # occurrence guess below is only for rows that do not.
        if entry.get("difficulty"):
            difficulty = entry["difficulty"]
        elif count < len(difficulty_labels):
            difficulty = difficulty_labels[count]
        else:
            difficulty = f"Attempt {count + 1}"

        activity_occurrences[activity] = count + 1

        # Build activity label with lesson number or ID
        if lesson_num is not None:
            activity_label = f"{activity}[{difficulty}][Lesson {lesson_num}]"
        elif lesson_id is not None:
            activity_label = f"{activity}[{difficulty}][ID: {lesson_id}]"
        else:
            activity_label = f"{activity}[{difficulty}]"

        # Write activity entry
        f.write(f"Platform: {platform}\n")
        f.write(f"Activity: {activity_label}\n")
        f.write(f"Status  : {entry['status']}\n")
        f.write(f"Duration: {entry['duration']}\n")
        if entry['error']:
            f.write(f"Error   :\n{entry['error']}\n")
        if entry.get('note'):
            f.write(f"Note    :\n{entry['note']}\n")
        f.write("-" * 40 + "\n")
