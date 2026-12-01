"""TRANSLATION_WIZ: build the translated sentence from word tiles.

Moved out of Activities/activitiesDemo.py (2026-09-22); every name is still
reachable as activitiesDemo.<name>. Since 01/12/2026 it is solvers.sentence_builder
(state-driven, human floors); the one-second hold before Check is kept there -
the game marks a right answer wrong when Check lands while the last tile flies.
"""

from vocatooki.solvers import sentence_builder

NAMES = ("ContextTranslationWizQuiz(Clone)", "KL_ContextTranslationWizQuiz(Clone)")


def translation_wiz(altdriver):
    """Completes the Translation Wiz quiz by selecting words in correct translated order."""
    sentence_builder.solve(altdriver, NAMES, "TranslationWiz")
    print("[INFO] TranslationWiz activity complete")
