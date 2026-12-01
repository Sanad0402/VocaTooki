"""UNSCRAMBLE_QUIZ (lexi match): unscramble the letters into the word.

Moved out of Activities/activitiesDemo.py (2026-09-22); every name is still
reachable as activitiesDemo.<name>. Since 01/12/2026 it runs on the game's state
through solvers.choice_quiz (no fixed sleeps, human floors).
"""

from alttester import By

from vocatooki.solvers import choice_quiz


def _question(altdriver):
    return altdriver.find_object(By.NAME, "Canvas").get_component_property(
        "UnscrambleQuiz", "questionWord.Text", choice_quiz.ASM)


def lexi_match(altdriver):
    """Solves the Unscramble Quiz by pressing the option the game marks correct."""
    choice_quiz.solve(altdriver, "UnscrambleQuiz", "LexiMatch", question=_question)
    print("[INFO] LexiMatch activity complete")
