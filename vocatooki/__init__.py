"""VocaTooki test framework — one module per domain (see Utilities/utilsdemo.py for the map).

Import the module you need, e.g. ``from vocatooki import map_navigation``.
"""

import sys


def _safe_console():
    """A print must never fail a run.

    Solvers print progress marks like '✓' and '✗'. Where stdout is not UTF-8 --
    the panel writes to panel.log (cp1252 on Windows), a script redirected to a
    file -- printing one raised UnicodeEncodeError INSIDE the solver: on
    2026-11-22 CROSSWORD swiped 'correct' fine, the '✓ Swiped' print raised, the
    except branch's '✗' print raised again, and the activity failed 3/3. So the
    console streams become UTF-8, with anything still unprintable replaced.
    """
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:                            # noqa: BLE001 - not a TextIOWrapper
            pass


_safe_console()
