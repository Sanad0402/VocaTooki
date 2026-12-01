"""SENTENCE_COMPLETION_QUIZ (fill in): pick the word that completes the sentence.

Moved out of Activities/activitiesDemo.py (2026-09-22); every name is still
reachable as activitiesDemo.<name>. Since 01/12/2026 it runs on the game's state
through solvers.choice_quiz (no fixed sleeps, human floors).
"""

from alttester import By

from vocatooki.solvers import choice_quiz


def _context(altdriver):
    return altdriver.find_object(By.NAME, "RTLTMPWordPanel").get_component_property(
        "TMProWordPanel", "Text", choice_quiz.ASM)


def fill_in(altdriver):
    """Solves the Sentence Completion Quiz by pressing the option the game marks correct."""
    print("[INFO] Starting FillIn activity...")
    choice_quiz.solve(altdriver, "SentenceCompletionQuiz", "FillIn", question=_context)
    print("[INFO] FillIn activity complete")
