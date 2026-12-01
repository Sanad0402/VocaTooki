"""WORDS_MATCHING_QUIZ (moving): match each word to its meaning.

Moved out of Activities/activitiesDemo.py (2026-09-22); every name is still
reachable as activitiesDemo.<name>. Since 01/12/2026 it runs on the game's state
through solvers.choice_quiz (no fixed sleeps, human floors).
"""

from vocatooki.solvers import choice_quiz


def moving(altdriver):
    """Solves the Words Matching Quiz by pressing the option the game marks correct."""
    choice_quiz.solve(altdriver, "WordsMatchingQuiz", "Moving")
    print("[INFO] Moving activity complete")
