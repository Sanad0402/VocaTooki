"""The instructions parrot: its blocker, its bubble, and how to close them.

Moved out of Utilities/utilsdemo.py unchanged (2026-09-22); every name is still
reachable as utilsdemo.<name>.
"""

import contextlib
import logging
import threading
import time
from alttester import By

from vocatooki import ui_actions


# ---- the parrot's OWN presses must never wake the parrot guard -----------------
# A press here is a real screen tap, and every screen tap goes through the guard
# (parrot_guard wraps driver.tap). Called from outside the guard -- e.g. by
# clear_activity_intro -- the guard then ran its own check BEFORE the tap landed,
# saw the parrot still talking and pressed HelpButton itself; the original tap
# then landed on a QUIET parrot and started the talk again. Live 2026-11-22:
# MEMMORY_CARDS and MISSING_BUBBLE looped stop/restart for the whole 20s.
_own = threading.local()


def own_press_active():
    """True while this module is pressing a parrot control (the guard stands aside)."""
    return getattr(_own, "depth", 0) > 0


@contextlib.contextmanager
def _own_press():
    _own.depth = getattr(_own, "depth", 0) + 1
    try:
        yield
    finally:
        _own.depth -= 1


def _press_parrot(obj):
    with _own_press():
        return ui_actions._press(obj)


def _tap_empty_parrot(altdriver):
    with _own_press():
        return ui_actions.tap_empty_area(altdriver)


# The text node inside the parrot's bubble. The parrot SPEAKS its instructions
# and the bubble then goes away on its own, so a board is only really free once
# there are no instruction words left on it.
PARROT_TEXT_NODE = "Text - RTLTMP"


def parrot_instructions_text(altdriver):
    """The instruction words on screen right now, or '' when there are none.

    Only counts while the bubble is actually SHOWN: the string can linger in a
    hidden (scaled-to-zero) bubble, and words nobody can see are not in the
    solver's way -- treating those as "still talking" would hang every entry.
    """
    if parrot_bubble_shown(altdriver) is not True:
        return ""
    return _bubble_text(altdriver)


def _bubble_text(altdriver):
    """The words in the bubble, read without re-checking whether it is shown."""
    for name in PARROT_BUBBLES:
        bubble = ui_actions.find_any(altdriver, name)
        if bubble is None:
            continue
        try:
            text = (bubble.find_object_from_object(
                By.NAME, PARROT_TEXT_NODE).get_text() or "").strip()
        except Exception:                            # noqa: BLE001
            continue
        if text:
            return text
    return ""


# The parrot's bubble, whichever side it is on. It is HIDDEN BY SCALING TO ZERO,
# not by going inactive: activeInHierarchy, enabled, position and findability are
# identical either way, so localScale is the only honest reading.
PARROT_BUBBLES = ("left_bubble", "right_bubble")


def parrot_bubble_shown(altdriver):
    """True/False when the bubble can be read, None when it cannot be.

    Measured live (PuzzleScene, 2026-09-01): shown = localScale 5.0 on every
    axis, hidden = 0.0. None means no bubble object was readable at all, which
    is a different thing from "hidden" and is why the caller keeps its old
    behaviour in that case rather than assuming a clean screen.
    """
    readable = False
    for name in PARROT_BUBBLES:
        obj = ui_actions.find_any(altdriver, name)
        if obj is None:
            continue
        try:
            scale = obj.get_component_property(
                "UnityEngine.Transform", "localScale", "UnityEngine.CoreModule")
        except Exception:                            # noqa: BLE001
            continue
        readable = True
        if any(abs(float(scale.get(axis) or 0.0)) > 0.01 for axis in ("x", "y", "z")):
            return True
    return False if readable else None


# How long the parrot's bubble may stay up AFTER IT HAS FINISHED SPEAKING
# before the icon is pressed to close it. Below this the bubble is the intro
# doing its job (it types its words out and goes), and pressing the icon only
# toggles it against the sequence. Past it the bubble is an idle hint that will
# not leave by itself.
BUBBLE_PATIENCE = 8.0


# The parrot TYPES its words out: while the text keeps changing between two
# reads it is still speaking, and nothing it says then is a state to act on.
# Once the words have stayed the same this long, it has finished.
TEXT_SETTLE = 1.5


# How long to let the screen settle before reading the parrot: right after a
# press, and right after arriving. A bubble read while it is still scaling in
# or typing gives a half-state -- the "additional clicks" of 2026-10-06 came
# from reading three times a second and acting on what was there mid-change.
READ_SETTLE = 0.8


# ---- the game's own answer: SceneHints.IsExplaining() -------------------------
# Read off the game source (voca_tooki_infra/Scripts/Character/SceneHints.cs)
# and verified live 2026-11-22. Every screen with a parrot carries a SceneHints;
# HelpButton calls its ShowCharacterAndRepeat(isClick), which
#   * while IsExplaining() is True  -> HideCharacterAndStop(): the talk, its
#     audio and its bubble all stop at once (measured: gone in 0.43s, and the
#     game unfrozen -- Time.timeScale is 0 for as long as the parrot talks);
#   * while it is False             -> STARTS the talk again (the toggle trap).
# So the icon is pressed only while the game itself says the parrot is talking,
# and one press ends it: no waiting for the words to type out.
#
# `BlockScreenWithoutClick` is an Image + GraphicRaycaster with NO click
# handler: a scene's first visit raises it while the board loads, and the game
# lowers it itself when the talk starts (SceneHints.PlayHintIntro). Up = the
# intro is ON ITS WAY; clicking it does nothing.
SCENE_HINTS = "SceneHints"
SCENE_HINTS_COMPONENT = "com.kideo.learn.english.SceneHints"
SCENE_HINTS_ASSEMBLY = "Assembly-CSharp"
# How long a stop press gets to take effect before it counts as not taken.
STOP_VERIFY = 2.0
# The blocker normally goes within a board's load. Only past this is it knocked
# (the pre-2026-11-22 behaviour), in case a build ever wires a click to it.
BLOCKER_PATIENCE = 10.0
# A quiet parrot whose bubble is still shown is mid hide-tween (0.25s in the
# game). Past this the bubble is not the SceneHints talk and the old route runs.
HIDE_GRACE = 2.0


def parrot_explaining(altdriver):
    """True while the parrot is talking, False when it is quiet, None when the
    screen has no readable SceneHints (the caller then uses the old reading).
    Never raises."""
    try:
        holders = altdriver.find_objects(By.COMPONENT, SCENE_HINTS)
    except Exception:                                # noqa: BLE001
        return None
    for obj in holders or ():
        try:
            answer = obj.call_component_method(SCENE_HINTS_COMPONENT, "IsExplaining",
                                               SCENE_HINTS_ASSEMBLY, parameters=[])
        except Exception:                            # noqa: BLE001
            continue
        return answer is True or str(answer).strip().lower() == "true"
    return None


def stop_parrot(altdriver, verify_timeout=STOP_VERIFY):
    """End the parrot's talk with ONE press of its icon. Returns True when the
    game reports it quiet afterwards.

    Presses only while IsExplaining() is True -- the one state in which the
    icon stops the talk instead of starting it -- and re-reads before any
    further press, so it can never toggle the parrot back on.
    """
    if parrot_explaining(altdriver) is not True:
        return False
    icon = ui_actions.find_any(altdriver, "HelpButton")
    if icon is None or not _press_parrot(icon):
        logging.warning("[Parrot] the parrot is talking but its icon 'HelpButton' "
                        "could not be pressed")
        return False
    start = time.time()
    while time.time() - start < verify_timeout:
        if parrot_explaining(altdriver) is False:
            logging.info(f"[Parrot] stopped the parrot's talk with 'HelpButton' "
                         f"({time.time() - start:.1f}s)")
            return True
        time.sleep(0.15)
    logging.warning(f"[Parrot] pressed 'HelpButton' but the parrot was still talking "
                    f"after {verify_timeout:.0f}s")
    return False


def _observe_scene_hints(altdriver, st, explaining):
    """observe() on a screen whose SceneHints can be read. True while the parrot
    is in the way (talking, about to talk, or still hiding its bubble)."""
    now = time.time()
    if explaining:
        stop_parrot(altdriver)
        st.update(blocker_since=None, hiding_since=None)
        return True
    if ui_actions.find_any(altdriver, SCREEN_BLOCKER) is not None:
        st["blocker_since"] = st.get("blocker_since") or now
        if now - st["blocker_since"] >= BLOCKER_PATIENCE:
            dismiss_screen_blocker(altdriver, tries=1, settle=0.3)
            st["blocker_since"] = now
        return True                                  # the intro is on its way
    st["blocker_since"] = None
    if parrot_bubble_shown(altdriver) is True:
        st["hiding_since"] = st.get("hiding_since") or now
        if now - st["hiding_since"] < HIDE_GRACE:
            return True                              # the bubble is tweening away
        st["hiding_since"] = None
        dismiss_help_popup(altdriver, allow_tap=True)
        return True
    st["hiding_since"] = None
    return False


def parrot_state(altdriver):
    """One read of the parrot: {'blocker': bool, 'shown': True/False/None, 'text': str}."""
    shown = parrot_bubble_shown(altdriver)
    return {"blocker": ui_actions.find_any(altdriver, SCREEN_BLOCKER) is not None,
            "shown": shown,
            "text": _bubble_text(altdriver) if shown is True else ""}


def observe(altdriver, st, blocker_tries=1, blocker_settle=0.3):
    """One pass of watching the parrot. Returns True while it is still up.

    ``st`` is the caller's dict, kept between passes:
      bubble_since  when the bubble was first seen up (None while down)
      text          the words last read, text_since when they last CHANGED
      said          the last words logged, so a typing bubble is logged once

    What one pass does, in order:
      1. the blocker is clicked away at once -- it blocks until it is -- and the
         screen is then given READ_SETTLE before the bubble is read;
      2. a bubble whose words are still changing is the parrot SPEAKING: it is
         left alone, and its patience clock does not run;
      3. a bubble whose words have stayed the same for TEXT_SETTLE has finished;
         it normally hides itself, and only when it has outstayed
         BUBBLE_PATIENCE (counted from when it finished, or from when it
         appeared if it has no words) is the icon pressed.

    All of that is the FALLBACK. A screen whose SceneHints can be read is
    answered by the game itself (_observe_scene_hints): a talking parrot is
    stopped at once with one icon press, a raised blocker is waited out.
    """
    explaining = parrot_explaining(altdriver)
    if explaining is not None:
        return _observe_scene_hints(altdriver, st, explaining)
    now = time.time()
    busy = bool(dismiss_screen_blocker(altdriver, tries=blocker_tries, settle=blocker_settle))
    if busy:
        time.sleep(READ_SETTLE)                      # let the bubble settle before reading it
        now = time.time()

    state = parrot_state(altdriver)
    if state["shown"] is not True:
        st["bubble_since"] = None
        st["text"], st["text_since"], st["said"] = "", None, ""
        return busy

    busy = True
    st["bubble_since"] = st.get("bubble_since") or now
    text = state["text"]
    if text != st.get("text", ""):
        st["text"], st["text_since"] = text, now        # still typing
        if text and not st.get("said"):
            logging.info(f"[Activity] the parrot is speaking: {text[:60]!r} -- letting it finish")
            st["said"] = text
        return busy
    if text and now - (st.get("text_since") or now) < TEXT_SETTLE:
        return busy                                  # words just stopped changing
    if text and st.get("said") != text + "\n":
        logging.info(f"[Activity] the parrot has finished ({len(text)} chars) -- "
                     f"waiting for its bubble to go")
        st["said"] = text + "\n"

    spoken_since = (st.get("text_since") or st["bubble_since"]) if text else st["bubble_since"]
    if now - spoken_since >= BUBBLE_PATIENCE:
        # The parrot ICON first ('HelpButton', the parrot's face in the corner);
        # an empty point is tapped only if the icon is missing or did not close
        # it (user, 2026-09-22).
        dismiss_help_popup(altdriver, allow_tap=True)
        time.sleep(READ_SETTLE)
        st["bubble_since"] = None
        st["text"], st["text_since"], st["said"] = "", None, ""
    return busy


def wait_for_instructions(altdriver, timeout=30.0, quiet=2.0, poll=0.5):
    """Let the parrot FINISH its instructions: wait until the bubble has been
    down for ``quiet`` seconds. Never presses anything. Returns True when the
    bubble was seen down, False on timeout or when no bubble can be read.

    For the screens where cutting the parrot off is what breaks the flow — the
    vending machine, where a user listens and then presses (user, 2026-10-06).
    The guard must be paused around the wait, or it closes the bubble itself.
    """
    end = time.time() + timeout
    quiet_since = None
    while time.time() < end:
        shown = parrot_bubble_shown(altdriver)
        if shown is False:
            quiet_since = quiet_since or time.time()
            if time.time() - quiet_since >= quiet:
                return True
        else:
            quiet_since = None
        time.sleep(poll)
    logging.info(f"[Help] the instruction bubble was still up after {timeout:.0f}s — going on")
    return False


def dismiss_help_popup(altdriver, settle=0.4, verify_timeout=3.0, allow_tap=True):
    """Close the parrot's instruction bubble. Returns True when it acted.

    ``allow_tap=False`` never falls back to tapping an empty point — the
    automatic parrot guard uses it, because it runs on every screen and must
    only ever press the parrot's own control.

    Closed with 'HelpButton', the instructions icon -- the control the app gives
    for this bubble. It TOGGLES: pressing it blind on a screen where
    the bubble is already down OPENS one over the controls (measured live on
    PuzzleScene, a blind press took localScale from 0.0 to 5.0). So the bubble
    is read first, and the icon is only ever pressed when it is really up.

    Every exam page opens with a bubble ("All you have to do is drag the ...")
    that TYPES ITSELF OUT, so waiting for it to finish costs seconds on every
    page -- the solver can start the moment it is gone.

    Where the game can say whether the parrot is talking (SceneHints), that
    answer decides: talking -> one stopping press; quiet with no bubble ->
    nothing to do (a press would START the talk).
    """
    explaining = parrot_explaining(altdriver)
    if explaining is True:
        return stop_parrot(altdriver)
    shown = parrot_bubble_shown(altdriver)
    if explaining is False and shown is not True:
        return False
    if shown is False:
        logging.debug("[Help] no instruction bubble on screen — nothing to "
                      "dismiss (pressing 'HelpButton' here would OPEN one)")
        return False

    def gone():
        deadline = time.time() + verify_timeout
        while time.time() < deadline:
            if parrot_bubble_shown(altdriver) is False:
                return True
            time.sleep(0.3)
        return False

    # 'HelpButton' is the control the app gives for this bubble and is what
    # closes it (user, 2026-09-01). It TOGGLES, which is why it is only reached
    # here, where the bubble is known to be up. Tapping elsewhere is kept only
    # as a fallback: a full board has no empty point to tap, measured live on
    # BEE_CAREFUL ("found no empty point to tap").
    # The parrot ICON first; an empty point only as the fallback (user,
    # 2026-09-22) — when there is no icon, or pressing it left the bubble up.
    pressed = False
    obj = ui_actions.find_any(altdriver, "HelpButton")
    if obj is not None and _press_parrot(obj):
        pressed = True
        if gone():
            logging.info("[Help] closed the instruction bubble via 'HelpButton'")
            return True
        logging.info("[Help] pressed 'HelpButton'"
                     + ("" if shown is None else " but the bubble is still up"))

    # Never tap blind after a press whose effect could not be read: HelpButton
    # toggles, so an unreadable bubble may already be closed.
    if allow_tap and (not pressed or shown is True) \
            and parrot_bubble_shown(altdriver) is not False \
            and _tap_empty_parrot(altdriver) and gone():
        logging.info("[Help] dismissed the instruction bubble by tapping an empty "
                     "point" + (" (the icon did not close it)" if pressed
                                else " (no 'HelpButton' on this screen)"))
        return True
    if pressed:
        time.sleep(settle)
    return pressed


# The full-screen catcher that comes up with the INSTRUCTIONS PARROT when an
# activity opens. Its name says what it does: it blocks the screen until it is
# clicked. (The user named this object, 2026-08-17.)
SCREEN_BLOCKER = "BlockScreenWithoutClick"


def dismiss_screen_blocker(altdriver, tries=3, settle=1.0):
    """Click the instructions parrot away if it is up. Returns bool.

    An activity opens with the parrot reading out its instructions, over a
    full-screen `BlockScreenWithoutClick`. Until that is clicked away every
    press the solver makes lands on the blocker instead of the board, so the
    activity scores nothing and it looks like a solver that cannot play.

    Any click dismisses it, and the blocker is ITSELF a full-screen object — so
    clicking the object does it without tapping a coordinate (see
    [[no-coordinate-based-clicks]]).
    """
    dismissed = False
    for _ in range(tries):
        blocker = ui_actions.find_any(altdriver, SCREEN_BLOCKER)
        if blocker is None:
            break
        if not _press_parrot(blocker):
            break
        dismissed = True
        logging.info(f"[Activity] clicked '{SCREEN_BLOCKER}' away (the parrot's bubble)")
        time.sleep(settle)
    return dismissed


def dismiss_replay_popup(altdriver):
    """Close the 'last attempt' notice that blocks a replayed activity.

    Re-entering an already-completed activity shows a popup ("this is your
    last chance to improve your score") over the board; the solver then plays
    against a blocked screen and scores 0. Present = active container found;
    close via its Yes / X button. Inactive popups are invisible to find_object,
    so this is a no-op on a fresh activity.
    """
    for container in ("PlaceHolder", "LastAttempetPopUp"):
        try:
            altdriver.find_object(By.NAME, container)
        except Exception:
            continue
        for btn in ("Yes", "X", "x", "CloseButton", "close", "Close"):
            try:
                altdriver.find_object(By.NAME, btn).click()
                time.sleep(1)
                logging.info(f"[Activity] dismissed replay popup ({container} -> '{btn}')")
                return True
            except Exception:
                continue
        logging.warning(f"[Activity] replay popup '{container}' found but no button worked")
    return False
