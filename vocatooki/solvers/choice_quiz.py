"""The four "pick the right button" quizzes, driven by the game's state.

WORDS_MATCHING_QUIZ, UNSCRAMBLE_QUIZ, SENTENCE_COMPLETION_QUIZ and
SENTENCE_TRANSLATION_QUIZ are the same game with a different question: a quiz
component on the Canvas holds ``answerIndex``, every option is a ``Button`` whose
``ChoiceClick.index`` says which choice it is, and the counter moves once the
answer animates. Until 01/12/2026 each solver slept 1.6-3 s before every question
and 1-2 s after every answer (Words Matching: 7 pairs in 1:58). Now:

  * a question is answered once the game shows it (the counter is short), after
    the time a person needs to read it (pace.THINK);
  * after the press the solver waits for the COUNTER to move (the game accepted
    the answer), not a fixed time, with the feedback-watching floor;
  * a press the game did not take (a tile still flying, a tap that missed) is
    simply made again on the next pass - the loop runs on progress, not on a
    fixed count of rounds.
"""

import time

from alttester import By

from vocatooki import pace

ASM = "Assembly-CSharp"
# A press the game has not counted within this long is made again.
ANSWER_TIMEOUT = 5.0
# The next question to replace the answered one on screen. Capped at the
# feedback's length: a question that reads the same after this long IS the next
# one (Words Matching asks the same word twice in a row, 01/12/2026 20:21).
QUESTION_TIMEOUT = 5.0
# Without a readable question: how long after the counter moved the next
# question is answerable. The old question's feedback runs ~4 s and the old
# fixed sleeps amounted to 5 s between a press and the next (and never hit the
# stale question), so this keeps that pace where nothing better can be read.
NEXT_FLOOR = 5.0


def progress(altdriver):
    """(done, total) from ProgressText, or (0, 0) if unreadable."""
    try:
        a, b = altdriver.find_object(By.NAME, "ProgressText").get_text().split("/")
        return int(a), int(b)
    except Exception:                                # noqa: BLE001
        return 0, 0


def answer_index(altdriver, component):
    return altdriver.find_object(By.NAME, "Canvas").get_component_property(component, "answerIndex", ASM)


def option_for(altdriver, index):
    """The Button whose ChoiceClick.index is ``index``, or None."""
    for option in altdriver.find_objects(By.NAME, "Button"):
        try:
            if option.get_component_property("ChoiceClick", "index", ASM) == index:
                return option
        except Exception:                            # noqa: BLE001 - a button without a choice
            continue
    return None


QUESTION_PROPS = ("questionWord.Text", "questionWord.word", "question.Text", "question.word",
                  "currentQuestion.word.word", "currentWord.word", "currentWord.Text")


def detect_question_reader(altdriver, component, label):
    """A way to read the question on this quiz, probed ONCE: a property of the
    quiz component (the names the sister quizzes use), else the option labels,
    else None (the solver then holds NEXT_FLOOR after every answer)."""
    try:
        canvas = altdriver.find_object(By.NAME, "Canvas")
    except Exception:                                # noqa: BLE001
        canvas = None
    for prop in QUESTION_PROPS if canvas is not None else ():
        try:
            value = canvas.get_component_property(component, prop, ASM)
        except Exception:                            # noqa: BLE001 - not on this quiz
            continue
        if value:
            print(f"[INFO] {label}: the question is read from {component}.{prop}")
            return lambda d, p=prop: d.find_object(By.NAME, "Canvas").get_component_property(component, p, ASM)
    try:
        if options_signature(altdriver):
            print(f"[INFO] {label}: the question is read from the option labels")
            return options_signature
    except Exception:                                # noqa: BLE001
        pass
    print(f"[INFO] {label}: no readable question; {NEXT_FLOOR:.0f}s after each answer instead")
    return None


def options_signature(altdriver):
    """The option labels as one string: it changes with every question, so it
    stands in for the question on quizzes that expose none (Words Matching,
    Sentence Translation). One listing plus one read per label."""
    labels = altdriver.find_objects(By.PATH, "//Button//Text")
    texts = []
    for label in labels:
        try:
            texts.append((label.get_text() or "").strip())
        except Exception:                            # noqa: BLE001
            texts.append("?")
    return " | ".join(texts) if any(texts) else None


def wait_options_still(altdriver, timeout=4.0, poll=0.3):
    """Wait until the option buttons stop moving: the next question slides in
    after an answer and a tap made during the slide is swallowed (Unscramble,
    01/12/2026 19:14: every first press lost, the 5 s retry took it). Two
    listings in a row at the same positions - one round trip each, positions
    come with the listing."""
    deadline = time.time() + timeout
    last = None
    while time.time() < deadline:
        try:
            now = sorted((round(float(b.x)), round(float(b.y))) for b in altdriver.find_objects(By.NAME, "Button"))
        except Exception:                            # noqa: BLE001
            now = None
        if now and now == last:
            return True
        last = now
        time.sleep(poll)
    return False


def solve(altdriver, component, label, question=None):
    """Answer every question of the quiz on ``component`` (e.g. 'WordsMatchingQuiz').

    ``question`` is an optional reader of the question text, printed for the log.
    Returns (done, total) as the game reports them at the end.
    """
    done, total = progress(altdriver)
    print(f"[INFO] {label}: {done}/{total}")
    attempts = 0
    last_question = None
    moved_at = time.time()
    reader = question if question is not None else detect_question_reader(altdriver, component, label)
    options_rest = True                              # until a quiz shows its buttons never rest

    def signature():
        """What identifies the question on screen: its text, the answer index
        and the option objects - the same word asked twice in a row (Words
        Matching) still differs in the two latter."""
        parts = [str(reader(altdriver)) if reader is not None else ""]
        try:
            parts.append(str(answer_index(altdriver, component)))
        except Exception:                            # noqa: BLE001
            parts.append("?")
        try:
            parts.append(",".join(str(b.id) for b in altdriver.find_objects(By.NAME, "Button")))
        except Exception:                            # noqa: BLE001
            parts.append("?")
        return "|".join(parts)

    while total and done < total and attempts < total * 2 + 4:
        attempts += 1
        # The counter moves the moment an answer is taken, but the OLD question
        # stays up for its feedback (~4 s, measured 01/12/2026 19:13); a press
        # made then lands on the stale question and counts as a mistake. So the
        # NEXT question is waited for: its signature changes, else NEXT_FLOOR
        # passes since the counter moved (the old pace).
        current = pace.wait_for_change(signature, last_question, timeout=QUESTION_TIMEOUT, floor=pace.THINK)
        if current == last_question:
            print(f"[WARN] {label}: the question reads the same after the last answer")
            pace.hold(moved_at, NEXT_FLOOR)          # at least the feedback's length, then
        last_question = current
        print(f"[INFO] {label}: question {done + 1}/{total}: {current.split('|')[0]}")
        if options_rest and not wait_options_still(altdriver):
            options_rest = False                     # a "moving" quiz: its buttons float; don't wait on them
            print(f"[INFO] {label}: the options keep moving; not waiting for them to rest")
        try:
            index = answer_index(altdriver, component)
        except Exception as e:                       # noqa: BLE001 - between questions
            print(f"[WARN] {label}: answer index not readable yet ({e}); waiting")
            time.sleep(pace.THINK)
            done, total = progress(altdriver)
            continue
        option = option_for(altdriver, index)
        if option is None:
            print(f"[WARN] {label}: no button with index {index!r} on screen; waiting")
            time.sleep(pace.THINK)
            done, total = progress(altdriver)
            continue
        option.click()
        moved = pace.wait_until(lambda: progress(altdriver)[0] > done, timeout=ANSWER_TIMEOUT,
                                poll=0.3, floor=pace.AFTER_ANSWER)
        moved_at = time.time()
        if not moved:
            print(f"[WARN] {label}: the counter did not move after the press (still {done}/{total}); "
                  f"pressing again")
        done, total = progress(altdriver)
    print(f"[INFO] {label} activity complete ({done}/{total})")
    return done, total
