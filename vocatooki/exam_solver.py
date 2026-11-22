"""Opening exams, recognising each exam page type, solving and submitting them.

Moved out of Utilities/utilsdemo.py unchanged (2026-09-22); every name is still
reachable as utilsdemo.<name>.
"""

import logging
import time
from alttester import By

from vocatooki import activity_runner, instructions_parrot, map_navigation, ui_actions


# How long to let an exam page finish appearing before reading its type.
EXAM_APPEAR_SETTLE_SECONDS = 3.0


# The results screen that proves a submit was ACCEPTED. Its "Collect" button is
# what the run presses to bank the score, so its presence is the observable
# difference between "submitted" and "the app ignored the submit because
# something was still unanswered".
EXAM_RESULT_MARKERS = ("Collect", "CollectButton", "ResultPanel", "ScorePanel")


def detect_exam_type_settled(altdriver, tries=6, pause=0.5, patience=0.0):
    """The page's type, once the page has STOPPED changing into it.

    A page is built in pieces, and the first widget to exist decides the answer
    — that is how a page was solved with ``exam_swap_letters`` in the very
    second the exam icon was pressed. Two agreeing reads mean the page is
    really that type, not merely part-way to being it.
    """
    # ``patience``: how long to keep looking while the page still reads as
    # "unknown". A page that is still being built has none of its widgets yet,
    # and Kideo Land builds its pages noticeably slower than Voca Tooki -- a
    # word-to-image page read after 3s came back "unknown" and the exam was
    # submitted unanswered. 0 keeps the original behaviour.
    deadline = time.time() + patience
    while True:
        previous = ""
        for _ in range(tries):
            current = detect_exam_type(altdriver)
            if current and current == previous:
                break
            previous = current
            time.sleep(pause)
        else:
            current = previous
        if current != "unknown" or time.time() >= deadline:
            return current
        time.sleep(1.0)


def _exam_page_has(altdriver, name):
    """True when the exam page shows ``name`` -- or its Kideo Land twin.

    Kideo Land ships the SAME exam pages under other prefab names: some are
    prefixed `KL_` (`SwapLetterText(Clone)` is `KL_SwapLetterText(Clone)`),
    and the right-to-left pages carry an `_RTL` suffix -- its audio-to-meaning
    page is `WordAudioShape_RTL(Clone)` (seen live 2026-09-29; the page type
    is dealt at random each time the exam opens). A page is recognised under
    any of them. Voca Tooki shows none of those names, so the extra looks
    change nothing there.
    """
    variants = (name, "KL_" + name)
    if name.endswith("(Clone)"):
        variants += (name[:-len("(Clone)")] + "_RTL(Clone)",)
    return any(altdriver.find_objects(By.NAME, variant) for variant in variants)


def detect_exam_type(altdriver):
    """Detect active exam type based on UI elements.

    Called per PAGE, not per exam: the pages of one exam are usually different
    types, and a given type can appear on any page.
    """
    # Rows of scrambled letters; drag one onto another to swap them.
    if _exam_page_has(altdriver, "SwapLetterText(Clone)"):
        return "swap_letters"
    # Sentences with blanks; drag each word from the bank into its blank.
    if _exam_page_has(altdriver, "WordInShuffledContext(Clone)"):
        return "shuffled_context"
    if _exam_page_has(altdriver, "SpellingInputField"):
        return "spelling"
    if _exam_page_has(altdriver, "LetterTestPanel(Clone)"):
        return "audio_letter"
    if _exam_page_has(altdriver, "LetterWordText Variant(Clone)"):
        return "letter_to_word"
    if _exam_page_has(altdriver, "MatchShapeImage(Clone)"):
        return "word_to_image"
    if _exam_page_has(altdriver, "WordAudioShape(Clone)"):
        return "audio"
    if _exam_page_has(altdriver, "WordMeaningShape(Clone)"):
        return "meaning"
    if _exam_page_has(altdriver, "FillWord(Clone)"):
        return "spelling"
    if _exam_page_has(altdriver, "Context"):
        return "context"
    if _exam_page_has(altdriver, "QuestionTemplate(Clone)"):
        return "image_4_voices"
    if _exam_page_has(altdriver, "ImageAudioShape(Clone)"):
        return "audio_to_image"

    return "unknown"


def open_exam(altdriver, timeout=60):
    """From a just-clicked exam level on the map, wait until the exam is showing.

    Same idea as ``open_level_to_activities`` but for an exam node: press
    through whatever intro the level shows and return once the exam pages are
    up (``TestNumText`` is the "1/3" counter). Never raises.
    """
    deadline = time.time() + timeout
    while time.time() < deadline:
        if ui_actions.find_element(altdriver, "TestNumText") is not None:
            # The counter shows before the page's widgets are built. Solving
            # immediately reads the type off a half-built page and runs the
            # WRONG solver (seen live: 'swap_letters' picked in the same second
            # the exam icon was pressed), so let the page appear properly.
            time.sleep(EXAM_APPEAR_SETTLE_SECONDS)
            return True
        if ui_actions.find_element(altdriver, "nextButton") is not None:
            ui_actions.click_by_name(altdriver, "nextButton")
            time.sleep(3)
            continue
        time.sleep(2)
    try:
        now = altdriver.get_current_scene()
    except Exception:
        now = "unknown"
    logging.error(f"[Exam] exam pages not reached in {timeout}s (scene: {now})")
    return False


def solve_exam_pages(altdriver, label="", dismiss_help=False, page_patience=0.0, shots_key=None):
    """Solve the 3 pages of an exam that is ALREADY open, and submit it.

    Split out of ``solve_exam`` so a test can navigate to the exam its own way
    (e.g. a Rally case that names a map level) and still reuse the proven
    per-page detection and solvers.

    ``dismiss_help`` closes the parrot's instruction bubble once per page. It is
    OFF by default and switched on only by the guest flow: a logged-in user does
    not get that popup, and pressing 'HelpButton' where no bubble is showing
    would OPEN one right over the controls the solver needs.

    Evidence comes from the GRADED exam (user, 2026-11-22: the exam is validated
    from pictures when the run went unwatched, and the pictures must be taken
    AFTER submitting): one frame of the score as it is awarded, then the review
    is walked back to page 1 and every page photographed with the game's marks
    on it. Filed under ``shots_key`` (default: a fresh EXAM play key), which the
    result carries so the report row can link them.

    Returns ``{"parts": int, "problems": [str], "submitted": bool,
    "shots_key": str}`` and never raises: a caller that fails on ``problems``
    leaves the app on the screen that broke, so the failure screenshot shows it.
    """
    from Activities import activitiesDemo as A  # local import breaks circulars

    shots_key = shots_key or activity_runner.play_key("EXAM", level="exam")

    def exam_frame(phase):
        # Engine-side capture (AltTester renders the game camera), so it works
        # with the app window in the background. Never raises.
        activity_runner.activity_frame(altdriver, shots_key, phase)

    def review_counter():
        try:
            cur, tot = (int(p) for p in (ui_actions.get_text_by_name(
                altdriver, "TestNumText") or "").strip().split("/", 1))
            return cur, tot
        except Exception:                            # noqa: BLE001
            return None, None

    def review_walk(total):
        """After submitting: back to page 1, then one frame per graded page.
        Never raises; a review that cannot be paged still gets its one frame."""
        try:
            cur, tot = review_counter()
            if cur is None:
                logging.warning("[Exam] no page counter on the graded exam — one frame of it only")
                exam_frame("review")
                return
            tot = tot or total
            for _ in range(tot + 2):                 # rewind
                if cur is None or cur <= 1:
                    break
                ui_actions.click_by_name(altdriver, "Prev_Test")
                time.sleep(1.5)
                cur, _t = review_counter()
            shot = set()
            for _ in range(tot + 2):                 # walk forward, one frame a page
                cur, _t = review_counter()
                if cur is None or cur in shot:
                    break
                time.sleep(0.8)                      # let the page's marks draw
                exam_frame(f"review-page-{cur}-of-{tot}")
                shot.add(cur)
                if cur >= tot:
                    break
                ui_actions.click_by_name(altdriver, "Next_Test")
                time.sleep(1.5)
            logging.info(f"[Exam] graded review photographed: pages {sorted(shot)} of {tot}")
            if len(shot) < tot:
                logging.warning(f"[Exam] only {len(shot)}/{tot} graded pages could be photographed")
        except Exception as e:                       # noqa: BLE001 - evidence never fails a run
            logging.warning(f"[Exam] graded review walk stopped: {e}")

    def next_test():
        ui_actions.click_by_name(altdriver, "Next_Test")
        time.sleep(1)

    def page_number():
        """The page the exam is showing ('2/3' -> 2), or None."""
        try:
            return int((ui_actions.get_text_by_name(altdriver, "TestNumText") or "").split("/", 1)[0])
        except Exception:
            return None

    def submit_and_confirm(current, solver, attempts=3):
        """Submit the exam, and PROVE it was accepted.

        The app accepts a submit only when every question is answered: press it
        with anything still open and it simply stays on the page — the results
        screen never comes. So a submit with no results screen does NOT mean the
        button was missed, it means something is still unanswered. Solve what is
        left and submit again, rather than clicking Collect at a screen that is
        not there and reporting the exam as submitted.
        """
        for attempt in range(1, attempts + 1):
            ui_actions.click_by_name(altdriver, "SubmitButton")
            ui_actions.click_by_name(altdriver, "YesButton")
            time.sleep(1.5)
            if ui_actions.wait_for_any(altdriver, EXAM_RESULT_MARKERS, timeout=20):
                if attempt > 1:
                    logging.info(f"[Exam] submitted on attempt {attempt}")
                return True
            logging.warning(f"[Exam] the submit was not accepted "
                            f"(attempt {attempt}/{attempts}) — the exam still has "
                            f"unanswered questions; solving them and re-submitting")
            if not solver:
                break
            try:
                solver(altdriver)
            except Exception as e:                   # noqa: BLE001
                logging.error(f"[Exam] re-solve before re-submit failed: {e}")
                break
        return False

    def advance_from(current, solver, attempts=3):
        """Leave page ``current``, making sure it is FULLY answered first.

        The app will not advance a page with anything left unanswered, so a
        page that does not change is not a missed button press — it is a solver
        that thought it was done and was not (one tile left in the bank is
        enough). Running the solver again picks up what it missed; only when
        that stops helping is it a real failure.
        """
        for attempt in range(1, attempts + 1):
            next_test()
            time.sleep(1.5)
            if page_number() != current:
                return True
            logging.warning(f"[Exam] page {current} did not advance "
                            f"(attempt {attempt}/{attempts}) — it is not fully "
                            f"answered; running the solver again")
            if not solver:
                break
            try:
                solver(altdriver)
            except Exception as e:                   # noqa: BLE001
                logging.error(f"[Exam] re-solve of page {current} failed: {e}")
                break
        return page_number() != current

    exam_solvers = {
        "spelling": A.exam_spelling,
        "audio_letter": A.exams_3rd_audio_to_letter_matrix,
        "letter_to_word": A.exams_3rd_letter_to_word_image_match,
        "word_to_image": A.exams_word_to_image,
        "audio": A.exams_audio_to_meaning,
        "meaning":A.exams_word_to_meaning,
        "spelling":A.exam_spelling,
        'context':A.exam_multiple_choice,
        "image_4_voices":A.exams_image_for_voices,
        "audio_to_image":A.exams_image_to_audio,
        "swap_letters": A.exam_swap_letters,
        "shuffled_context": A.exam_shuffled_context,

    }

    problems = []          # parts that failed or couldn't be solved
    parts_seen = 0
    submitted = False

    # Start from the first page. The exam can be entered part-way through (a
    # previous attempt, or a human clicking ahead), and the loop only moves
    # forward — without rewinding, earlier pages would be submitted unanswered.
    for _ in range(6):
        try:
            page = (ui_actions.get_text_by_name(altdriver, "TestNumText") or "").strip()
            index = int(page.split("/", 1)[0])
        except Exception:
            break
        if index <= 1:
            break
        logging.info(f"[Exam] starting on page {page} — going back")
        ui_actions.click_by_name(altdriver, "Prev_Test")
        time.sleep(2)

    # The page count is whatever TestNumText says ("1/2", "1/3", ...) — exams
    # are not always 3 pages, and a page type can appear on any of them, so the
    # loop follows the counter instead of assuming a fixed list of labels.
    total_pages = 0
    seen = set()
    while True:
        try:
            label = (ui_actions.get_text_by_name(altdriver, "TestNumText") or "").strip()
            current, total_pages = (int(p) for p in label.split("/", 1))
        except Exception as e:      # exam not on screen, or an odd counter
            logging.error(f"[Exam] could not read the page counter: {e}")
            break
        if label in seen:           # Next_Test did not advance — don't loop forever
            logging.error(f"[Exam] still on page {label} after Next_Test; stopping")
            problems.append(f"page {label}: did not advance")
            break
        seen.add(label)
        parts_seen += 1

        logging.info(f"[Exam] Solving page {label}")
        # GUEST runs only: a guest's exam page opens behind the parrot's
        # instruction bubble. Close it FIRST — it types itself out, so waiting
        # for it wastes seconds a page, and it sits over the controls the solver
        # is about to use. Exactly ONE press per page: 'HelpButton' toggles the
        # bubble, so a second press would bring it back.
        if dismiss_help:
            instructions_parrot.dismiss_help_popup(altdriver)
        # Read the type only once the page has settled INTO that type.
        exam_type = detect_exam_type_settled(altdriver, patience=page_patience)
        solver = exam_solvers.get(exam_type)

        if solver:
            try:
                solver(altdriver)
                logging.info(f"[Exam] Solved page {label} using {solver.__name__}")
            except Exception as e:
                logging.error(f"[Exam] Failed on page {label} ({exam_type}): {e}")
                problems.append(f"page {label} ({exam_type}): {e}")
        else:
            logging.warning(f"[Exam] Unknown exam type on page {label}, skipping.")
            problems.append(f"page {label}: unknown exam type '{exam_type}'")

        if current < total_pages:
            if not advance_from(current, solver):
                logging.error(f"[Exam] page {label} stayed unanswered; stopping")
                shot = ui_actions.capture_failure_screenshot(altdriver, f"exam_page_{current}")
                problems.append(f"page {label}: could not be completed "
                                f"(the app would not advance past it)"
                                + (f" [screenshot: {shot}]" if shot else ""))
                break
        else:
            if submit_and_confirm(current, solver):
                exam_frame("submitted-score")            # the score stamp: proof it was accepted
                ui_actions.click_by_name(altdriver, "Collect")
                time.sleep(5)
                review_walk(total_pages)
                ui_actions.click_by_name(altdriver, "BackButton")
                time.sleep(2)
                submitted = True
            else:
                shot = ui_actions.capture_failure_screenshot(altdriver, f"exam_submit_{current}")
                logging.error(f"[Exam] the exam would not submit from page {label}")
                problems.append(f"page {label}: the exam would not submit — "
                                f"questions are still unanswered"
                                + (f" [screenshot: {shot}]" if shot else ""))
            break

    # Pages that were never opened are a failure, not a silent pass: entering an
    # exam part-way through (Prev_Test does not go back) would otherwise submit
    # with the earlier pages unanswered and still report no problems.
    if total_pages and parts_seen < total_pages:
        problems.append(f"only {parts_seen}/{total_pages} pages were answered — "
                        f"the exam was entered part-way through")

    logging.info(f"[Exam] Finished {parts_seen}/{total_pages or '?'} page(s)"
                 + (f" for {label}" if label else "")
                 + (f"; problems: {problems}" if problems else ""))
    return {"parts": parts_seen, "total": total_pages,
            "problems": problems, "submitted": submitted, "shots_key": shots_key}


def solve_exam(altdriver, class_id, lesson_num):
    """Navigate to a lesson's exam through the class map and solve it.

    Unchanged behaviour for the runner's lesson flows: raises on failure so the
    run records a FAILED row with the stuck-screen screenshot, and appends a
    PASSED row on success so the exam shows up in the report.
    """
    from datetime import datetime as _dt
    _start = _dt.now()

    if not map_navigation.enter_to_level(altdriver, class_id, lesson_num, type="exam"):
        raise RuntimeError(
            f"Exam lesson {lesson_num}: the exam level did not open — no icon for it, or "
            f"the tap on its icon left the map on screen (see the input findings).")
    time.sleep(4)
    shots_key = activity_runner.play_key("EXAM", level="exam", lesson=lesson_num)
    result = solve_exam_pages(altdriver, label=f"lesson {lesson_num}", shots_key=shots_key)

    dur = f"{int((_dt.now() - _start).total_seconds())}s"
    if result["parts"] == 0:
        raise RuntimeError(
            f"Exam lesson {lesson_num} never opened — no exam parts were found "
            f"(navigation/level issue).")
    if result["problems"]:
        raise RuntimeError(f"Exam lesson {lesson_num} failed: "
                           + " | ".join(result["problems"]))
    activity_runner.activity_report.append({
        "activity": f"Exam · lesson {lesson_num}",
        "status": "PASSED",
        "error": "",
        "duration": dur,
        "platform": getattr(altdriver, "platform", "Unknown"),
        # the page frames (one per solved page + the score), shown with the row
        **activity_runner.play_fields(shots_key, level="exam"),
    })
    # What the user sees NEXT: the map, still taking touches. Its own row;
    # raises LevelCompletionError (already recorded) when it does not.
    from vocatooki import level_completion
    level_completion.finish_exam(altdriver, class_id=class_id, lesson_num=lesson_num)


def run_all_exams(altdriver, class_id):
    """
    Runs solve_exam for all lessons (0–18) in sequence.
    """
    for lesson_number in range(10, 40):  # lessons 0 to 18 inclusive
        try:
            logging.info(f"[Exam Runner] Starting exam for lesson {lesson_number}")
            solve_exam(altdriver, class_id, lesson_number)
            logging.info(f"[Exam Runner] Completed exam for lesson {lesson_number}")
            time.sleep(3)  # short pause between lessons
        except Exception as e:
            logging.error(f"[Exam Runner] Error at lesson {lesson_number}: {e}")
            continue
