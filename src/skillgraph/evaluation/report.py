"""Summarises the results of one split as a Markdown report."""

import statistics
from collections import Counter
from collections.abc import Callable, Sequence
from typing import Any

from pydantic import BaseModel, ConfigDict

from skillgraph.evaluation.labels import Split


class QuestionResult(BaseModel):
    """What the system did with one labelled question, and what it cost."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str
    split: Split
    category: str
    question: str
    expected: dict[str, Any]
    actual: dict[str, Any]
    is_correct: bool
    seconds_to_outcome: float
    cost: float
    answer: str | None = None
    is_fallback: bool | None = None
    names_outside_facts: list[str] = []
    judge_cost: float = 0.0


def build_report(results: Sequence[QuestionResult]) -> str:
    """Returns the accuracy, the answer checks, the time and the cost of the results."""
    correct_count = sum(result.is_correct for result in results)
    correct_percent = 100 * correct_count / len(results)
    answers = [result for result in results if result.answer is not None]
    fallback_count = sum(bool(result.is_fallback) for result in answers)
    outside_name_count = sum(bool(result.names_outside_facts) for result in answers)
    median_seconds = statistics.median(result.seconds_to_outcome for result in results)
    mean_cost = statistics.mean(result.cost for result in results)
    judge_cost = sum(result.judge_cost for result in results)

    lines = [
        f"Correct outcomes: {correct_count} of {len(results)} ({correct_percent:.1f}%). "
        f"One question moves this score by {100 / len(results):.1f} points.",
        "",
        *_build_table("Expected kind", results, lambda result: result.expected["kind"]),
        "",
        *_build_table("Category", results, lambda result: result.category),
        "",
        f"Answers: {len(answers)}. Fallbacks to the facts: {fallback_count}. "
        f"Answers with a name that the judge found outside the facts: {outside_name_count}.",
        f"Median time from question to outcome: {median_seconds:.2f} s.",
        f"Mean cost per question: ${mean_cost:.5f} for parsing and phrasing "
        f"(decision model calls not priced). Judge: ${judge_cost:.4f} in all.",
    ]

    wrong_results = [result for result in results if not result.is_correct]
    if wrong_results:
        lines += ["", "Wrong outcomes:"]
        lines += [
            f"- {result.id}: expected {result.expected}, got {result.actual}"
            for result in wrong_results
        ]

    results_with_outside_names = [result for result in answers if result.names_outside_facts]
    if results_with_outside_names:
        lines += ["", "Names outside the facts:"]
        lines += [
            f"- {result.id}: {', '.join(result.names_outside_facts)}"
            for result in results_with_outside_names
        ]

    return "\n".join(lines)


def _build_table(
    heading: str, results: Sequence[QuestionResult], key: Callable[[QuestionResult], str]
) -> list[str]:
    totals = Counter(key(result) for result in results)
    correct_counts = Counter(key(result) for result in results if result.is_correct)

    lines = [f"| {heading} | Correct |", "|---|---|"]
    for value in sorted(totals):
        lines.append(f"| {value} | {correct_counts[value]} of {totals[value]} |")

    return lines
