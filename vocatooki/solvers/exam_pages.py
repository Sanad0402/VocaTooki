"""Exam page solvers - one per exam page type; exam_solver picks which to run.

Moved out of Activities/activitiesDemo.py unchanged (2026-09-22); every name is
still reachable as activitiesDemo.<name>.
"""

import alttester
import time
import unicodedata

from alttester import By
from vocatooki import ui_actions


def _read_matchables(objects, component=None, lift=0):
    """``[(text, object, position)]`` for one side of a matching exam.

    ``component`` reads the word off a component property; without it the
    printed label is used. ``lift`` raises the target point, which is how these
    exams have always aimed at a shape's drop area.
    """
    out = []
    for obj in objects or []:
        try:
            text = (obj.get_component_property(component, 'word', 'Assembly-CSharp')
                    if component else obj.get_text())
            x, y = obj.get_screen_position()
            out.append(((text or "").strip(), obj, (x, y - lift)))
        except Exception:                            # noqa: BLE001 - skip unreadable
            continue
    return out


# The match pages' sizes (the drop lift above a shape, the "it landed"
# tolerance, "a tile is on its slot") were measured on a 720px-tall window
# and scale with the live one.
MATCH_REF_HEIGHT = 720


def solve_match_exam(altdriver, read_board, label, attempts=3, match=None,
                     tolerance=(60, 80), duration=2.3):
    """Drag each word onto the shape that wants it, and PROVE each one landed.

    Shared by every match-and-swipe exam page. ``read_board()`` returns
    ``(words, shapes)`` READ FRESH FROM THE APP each time — a screen position
    captured before a swipe describes where the word WAS, so a second pass that
    reuses it would drag from empty space.

    Why the verification matters: the app refuses to advance or submit a page
    that is not fully answered. A solver that swipes once and prints "completed"
    therefore does not fail — it strands the whole exam later, on a page nobody
    can leave. One unplaced word ("black", seen live) is enough.

    Returns the list of words it could not place (empty means all placed).
    """
    same = match or (lambda w, s: (w or "").strip().lower() == (s or "").strip().lower())
    tol_x, tol_y = (ui_actions.scaled(altdriver, v, MATCH_REF_HEIGHT) for v in tolerance)

    def placed(word_pos, shape_pos):
        return (abs(word_pos[0] - shape_pos[0]) < tol_x
                and abs(word_pos[1] - shape_pos[1]) < tol_y)

    def outstanding(words, shapes):
        """Words that are not sitting on the shape that wants them."""
        left, used = [], set()
        for text, obj, pos in words:
            index = next((i for i, (s_text, _o, _p) in enumerate(shapes)
                          if i not in used and same(text, s_text)), None)
            if index is None:
                continue                             # no shape wants this word
            used.add(index)
            if not placed(pos, shapes[index][2]):
                left.append((text, obj, pos, shapes[index][2]))
        return left

    left = []
    for attempt in range(1, max(1, attempts) + 1):
        words, shapes = read_board()
        if not words:
            raise Exception(f"Not a {label} exam")
        pending = outstanding(words, shapes)
        if not pending:
            break
        for text, obj, word_pos, target in pending:
            altdriver.swipe(word_pos, target, duration)
            time.sleep(0.4)
            try:
                obj.click()
            except Exception:                        # noqa: BLE001
                pass
        time.sleep(0.8)
        words, shapes = read_board()                 # which of them actually landed?
        left = [t for t, _o, _p, _g in outstanding(words, shapes)]
        if not left:
            break
        print(f"[WARN] {label}: {left} not placed (attempt {attempt})")

    if left:
        print(f"[WARN] {label} finished with {left} unplaced")
    else:
        print(f"[INFO] {label} completed")
    return left


def exams_word_to_meaning(altdriver, attempts=3):
    """Match words to their meaning shapes by swiping, verifying each one."""
    time.sleep(1)

    def read_board():
        words = (altdriver.find_objects(By.NAME, 'WordMeaningObject(Clone)')
                 or altdriver.find_objects(By.NAME, 'KL_WordMeaningObject(Clone)'))
        shapes = altdriver.find_objects(By.NAME, 'WordMeaningShape(Clone)')
        return (_read_matchables(words),
                _read_matchables(shapes, 'com.kideo.learn.english.WordMeaningShape', lift=ui_actions.scaled(altdriver, 100, MATCH_REF_HEIGHT)))

    solve_match_exam(altdriver, read_board, "exams_word_to_meaning", attempts=attempts)


def exams_word_to_image(altdriver, attempts=3):
    """Match words to images by swiping, verifying each one."""
    time.sleep(1)

    def read_board():
        words = altdriver.find_objects(By.NAME, 'MatchWordText(Clone)')
        shapes = altdriver.find_objects(By.NAME, 'MatchShapeImage(Clone)')
        return (_read_matchables(words),
                _read_matchables(shapes, 'com.kideo.learn.english.MatchTestShape', lift=ui_actions.scaled(altdriver, 100, MATCH_REF_HEIGHT)))

    solve_match_exam(altdriver, read_board, "exams_word_to_image", attempts=attempts)


def exams_3rd_letter_to_word_image_match(altdriver, attempts=3):
    """Match a letter shape to a word that contains it ('G' -> 'giraffe')."""
    time.sleep(1)

    def read_board():
        words = altdriver.find_objects(By.NAME, 'LetterWordText Variant(Clone)')
        shapes = altdriver.find_objects(By.NAME, 'LetterShapeImage Variant(Clone)')
        if not words or not shapes:
            raise Exception("Missing words or shapes for letter-to-word matching")
        return (_read_matchables(words, 'com.kideo.learn.english.MatchTestWord'),
                _read_matchables(shapes, 'com.kideo.learn.english.MatchTestShape', lift=ui_actions.scaled(altdriver, 100, MATCH_REF_HEIGHT)))

    # The pairing rule is CONTAINMENT here, not equality: the shape carries a
    # letter and the word is the one spelled with it.
    solve_match_exam(altdriver, read_board, "letter-to-word image matching",
                     attempts=attempts,
                     match=lambda w, s: bool(s) and (s or "").strip().lower()
                     in (w or "").strip().lower())


def exams_3rd_audio_to_letter_matrix(altdriver):
    "Generically matches words to images based on shared letters (e.g. 'G' -> 'giraffe')."

    time.sleep(1)
    audio_obj = altdriver.find_object(By.NAME, 'LetterTestPanel(Clone)')
    audio_text = audio_obj.get_component_property(
        'com.kideo.learn.english.LetterTest', 'alphabet.letter', 'Assembly-CSharp'
    ).lower()

    letters_objs = altdriver.find_objects(By.NAME, 'WordPanel')

    for letter in letters_objs[1:10]:  # start from index 1
        letter_text = letter.get_component_property(
            'WordPanel', 'textControl.text', 'Assembly-CSharp'
        ).lower()

        if letter_text == audio_text:
            letter.click()
              # optional: stop after first match

    print("[INFO] Letter-to-word image matching completed.")


def exams_audio_to_meaning(altdriver, attempts=3):
    """Match audio meanings to word labels by swiping, verifying each one."""
    time.sleep(1)

    def audio_shapes():
        return (altdriver.find_objects(By.NAME, 'WordAudioShape(Clone)')
                or altdriver.find_objects(By.NAME, 'KL_WordAudioShape(Clone)')
                or altdriver.find_objects(By.NAME, 'WordAudioShape_RTL(Clone)'))

    shapes = audio_shapes()
    if not shapes:
        raise Exception("[ERROR] No audio shapes found. Not an audio-to-meaning exam.")
    # Each shape has to be played once before it can be matched.
    for shape in shapes:
        try:
            shape.click()
            time.sleep(0.8)
        except Exception as e:
            print(f"[WARN] Failed to click shape: {e}")

    def read_board():
        words = (altdriver.find_objects(By.NAME, 'WordAudioObject(Clone)')
                 or altdriver.find_objects(By.NAME, 'KL_WordAudioObject(Clone)')
                 or altdriver.find_objects(By.NAME, 'WordAudioObject_RTL(Clone)'))
        if not words:
            raise Exception("[ERROR] No word objects found.")
        return (_read_matchables(words, 'com.kideo.learn.english.WordAudioObject'),
                _read_matchables(audio_shapes(),
                                 'com.kideo.learn.english.WordAudioShape', lift=ui_actions.scaled(altdriver, 100, MATCH_REF_HEIGHT)))

    solve_match_exam(altdriver, read_board, "exams_audio_to_meaning", attempts=attempts)


def _spelling_bare_letter(text):
    """The base letter, with any combining marks removed.

    `missingLetters` carries the word's diacritics (Hebrew 'mem + hiriq' is two
    code points), but the on-screen keyboard offers only bare letters, so looking
    a pointed letter up straight misses every time. Worse than missing: the game
    fills the first empty slot whatever key is pressed, so the few letters that DO
    match land in the leading slots and the word reads back reversed.

    Pressing the bare letter is what the game expects -- IsWordCompleted() accepts
    a slot matching either wordLetters[i] or RemoveDiacritics(word)[i]. Used only
    as a FALLBACK after an exact match fails, so a keyboard that really does offer
    accented tiles keeps working, and English (no combining marks) is untouched.
    """
    return "".join(
        c for c in unicodedata.normalize("NFD", text) if not unicodedata.combining(c)
    )


def exam_spelling(altdriver):
    """Completes the spelling activity by clicking missing letters."""
    # ✅ Corrected missing_words fallback logic
    missing_words = altdriver.find_objects(By.NAME, "FillWord(Clone)")
    if not missing_words:
        missing_words = altdriver.find_objects(By.NAME, 'KL_FillWord(Clone)')
    if not missing_words:  # second fallback
        missing_words = altdriver.find_objects(By.NAME, "VTFillWord_RTL(Clone)")

    missing_letters_list = []

    for obj in missing_words:
        raw_letters = obj.get_component_property(
            "com.kideo.learn.english.FillMissingWord",
            "missingLetters",
            "Assembly-CSharp"
        )
        try:
            # ✅ Safer parsing (no risky eval)
            if isinstance(raw_letters, str):
                import ast
                letters = ast.literal_eval(raw_letters)
            elif isinstance(raw_letters, list):
                letters = raw_letters
            else:
                raise ValueError()
            missing_letters_list.append([l.lower() for l in letters])
        except Exception:
            raise ValueError(f"Invalid format: {raw_letters}")

    toggles = altdriver.find_objects(By.NAME, "FillWordToggle")
    letters_map = {
        letter.get_component_property("TMPro.TextMeshProUGUI", "m_text", "Unity.TextMeshPro").lower(): letter
        for letter in altdriver.find_objects(By.NAME, 'FillLetter')
    }

    for i, letters in enumerate(missing_letters_list):
        if i < len(toggles):
            toggles[i].click()
            time.sleep(0.4)  # ✅ small delay for UI update
            for letter in letters:
                tile = letters_map.get(letter)
                if tile is None:
                    bare = _spelling_bare_letter(letter).lower()
                    tile = letters_map.get(bare)
                if tile is not None:
                    tile.click()
                    time.sleep(0.2)
                else:
                    print(f"[WARN] Letter '{letter}' not found in map.")

    print("[INFO] exam_spelling completed")


_MC_TEMPLATES = ("QuestionTemplate(Clone)", "QuestionTemplate_RTL(Clone)", "KL_QuestionTemplate(Clone)")
_TOGGLE = "UnityEngine.UI.Toggle"


def _toggle_on(toggle):
    """The Toggle's isOn, re-read from the app; None when unreadable."""
    try:
        return bool(toggle.get_component_property(_TOGGLE, "isOn", "UnityEngine.UI"))
    except Exception:                                # noqa: BLE001
        return None


def _mc_scroll(altdriver, delta):
    """Nudge the exam list by ``delta`` (normalized; + = up). False when it cannot."""
    try:
        view = altdriver.find_object(By.NAME, "Scroll View")
        pos = float(view.get_component_property("UnityEngine.UI.ScrollRect",
                                                "verticalNormalizedPosition", "UnityEngine.UI"))
        new = max(0.0, min(1.0, pos + delta))
        if abs(new - pos) < 1e-4:
            return False                             # already at that end
        view.set_component_property("UnityEngine.UI.ScrollRect", "verticalNormalizedPosition",
                                    "UnityEngine.UI", new)
        time.sleep(0.35)
        return True
    except Exception:                                # noqa: BLE001 - no scroll view on this page
        return False


def _bring_into_reach(altdriver, toggle, steps=12):
    """Scroll until a finger at the toggle would actually hit it. Returns the
    refreshed toggle and whether it is reachable.

    Before the screen-first presses (2026-10-06) the toggle was clicked as an
    OBJECT, wherever it was. A tap needs it on screen and on top: below the
    fold it is off screen (y < 0), and at the bottom edge the exam's
    'Notebook' frame covers it -- the tap went to the frame and the answer was
    silently not given (user: "sometimes the click on the multiple choice exam
    missed")."""
    try:
        height = float(altdriver.get_application_screensize()[1])
    except Exception:                                # noqa: BLE001
        height = 0.0
    for _ in range(steps):
        point = ui_actions._live_position(toggle)
        if point is None:
            return toggle, False
        hit = ui_actions.what_is_at(altdriver, point)
        if hit is not None and ui_actions._reaches(hit, toggle):
            return toggle, True
        # Below the middle of the screen -> the content must move up, i.e.
        # the list scrolls DOWN (verticalNormalizedPosition decreases).
        delta = -0.12 if (height and point[1] < height / 2) else 0.12
        if not _mc_scroll(altdriver, delta):
            break
        try:
            toggle = toggle.update_object()
        except Exception:                            # noqa: BLE001
            pass
    return toggle, False


def _question_toggle(question, index, fallback):
    """This question's own Toggle<index>; the global list position only as a fallback."""
    try:
        return question.find_object_from_object(By.NAME, f"Toggle{index}")
    except Exception:                                # noqa: BLE001
        return fallback


def exam_multiple_choice(altdriver, attempts=3):
    """Choose the right answer of every question -- verified, one by one.

    For each question: its answer index (ContextWithMissingWordQuestion.
    answerIndex), ITS OWN Toggle<index>, scrolled into reach, tapped, and then
    read back: the Toggle must be ON. A tap that did not take is retried; a
    question that never takes is reported, not passed over."""
    questions = []
    for name in _MC_TEMPLATES:
        questions = altdriver.find_objects(By.NAME, name)
        if questions:
            break
    if not questions:
        raise Exception("[ERROR] No question templates found in the scene.")

    globals_by_index = [altdriver.find_objects(By.NAME, f"Toggle{k}") for k in range(4)]
    missed = []
    for i, q in enumerate(questions):
        try:
            index = int(q.get_component_property("ContextWithMissingWordQuestion",
                                                 "answerIndex", "Assembly-CSharp"))
        except Exception as e:                       # noqa: BLE001
            print(f"[ERROR] Question {i+1}: no answer index - {e}")
            missed.append(i + 1)
            continue
        fallback = globals_by_index[index][i] if i < len(globals_by_index[index]) else None
        toggle = _question_toggle(q, index, fallback)
        if toggle is None:
            print(f"[ERROR] Question {i+1}: no Toggle{index}")
            missed.append(i + 1)
            continue

        chosen = False
        for attempt in range(1, attempts + 1):
            toggle, reachable = _bring_into_reach(altdriver, toggle)
            if not reachable:
                print(f"[WARN] Question {i+1}: Toggle{index} could not be scrolled into reach "
                      f"(attempt {attempt}) -- tapping where it is")
            ui_actions._press(toggle, altdriver)
            time.sleep(0.3)
            if _toggle_on(toggle) is not False:      # ON, or unreadable: nothing more to prove
                chosen = True
                break
            print(f"[WARN] Question {i+1}: Toggle{index} is still OFF after tap {attempt}")
        if chosen:
            print(f"[INFO] Question {i+1}: chose Toggle{index}")
        else:
            missed.append(i + 1)

    if missed:
        raise AssertionError(f"multiple choice: the answer did not register for question(s) "
                             f"{missed}")


# Example of how to run the script:
# from altdriver import AltDriver
# alt_driver = AltDriver()
# solve_puzzles(alt_driver)
def exams_image_to_audio(altdriver, attempts=3):
    """Match audio shapes to their word labels by swiping, verifying each one."""
    time.sleep(1)

    def audio_shapes():
        return (altdriver.find_objects(By.NAME, 'ImageAudioShape(Clone)')
                or altdriver.find_objects(By.NAME, 'KL_WordAudioShape(Clone)'))

    shapes = audio_shapes()
    if not shapes:
        raise Exception("[ERROR] No audio shapes found. Not an audio-to-meaning exam.")
    # Each shape has to be played once before it can be matched.
    for shape in shapes:
        try:
            shape.click()
            time.sleep(0.8)
        except Exception as e:
            print(f"[WARN] Failed to click shape: {e}")

    def read_board():
        words = (altdriver.find_objects(By.NAME, 'WordAudioObject(Clone)')
                 or altdriver.find_objects(By.NAME, 'KL_WordAudioObject(Clone)'))
        if not words:
            raise Exception("[ERROR] No word objects found.")
        return (_read_matchables(words, 'com.kideo.learn.english.WordAudioObject'),
                _read_matchables(audio_shapes(),
                                 'com.kideo.learn.english.WordAudioShape', lift=ui_actions.scaled(altdriver, 100, MATCH_REF_HEIGHT)))

    solve_match_exam(altdriver, read_board, "exams_image_to_audio", attempts=attempts)


def exams_image_for_voices(altdriver, attempts=3):
    """Image-for-voices exam page: pick the right image toggle in EVERY question,
    and prove each one through the game before the page is left. Raises when a
    question is still unanswered or wrong -- Next refuses the page then.

    Rebuilt 2026-11-22 on the game's rule (ImageWithAudioChoicesQuestion.cs): a
    question is answered when ``touched`` is True, and right when
    ``choosenAnswerIndex == answerIndex`` (the toggle that is ON). The old solver
    took the i-th ``Toggle<n>`` of the WHOLE page and clicked it blind; when the
    page then did not advance, the re-run clicked again and could switch a right
    answer OFF -- the page sat on 1/3 for good. Now each question's own toggles
    are used, a toggle is pressed only while its question is not yet right, and
    the game's state is read back after every press.
    """
    QP = "//QuestionTemplate(Clone)"
    C, ASM = "ImageWithAudioChoicesQuestion", "Assembly-CSharp"
    time.sleep(1)

    def prop(obj, name, default=None):
        try:
            value = obj.get_component_property(C, name, ASM)
        except Exception:                        # noqa: BLE001
            return default
        return default if value is None else value

    def question(i):
        qs = altdriver.find_objects(By.NAME, "QuestionTemplate(Clone)")
        return qs[i] if i < len(qs) else None

    def state(i):
        """(answerIndex, choosenAnswerIndex, touched) as the game holds them."""
        q = question(i)
        if q is None:
            return None, None, False
        try:
            answer = int(prop(q, "answerIndex", -1))
            chosen = int(prop(q, "choosenAnswerIndex", -1))
        except (TypeError, ValueError):
            return None, None, False
        return answer, chosen, prop(q, "touched", False) in (True, "true", "True")

    def right(i):
        answer, chosen, touched = state(i)
        return answer is not None and answer >= 0 and touched and chosen == answer

    try:
        screen_w, screen_h = (float(v) for v in altdriver.get_application_screensize())
    except Exception:                            # noqa: BLE001
        screen_w = screen_h = 0.0

    def visible(obj, margin=0.05):
        if not screen_h:
            return True
        return (screen_w * margin <= obj.x <= screen_w * (1 - margin)
                and screen_h * margin <= obj.y <= screen_h * (1 - margin))

    def nudge(obj):
        """Scroll the page list one step toward ``obj``. False when it cannot."""
        try:
            view = altdriver.find_object(By.NAME, "Scroll View")
            pos = float(view.get_component_property(
                "UnityEngine.UI.ScrollRect", "verticalNormalizedPosition", "UnityEngine.UI"))
            step = -0.15 if obj.y < screen_h / 2 else 0.15     # y=0 is the BOTTOM
            view.set_component_property("UnityEngine.UI.ScrollRect", "verticalNormalizedPosition",
                                        "UnityEngine.UI", max(0.0, min(1.0, pos + step)))
            time.sleep(0.35)
            return True
        except Exception:                        # noqa: BLE001
            return False

    def toggles_of(i, answer):
        """This question's toggle for ``answer``: by name first, then by position."""
        try:
            named = altdriver.find_objects(By.PATH, f"{QP}[{i}]//Toggle{answer}")
        except Exception:                        # noqa: BLE001
            named = []
        if named:
            return named
        try:
            every = [o for o in altdriver.find_objects(By.PATH, f"{QP}[{i}]//*")
                     if o.name.startswith("Toggle")]
        except Exception:                        # noqa: BLE001
            every = []
        every.sort(key=lambda o: o.name)
        return [every[answer]] if 0 <= answer < len(every) else []

    total = len(altdriver.find_objects(By.NAME, "QuestionTemplate(Clone)"))
    if not total:
        raise RuntimeError("image-for-voices: no questions found on the page")

    for i in range(total):
        for attempt in range(1, attempts + 1):
            if right(i):
                break
            answer, chosen, _touched = state(i)
            if answer is None or answer < 0:
                print(f"[WARN] question {i + 1}: the game holds no answer index")
                break
            found = toggles_of(i, answer)
            if not found:
                print(f"[WARN] question {i + 1}: no Toggle{answer} inside it")
                break
            toggle = found[0]
            for _ in range(6):                   # bring it on screen before pressing
                if visible(toggle) or not nudge(toggle):
                    break
                found = toggles_of(i, answer)
                toggle = found[0] if found else toggle
            toggle.click()
            time.sleep(0.6)
            if right(i):
                print(f"[INFO] question {i + 1}: picked image {answer}")
                break
            print(f"[WARN] question {i + 1}: Toggle{answer} pressed but the game holds "
                  f"{state(i)[1]} (attempt {attempt}/{attempts})")

    wrong = [i + 1 for i in range(total) if not right(i)]
    if wrong:
        raise RuntimeError(f"image-for-voices: question(s) {wrong} of {total} are not answered "
                           f"right — Next refuses the page until every one is")
    print(f"[INFO] image-for-voices: all {total} question(s) answered (checked with the game)")


def _exam_prefab_name(altdriver, *candidates):
    """The name a shared exam prefab actually has in the game that is running.

    Voca Tooki and Kideo Land ship the SAME exam pages -- same scripts, same
    fields, same `com.kideo.learn.english.*` components -- but Kideo Land
    prefixes the prefab names: `SwapWord(Clone)` there is `KL_SwapWord(Clone)`.
    A solver that hardcodes one name finds nothing in the other game, and
    "found nothing" quietly reads as "nothing left to do".

    Returns the first candidate that is on screen, or None.
    """
    for name in candidates:
        try:
            if altdriver.find_objects(By.NAME, name):
                return name
        except Exception:
            continue
    return None


def exam_swap_letters(altdriver, max_swaps_per_word=40, row_attempts=3):
    """Solve the "swap letters" exam page.

    Each row shows one word scrambled; dragging letter A onto letter B swaps
    them (verified live — a non-adjacent drag swaps, it does not insert). The
    answer for every row is on the row itself, so nothing is guessed:

        SwapWord(Clone)       -> com.kideo.learn.english.SwapTestWord.word
        SwapLetterText(Clone) -> com.kideo.learn.english.SwapTestLetter (draggable)

    Three things this has to get right, each learned the hard way on the app:

    * **Rows are addressed by INDEXED PATH**, never by matching letters to a row
      by y. The list scrolls, and a y-match across two queries silently pairs one
      row's letters with another row's word (dictionary once "solved" as repeat).
    * **The list is scrolled with the ScrollRect**, not the mouse wheel, so the
      row being worked on is really in view — a drag at off-screen coordinates
      does nothing.
    * **The gesture is a MOUSE press-move-release.** On WindowsEditor the
      EventSystem is mouse-driven and simulated touch is ignored.

    Each row is verified against the game and retried before moving to the next,
    so a drag that does not register is caught immediately rather than leaving
    the page unsolvable (the page refuses to advance while any row is wrong).
    """
    row_name = _exam_prefab_name(altdriver, "SwapWord(Clone)", "KL_SwapWord(Clone)")
    if row_name is None:
        raise AssertionError(
            "swap-letters exam: no word rows on the page — looked for "
            "SwapWord(Clone) and KL_SwapWord(Clone). Nothing was solved.")

    def rows_count():
        return len(altdriver.find_objects(By.NAME, row_name))

    def row_word(i):
        try:
            row = altdriver.find_object(By.PATH, f"//{row_name}[{i}]")
            return row.get_component_property(
                "com.kideo.learn.english.SwapTestWord", "word", "Assembly-CSharp")
        except Exception:
            return None

    def row_letters(i):
        """The letter objects of row i only — by hierarchy, so never mismatched."""
        try:
            return altdriver.find_objects(By.PATH, f"//{row_name}[{i}]/LettersContainer/*")
        except Exception:
            return []

    def texts(objs):
        out = []
        for o in objs:
            try:
                # a blank slot is the space in a phrase ("find out")
                out.append(((o.get_text() or " ").strip() or " ").lower())
            except Exception:
                out.append(" ")
        return out

    def scroll_to_row(i, total):
        """Put row i in view. 1.0 is the top of the list, 0.0 the bottom."""
        if total < 2:
            return
        try:
            view = altdriver.find_object(By.NAME, "Scroll View")
            value = max(0.0, min(1.0, 1.0 - (i / float(total - 1))))
            view.set_component_property("UnityEngine.UI.ScrollRect",
                                        "verticalNormalizedPosition",
                                        "UnityEngine.UI", value)
            time.sleep(0.45)
        except Exception as e:
            print(f"[WARN] could not scroll to row {i}: {e}")

    def swap(a, b):
        altdriver.move_mouse([a.x, a.y], duration=0.1, wait=True)
        altdriver.key_down(alttester.AltKeyCode.Mouse0)
        time.sleep(0.15)
        altdriver.move_mouse([b.x, b.y], duration=0.25, wait=True)
        time.sleep(0.15)
        altdriver.key_up(alttester.AltKeyCode.Mouse0)
        time.sleep(0.4)

    total = rows_count()
    words = [row_word(i) for i in range(total)]
    print(f"[INFO] swap-letters exam: {total} word(s) -> {words}")

    unsolved = []
    for i, word in enumerate(words):
        if not word:
            continue
        want = list(word.lower())
        solved = False

        for attempt in range(1, row_attempts + 1):
            scroll_to_row(i, total)
            have = texts(row_letters(i))
            if have == want:
                solved = True
                break
            if len(have) != len(want):
                print(f"[WARN] '{word}': {len(have)} letters on screen, expected {len(want)}")
                break

            swaps = 0
            for k in range(len(want)):
                if have[k] == want[k]:
                    continue
                j = next((m for m in range(k + 1, len(have)) if have[m] == want[k]), None)
                if j is None:
                    break
                objs = row_letters(i)              # fresh coordinates for this drag
                if len(objs) != len(have):
                    break
                swap(objs[k], objs[j])
                have[k], have[j] = have[j], have[k]
                swaps += 1
                if swaps >= max_swaps_per_word:
                    break

            # verify against the GAME before moving on, not against my own model
            actual = texts(row_letters(i))
            if actual == want:
                print(f"[INFO] '{word}' solved ({swaps} swap(s), attempt {attempt})")
                solved = True
                break
            print(f"[WARN] '{word}' is '{''.join(actual)}' after attempt {attempt} — retrying")

        if not solved:
            unsolved.append(word)

    if unsolved:
        raise AssertionError(
            f"swap-letters exam: {len(unsolved)} of {total} row(s) still wrong: {unsolved}")
    print(f"EXAM_SWAP_LETTERS RESULT: {total} word(s) put in order — {words}. "
          f"Each row was read back from the game after its swaps; the page's own "
          f"score screen is not asserted.")


def exam_shuffled_context(altdriver, question_attempts=3, page_timeout=180.0):
    """Solve the shuffled-context (sentence building) exam page. Raises when a
    blank is still empty or wrong at the end -- the game refuses the submit then.

    Rebuilt 2026-11-22 on the game's own rules (voca_tooki_infra/Scripts/Tests/
    ShuffledContextTest/*.cs), after a live run spent 4m44s on this page, three
    refused submits, and ended on the MAP:

    * The truth is the GAME's, not the screen's. A blank is filled when its
      ``SpaceToFillWithWord.occupiedByObj`` is set -- only a release with the
      tile overlapping the blank does that -- and a question is complete only
      when EVERY blank has one (ShuffledContextQuestion.CheckIfSentenceCompleted).
      A tile merely near a blank is not in it, and the submit says "unanswered".
      Blanks the game pre-fills (``constantWord``) already carry their word.
    * A dragged tile does NOT sit under the pointer: in the editor it follows
      the mouse at (-1, +1) world units (no offset on WebGL). So the drag is
      CLOSED-LOOP: hold the tile, see where it really is, correct the pointer
      until the tile is over the blank, then release.
    * A press only starts where the game reports no control (Back/Prev/Next/
      Submit), so a stale position can never leave the exam -- the way it was
      left before. If the exam closes anyway, stop at once.
    """
    Q = "//QuestionInShuffledContextTest(Clone)"
    SP, WD, ASM = "SpaceToFillWithWord", "WordInShuffledContext", "Assembly-CSharp"
    CONTROLS = {"BackButton", "Prev_Test", "Next_Test", "SubmitButton", "Submit", "HelpButton"}
    deadline = time.time() + page_timeout

    def prop(obj, comp, name, default=None):
        try:
            value = obj.get_component_property(comp, name, ASM)
        except Exception:                        # noqa: BLE001 - null / missing
            return default
        return default if value is None else value

    def text(value):
        return str(value).strip() if value not in (None, "") else ""

    def questions():
        return len(altdriver.find_objects(By.NAME, "QuestionInShuffledContextTest(Clone)"))

    def slots(i):
        try:
            return altdriver.find_objects(By.PATH, f"{Q}[{i}]/SpacesPanel/*")
        except Exception:                        # noqa: BLE001
            return []

    def tiles(i):
        try:
            return altdriver.find_objects(By.PATH, f"{Q}[{i}]/WordsPanel/*")
        except Exception:                        # noqa: BLE001
            return []

    def still_in_exam():
        if not altdriver.find_objects(By.NAME, "TestNumText"):
            raise RuntimeError("shuffled-context: the exam closed while the page was being "
                               "solved (no page counter on screen)")

    def blanks(i):
        """[{idx, wanted, have}] -- what each blank wants and what the GAME holds in it."""
        return [{"idx": idx, "wanted": text(prop(s, SP, "word")),
                 "have": text(prop(s, SP, "occupiedByObj.word"))}
                for idx, s in enumerate(slots(i))]

    try:
        screen_w, screen_h = (float(v) for v in altdriver.get_application_screensize())
    except Exception:                            # noqa: BLE001
        screen_w = screen_h = 0.0

    def visible(obj, margin=0.05):
        if not screen_h:
            return True
        mx, my = screen_w * margin, screen_h * margin
        return (mx <= obj.x <= screen_w - mx) and (my <= obj.y <= screen_h - my)

    def clamp(x, y, margin=0.03):
        if not screen_h:
            return x, y
        return (min(max(x, screen_w * margin), screen_w * (1 - margin)),
                min(max(y, screen_h * margin), screen_h * (1 - margin)))

    def scroll_position(delta=None, absolute=None):
        try:
            view = altdriver.find_object(By.NAME, "Scroll View")
            pos = float(view.get_component_property(
                "UnityEngine.UI.ScrollRect", "verticalNormalizedPosition", "UnityEngine.UI"))
            if delta is None and absolute is None:
                return pos
            pos = absolute if absolute is not None else pos + delta
            pos = max(0.0, min(1.0, pos))
            view.set_component_property("UnityEngine.UI.ScrollRect", "verticalNormalizedPosition",
                                        "UnityEngine.UI", pos)
            time.sleep(0.35)
            return pos
        except Exception:                        # noqa: BLE001
            return None

    def scroll_to(i, total):
        if total > 1:
            scroll_position(absolute=1.0 - (i / float(total - 1)))

    def in_view(i, slot_idx, tile_idx, steps=10):
        """(slot, tile) re-found once BOTH are on screen (positions are snapshots)."""
        for _ in range(steps):
            sl, tl = slots(i), tiles(i)
            if slot_idx >= len(sl) or tile_idx >= len(tl):
                return None, None
            slot, tile = sl[slot_idx], tl[tile_idx]
            if visible(slot) and visible(tile):
                return slot, tile
            off = tile if not visible(tile) else slot
            # y=0 is the BOTTOM: a low object needs the list scrolled down.
            if scroll_position(-0.08 if off.y < screen_h / 2 else 0.08) is None:
                break
        return None, None

    def settled(i, slot_idx, tile_idx, tries=6, pause=0.25):
        """(slot, tile) once the bank has stopped reflowing under them."""
        previous = None
        for _ in range(tries):
            sl, tl = slots(i), tiles(i)
            if slot_idx >= len(sl) or tile_idx >= len(tl):
                return None, None
            slot, tile = sl[slot_idx], tl[tile_idx]
            here = (round(tile.x), round(tile.y), round(slot.x), round(slot.y))
            if previous == here:
                return slot, tile
            previous = here
            time.sleep(pause)
        return slot, tile

    def press_is_safe(tile):
        """A press at the tile's position must not start on a control."""
        try:
            hit = altdriver.find_object_at_coordinates([tile.x, tile.y])
        except Exception:                        # noqa: BLE001
            hit = None
        return hit is None or hit.name not in CONTROLS

    def tile_now(i, tile_idx):
        tl = tiles(i)
        return tl[tile_idx] if tile_idx < len(tl) else None

    def drag_onto(i, tile_idx, slot, tile):
        """Closed-loop drag: hold, move, correct until the TILE is over the blank, release."""
        tol = ui_actions.scaled(altdriver, 12, MATCH_REF_HEIGHT)
        altdriver.move_mouse([tile.x, tile.y], duration=0.1, wait=True)
        altdriver.key_down(alttester.AltKeyCode.Mouse0)
        try:
            time.sleep(0.15)
            tx, ty = clamp(slot.x, slot.y)
            altdriver.move_mouse([tx, ty], duration=0.3, wait=True)
            time.sleep(0.2)
            for _ in range(3):
                held = tile_now(i, tile_idx)
                if held is None:
                    break
                dx, dy = slot.x - held.x, slot.y - held.y
                if abs(dx) <= tol and abs(dy) <= tol:
                    break
                tx, ty = clamp(tx + dx, ty + dy)
                altdriver.move_mouse([tx, ty], duration=0.15, wait=True)
                time.sleep(0.2)
        finally:
            altdriver.key_up(alttester.AltKeyCode.Mouse0)
        time.sleep(0.5)                          # the game tweens the tile onto the blank (0.2s)

    def pick_tile(i, wanted, taken):
        """Index of a free, draggable tile carrying ``wanted``, or None."""
        best = None
        for k, t in enumerate(tiles(i)):
            if k in taken or text(prop(t, WD, "word")) != wanted:
                continue
            if prop(t, WD, "draggable", True) in (False, "false", "False"):
                continue                         # a pre-filled word, locked by the game
            home = text(prop(t, WD, "occupiedShape.word"))
            rank = 0 if not home else (1 if home != wanted else 2)   # free tiles first
            if best is None or rank < best[0]:
                best = (rank, k)
        return None if best is None or best[0] == 2 else best[1]

    def place(i, blank, taken):
        """Put the right word into one blank and PROVE the game took it. Bool."""
        wanted, idx = blank["wanted"], blank["idx"]
        for attempt in range(1, 4):
            still_in_exam()
            ti = pick_tile(i, wanted, taken)
            if ti is None:
                print(f"[WARN] q{i + 1}: no free tile carries '{wanted}'")
                return False
            slot, tile = settled(i, idx, ti)
            if slot is None or not (visible(slot) and visible(tile)):
                slot, tile = in_view(i, idx, ti)
            if slot is None:
                print(f"[WARN] q{i + 1}: could not bring '{wanted}' and its blank into view")
                return False
            if not press_is_safe(tile):
                print(f"[WARN] q{i + 1}: a press on '{wanted}' would hit a control - scrolling")
                scroll_position(0.08)
                continue
            drag_onto(i, ti, slot, tile)
            have = text(prop(slots(i)[idx], SP, "occupiedByObj.word"))
            if have == wanted:
                taken.add(ti)
                return True
            print(f"[WARN] q{i + 1}: '{wanted}' not taken by its blank (it holds "
                  f"{have or 'nothing'}, attempt {attempt}/3)")
        return False

    still_in_exam()
    total = questions()
    if not total:
        raise RuntimeError("shuffled-context: no questions found on the page")
    print(f"[INFO] shuffled-context exam: {total} question(s)")

    unsolved = []
    for i in range(total):
        sentence = ""
        for _attempt in range(question_attempts):
            if time.time() > deadline:
                break
            scroll_to(i, total)
            state = blanks(i)
            sentence = " ".join(b["wanted"] for b in state)
            todo = [b for b in state if b["have"] != b["wanted"]]
            if not todo:
                break
            taken = set()
            for b in todo:
                if time.time() > deadline:
                    break
                place(i, b, taken)
        wrong = [(b["wanted"], b["have"] or "EMPTY") for b in blanks(i) if b["have"] != b["wanted"]]
        if wrong:
            unsolved.append(f"q{i + 1} '{sentence}': {wrong}")
        else:
            print(f"[INFO] q{i + 1} solved: {sentence}")

    if unsolved:
        raise RuntimeError("shuffled-context: blanks still empty or wrong (the game refuses "
                           "the submit with any empty blank) - " + " | ".join(unsolved))
    print(f"[INFO] all {total} shuffled-context question(s) solved")
