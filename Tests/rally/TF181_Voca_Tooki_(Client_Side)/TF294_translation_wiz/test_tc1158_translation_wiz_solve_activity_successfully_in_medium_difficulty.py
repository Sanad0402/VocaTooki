"""
TC1158 — Translation Wiz - Solve activity successfully in medium difficulty

Auto-generated from Rally (Method = Automated).

Description:
    Test Type: Functional Priority: Important Severity: Major Username: vt233624 password : 3690 Level: 33 Objective: Verify that the Translation Wiz activity can be completed successfully when played in medium difficulty.

(No test steps recorded in Rally — add them to the case, then re-sync.)

Validation (from Rally):
    Input:    1. Launch the Voca Tooki application 2. Log in with a vt233624 username pass 3690 3. Navigate to level 33 4. Open the Translation Wiz activity 6. Start the activity 7. Complete all translation questions presented 8. Submit answers to finish the activity
    Expected: The Translation Wiz activity completes successfully in medium difficulty. Player receives a score/reward upon completion. No errors or crashes occur during the activity. Progress is saved correctly after completion.
"""

import time
import pytest
from Utilities import utilsdemo

# Rally test case ID (for sync and maintenance)
TC_ID = "TC1158"
# Regenerated from the Rally case on every sync so the level/credentials stay
# current with the description. Hand-editing? Set MANUAL_EDIT = True to lock.
MANUAL_EDIT = False

MAP_LEVEL = 33          # the lesson level to complete, from the Rally description
DIFFICULTY = "medium"  # as the case names it
USERNAME = "vt233624"
PASSWORD = "3690"
# The account must NOT have completed this level before: a replay never shows
# the reward, so the part after the level would be checked against nothing.


def test_tc1158_translation_wiz_solve_activity_successfully_in_medium_difficulty(altdriver):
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
          f"Not covered: {'; '.join(summary['not_covered'])}. Expected: The Translation Wiz activity completes successfully in medium difficulty. Player receives a score/reward upon completion. No errors or crashes occur during the activity. Progress is saved correctly after completion.")
