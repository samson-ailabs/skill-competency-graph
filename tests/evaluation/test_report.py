from typing import Any

from skillgraph.evaluation.report import QuestionResult, build_report


def build_result(question_id: str, *, is_correct: bool, **fields: Any) -> QuestionResult:
    defaults: dict[str, Any] = {
        "id": question_id,
        "split": "dev",
        "category": "paraphrase",
        "question": "any question",
        "expected": {"kind": "role_skills", "role_id": "R1"},
        "actual": {"kind": "role_skills", "role_id": "R1" if is_correct else "R2"},
        "is_correct": is_correct,
        "seconds_to_outcome": 1.0,
        "cost": 0.001,
    }
    return QuestionResult(**(defaults | fields))


RESULTS = [
    build_result("q01", is_correct=True, answer="text", is_fallback=False),
    build_result("q02", is_correct=True, answer="facts", is_fallback=True, category="alias"),
    build_result(
        "q03", is_correct=True, answer="text", is_fallback=False, names_outside_facts=["Excel"]
    ),
    build_result("q04", is_correct=False, seconds_to_outcome=3.0, cost=0.003, judge_cost=0.01),
]


def test_report_gives_the_score_and_the_weight_of_one_question() -> None:
    report = build_report(RESULTS)

    assert (
        "Correct outcomes: 3 of 4 (75.0%). One question moves this score by 25.0 points." in report
    )


def test_report_breaks_the_score_down_by_kind_and_category() -> None:
    report = build_report(RESULTS)

    assert "| role_skills | 3 of 4 |" in report
    assert "| alias | 1 of 1 |" in report
    assert "| paraphrase | 2 of 3 |" in report


def test_report_counts_fallbacks_and_names_outside_the_facts() -> None:
    report = build_report(RESULTS)

    assert "Answers: 3. Fallbacks to the facts: 1." in report
    assert "Answers with a name that the judge found outside the facts: 1." in report
    assert "- q03: Excel" in report


def test_report_gives_the_median_time_and_the_mean_cost() -> None:
    report = build_report(RESULTS)

    assert "Median time from question to outcome: 1.00 s." in report
    assert "Mean cost per question: $0.00150" in report
    assert "Judge: $0.0100 in all." in report


def test_report_lists_the_wrong_outcomes() -> None:
    report = build_report(RESULTS)

    assert "- q04: expected {'kind': 'role_skills', 'role_id': 'R1'}" in report
