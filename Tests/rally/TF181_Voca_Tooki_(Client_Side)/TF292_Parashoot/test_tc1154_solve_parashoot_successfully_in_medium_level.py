"""
TC1154 — Solve Parashoot Successfully in Medium Level

Auto-generated from Rally (Method = Automated).

Description:
    Feature: Parashoot Test Type: Functional Priority: Medium Severity: Medium Description: Verify that a user can successfully solve/complete level 33 in Parashoot. Preconditions: - Username: vt233624 - Password: 3690 - User must be logged in and have access to Parashoot - User must have reached level 33

(No test steps recorded in Rally — add them to the case, then re-sync.)

Validation (from Rally):
    Input:    1. Log in with username: vt233624 and password: 3690 2. Navigate to the Parashoot game 3. Open/select level 33 (Medium level) 4. Play through the level 5. Complete the level successfully
    Expected: User successfully completes level 33 in Parashoot. Level is marked as solved/completed. Score and progress are saved correctly.
"""

import time
import pytest
from Utilities import utilsdemo

# Rally test case ID (for sync and maintenance)
TC_ID = "TC1154"
# Regenerated from the Rally case on every sync so the level/credentials stay
# current with the description. Hand-editing? Set MANUAL_EDIT = True to lock.
MANUAL_EDIT = False

MAP_LEVEL = 33          # the lesson level to complete, from the Rally description
DIFFICULTY = "medium"  # as the case names it
USERNAME = "vt233624"
PASSWORD = "3690"
# The account must NOT have completed this level before: a replay never shows
# the reward, so the part after the level would be checked against nothing.


def test_tc1154_solve_parashoot_successfully_in_medium_level(altdriver):
    driver, _platform = altdriver

    # 1. Login (skipped when the previous case left this user signed in).
    utilsdemo.ensure_logged_in(driver, USERNAME, PASSWORD)
    time.sleep(2)

    # 2. Open the level from the map with a real tap on its icon. "Entered"
    #    means the map scene is gone, not that a click was sent.
    assert utilsdemo.enter_level_number(driver, MAP_LEVEL,
                                        username=USERNAME, password=PASSWORD), \
        f"{TC_ID}: could not open level {MAP_LEVEL} on the map"
    assert utilsdemo.open_level_to_activities(driver), \
        f"{TC_ID}: activity selection screen was not reached"

    # 3. Play EVERY activity of the level to the end. Each one is PASSED only
    #    when the game shows it finished (counter N/N or the result screen).
    before = len(utilsdemo.activity_report)
    utilsdemo.handle_level_flow(driver)
    rows = utilsdemo.activity_report[before:]
    not_passed = [(r["activity"], r["status"], (r.get("error") or "")[:80])
                  for r in rows if r["status"] != "PASSED"]
    assert rows and not not_passed, \
        f"{TC_ID}: the level's activities did not all finish: {not_passed or 'none played'}"

    # 4. What the user sees NEXT (the level-completion contract): Back like a
    #    user, the reward popup read and dismissed, the map back, a touch
    #    reaching its icons, and a level still opening by touch. Fails with
    #    "post-reward lock" when the map stops taking touches.
    summary = utilsdemo.finish_level(driver, DIFFICULTY, other_levels=())
    print(f"{TC_ID} RESULT: level {MAP_LEVEL} ({DIFFICULTY}) completed, "
          f"{len(rows)} activities finished; popups after it: "
          f"{summary['popups'] or 'none'}; probe: {summary['probe']}. "
          f"Not covered: {'; '.join(summary['not_covered'])}. Expected: User successfully completes level 33 in Parashoot. Level is marked as solved/completed. Score and progress are saved correctly.")
