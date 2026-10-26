"""Reads the labelled questions and writes an outcome in the form of their labels."""

from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

from skillgraph.questions.request import Clarification, Outcome, Refusal

Split = Literal["dev", "test"]


class LabelledQuestion(BaseModel):
    """A question with the outcome that a correct system gives."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str
    split: Split
    category: str
    question: str
    expected: dict[str, Any]


def load_questions(path: Path) -> list[LabelledQuestion]:
    """Returns the labelled questions of a JSON Lines file."""
    lines = path.read_text().splitlines()
    return [LabelledQuestion.model_validate_json(line) for line in lines if line.strip()]


def build_label(outcome: Outcome) -> dict[str, Any]:
    """Returns the outcome in the form of a label, without the parts that the score ignores."""
    match outcome:
        case Clarification():
            label = {"kind": "clarification", "reason": outcome.reason}

        case Refusal():
            label = {"kind": outcome.reason}

        case _:
            label = outcome.model_dump(mode="json")

    return trim_label(label)


def trim_label(label: dict[str, Any]) -> dict[str, Any]:
    """Returns the label without the parts that the score ignores."""
    if label["kind"] == "clarification":
        return {"kind": "clarification", "reason": label["reason"]}

    return _drop_empty(label)


def _drop_empty(label: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in label.items() if value is not None and value != []}
