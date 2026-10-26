from pathlib import Path
from typing import Any

import pytest

from skillgraph.evaluation.labels import build_label, load_questions, trim_label
from skillgraph.questions.request import (
    Clarification,
    LearningPathRequest,
    Outcome,
    Refusal,
    TransferabilityRequest,
)


@pytest.mark.parametrize(
    ("outcome", "label"),
    [
        (
            LearningPathRequest(skill_ids=("K1", "K2"), role_id="R1"),
            {"kind": "learning_path", "skill_ids": ["K1", "K2"], "role_id": "R1"},
        ),
        (
            LearningPathRequest(skill_ids=(), role_id="R1"),
            {"kind": "learning_path", "role_id": "R1"},
        ),
        (
            TransferabilityRequest(directions=(("Digital", "Green"),)),
            {"kind": "transferability", "directions": [["Digital", "Green"]]},
        ),
        (
            Clarification(reason="unknown_role", mention="Nurse", entity_kind="role"),
            {"kind": "clarification", "reason": "unknown_role"},
        ),
        (Refusal(reason="out_of_scope"), {"kind": "out_of_scope"}),
        (Refusal(reason="not_understood"), {"kind": "not_understood"}),
    ],
)
def test_outcome_gives_its_label(outcome: Outcome, label: dict[str, Any]) -> None:
    assert build_label(outcome) == label


@pytest.mark.parametrize(
    ("label", "trimmed_label"),
    [
        (
            {"kind": "clarification", "reason": "unknown_role", "mention": "a nurse"},
            {"kind": "clarification", "reason": "unknown_role"},
        ),
        (
            {"kind": "gap_analysis", "skill_ids": [], "current_role_id": None, "role_id": "R1"},
            {"kind": "gap_analysis", "role_id": "R1"},
        ),
    ],
)
def test_label_loses_the_parts_that_the_score_ignores(
    label: dict[str, Any], trimmed_label: dict[str, Any]
) -> None:
    assert trim_label(label) == trimmed_label


def test_loads_the_questions_of_a_file(tmp_path: Path) -> None:
    path = tmp_path / "questions.jsonl"
    path.write_text(
        '{"id": "q01", "split": "dev", "category": "sample", "question": "Hi?", '
        '"expected": {"kind": "out_of_scope"}}\n\n'
    )

    [question] = load_questions(path)

    assert question.id == "q01"
    assert question.expected == {"kind": "out_of_scope"}


def test_labelled_question_ids_are_unique() -> None:
    questions = load_questions(Path(__file__).parents[2] / "eval" / "questions.jsonl")

    assert len({question.id for question in questions}) == len(questions)
