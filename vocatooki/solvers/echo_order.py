"""ECHO_ORDER: put the words in the order they were said.

Moved out of Activities/activitiesDemo.py (2026-09-22); every name is still
reachable as activitiesDemo.<name>. Since 01/12/2026 it is solvers.sentence_builder
(state-driven, human floors); see that module.
"""

from vocatooki.solvers import sentence_builder

NAMES = ("ContextEchoOrderQuiz(Clone)", "KL_ContextEchoOrderQuiz(Clone)")


def echo_order(altdriver):
    """Completes the Echo Order quiz by selecting words in the correct order."""
    sentence_builder.solve(altdriver, NAMES, "EchoOrder")
    print("\n[INFO] EchoOrder activity complete")
