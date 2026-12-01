"""SENTENCE_TRANSLATION_QUIZ (spiders): match the sentence to its translation.

Moved out of Activities/activitiesDemo.py (2026-09-22); every name is still
reachable as activitiesDemo.<name>. Since 01/12/2026 it runs on the game's state
through solvers.choice_quiz (no fixed sleeps, human floors).
"""

from vocatooki.solvers import choice_quiz


def spiders(altdriver):
    """Solves the Sentence Translation Quiz by pressing the option the game marks correct."""
    choice_quiz.solve(altdriver, "SentenceTranslationQuiz", "Spiders")
    print("[INFO] Spiders activity complete")
