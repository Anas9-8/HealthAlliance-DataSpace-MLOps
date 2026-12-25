"""From a score to a follow-up list that people decide on.

A prediction alone helps nobody. This module answers the practical question on a ward: what
still has to be done before these patients go home, and whom should we call first?

Two things are kept strictly apart:

1. Required steps. They follow from the German framework agreement on discharge management
   (Rahmenvertrag Entlassmanagement nach § 39 Abs. 1a SGB V, 14th amendment) and from facts
   the staff enter. The model has no influence on them.
2. Extra phone calls after discharge. They are an offer, not a duty, and the team can only make
   a few. The model score puts them in order. Nobody loses a required step because of it.

The list is a shortened example. It does not replace the agreement or a hospital's own rules.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class Step:
    """One item on the list, with the paragraph it comes from."""

    id: str
    text: str
    source: str


STEPS = {
    step.id: step
    for step in (
        Step(
            "plan", "Assess the need for care after discharge, write the discharge plan", "§ 3 (2)"
        ),
        Step(
            "letter", "Hand over the discharge letter with a phone number for questions", "§ 3 (7)"
        ),
        Step("medication_plan", "Hand over a medication plan", "§ 7 (3)"),
        Step("appointment", "Arrange an early appointment with a GP or specialist", "§ 8 (4)"),
        Step("care_service", "Tell the care service the date of discharge", "§ 8 (2)"),
    )
}
MEDICATION_PLAN_FROM = 3


def required_steps(discharge_medications: int, complex_need: bool, home_care: bool) -> list[Step]:
    """The required steps for one patient. The model score is deliberately not an input."""
    ids = ["plan", "letter"]
    if discharge_medications >= MEDICATION_PLAN_FROM:
        ids.append("medication_plan")
    if complex_need:
        ids.append("appointment")
    if home_care:
        ids.append("care_service")
    return [STEPS[i] for i in ids]


def order_calls(scores: Mapping[str, float], capacity: int) -> list[tuple[str, bool]]:
    """All patients, highest score first, and whether a call still fits into the capacity."""
    ranked = sorted(scores, key=lambda pid: (-scores[pid], pid))
    return [(pid, position < capacity) for position, pid in enumerate(ranked)]


def found_by_calls(y_true: Sequence[int], scores: Sequence[float], share: float) -> float:
    """Share of all real readmissions among the called patients, if `share` of them get a call.

    Calling at random finds the same share as it calls, so 0.20 is the value to beat at 20 %.
    """
    truth = np.asarray(y_true)
    called = np.argsort(-np.asarray(scores), kind="stable")[: round(len(truth) * share)]
    return float(truth[called].sum() / truth.sum())
