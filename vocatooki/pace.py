"""Human pace: how fast a solver may act, and how it waits for the game.

The solvers used to wait with fixed sleeps sized for the slowest case ever seen
(3-10 s before reading a new question, 2-5 s after every answer, 17 s before a
board). Measured 01/12/2026 on the WebGL build: one AltTester round trip is
~80 ms, so those sleeps - not the framework - were most of an activity's time
(Words Matching: 7 pairs, 1:58; a user does it in 20 s).

The replacement is: wait for the GAME'S STATE (the next question is up, the
counter moved, the board is readable) and act, but never faster than a person
could. These floors are the limit a solver may not go under (user, 01/12/2026:
"don't be faster than a real user can be"):
"""

import time

# Looking at a new question / board before the first press.
THINK = 1.0
# Between two presses a person makes in a row (choosing a tile, a card).
TAP_GAP = 0.5
# Between two keys on an on-screen keyboard (a fast typist).
TYPE_GAP = 0.3
# Watching the answer's feedback before moving on.
AFTER_ANSWER = 0.8
# A drag or swipe of a tile across the board.
DRAG_S = 0.6
# Per typed character when a text is entered in one go (set_text): the time a
# person would have spent typing it.
PER_CHAR = 0.15


def wait_until(check, timeout, poll=0.25, floor=0.0):
    """Poll ``check`` until it returns a truthy value or ``timeout`` passes, and
    never return before ``floor`` seconds (the human minimum). Returns the last
    value ``check`` gave (falsy on timeout). ``check`` may raise: that counts as
    "not yet"."""
    start = time.time()
    deadline = start + timeout
    value = None
    while True:
        try:
            value = check()
        except Exception:                            # noqa: BLE001 - "not yet"
            value = None
        if value:
            break
        if time.time() >= deadline:
            break
        time.sleep(poll)
    _hold(start, floor)
    return value


def wait_for_change(read, previous, timeout, poll=0.25, floor=THINK):
    """Wait until ``read()`` returns a non-empty value different from ``previous``
    (the next question, a new sentence); ``floor`` seconds at least, so the
    reading time of a person is spent even when the game is instant. Returns the
    new value, or ``previous`` on timeout."""
    value = wait_until(lambda: (lambda v: v if v and v != previous else None)(read()),
                       timeout, poll=poll, floor=floor)
    return value if value else previous


def hold(start, floor):
    """Sleep whatever is left of ``floor`` seconds since ``start``."""
    left = floor - (time.time() - start)
    if left > 0:
        time.sleep(left)


_hold = hold


def human(seconds):
    """A pause a person would take (a named constant from this module)."""
    if seconds > 0:
        time.sleep(seconds)


def typing_time(text):
    """How long a person needs to type ``text`` (used after a set_text)."""
    return PER_CHAR * len(text or "")
