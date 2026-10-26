"""Runs the labelled questions of one split through the system and records each result."""

import argparse
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, get_args
from uuid import uuid4

from langchain_core.callbacks import get_usage_metadata_callback
from langchain_core.language_models import BaseChatModel
from langgraph.graph.state import CompiledStateGraph
from neo4j import Driver

from skillgraph.config import Settings
from skillgraph.database.connection import connect
from skillgraph.database.fetch import fetch_catalogue_names, fetch_entity_names
from skillgraph.evaluation.cost import price_usage
from skillgraph.evaluation.judge import find_names_outside_facts
from skillgraph.evaluation.labels import (
    LabelledQuestion,
    Split,
    build_label,
    load_questions,
    trim_label,
)
from skillgraph.evaluation.report import QuestionResult, build_report
from skillgraph.llm import build_chat_model
from skillgraph.questions.answer import Answer, phrase_answer
from skillgraph.questions.flow import ask_question, build_flow
from skillgraph.questions.request import Clarification, Refusal, run_request
from skillgraph.questions.resolve import build_decision_client
from skillgraph.tuning import CHAT_MODEL, JUDGE_MODEL

_QUESTIONS_PATH = Path("eval/questions.jsonl")
_RESULTS_DIR = Path("eval/results")


@dataclass(frozen=True)
class _Services:
    flow: CompiledStateGraph[Any, Any, Any, Any]
    chat_model: BaseChatModel
    judge_model: BaseChatModel
    driver: Driver
    catalogue_names: frozenset[str]


def main() -> None:
    """Runs the split named on the command line, writes its results and prints the report."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("split", choices=get_args(Split))
    split = parser.parse_args().split

    questions = [
        question for question in load_questions(_QUESTIONS_PATH) if question.split == split
    ]

    settings = Settings()
    with connect(settings) as driver:
        services = _build_services(settings, driver)
        results = [_evaluate(question, services) for question in questions]

    _RESULTS_DIR.mkdir(exist_ok=True)
    lines = [result.model_dump_json() for result in results]
    (_RESULTS_DIR / f"{split}.jsonl").write_text("\n".join(lines) + "\n")
    print(build_report(results))  # noqa: T201 -- the report is the command's output


def _build_services(settings: Settings, driver: Driver) -> _Services:
    chat_model = build_chat_model(settings, CHAT_MODEL)
    judge_model = build_chat_model(settings, JUDGE_MODEL)
    flow = build_flow(chat_model, build_decision_client(settings), fetch_entity_names(driver))

    return _Services(flow, chat_model, judge_model, driver, fetch_catalogue_names(driver))


def _evaluate(labelled_question: LabelledQuestion, services: _Services) -> QuestionResult:
    question = labelled_question.question
    with get_usage_metadata_callback() as usage:
        start = time.perf_counter()
        outcome = ask_question(services.flow, str(uuid4()), question)
        seconds_to_outcome = time.perf_counter() - start

        answer = None
        if not isinstance(outcome, Clarification | Refusal):
            reports = run_request(services.driver, outcome)
            answer = phrase_answer(services.chat_model, question, reports, services.catalogue_names)

    names_outside_facts, judge_cost = _judge(answer, services.judge_model)
    expected_label = trim_label(labelled_question.expected)
    actual_label = build_label(outcome)

    return QuestionResult(
        id=labelled_question.id,
        split=labelled_question.split,
        category=labelled_question.category,
        question=question,
        expected=expected_label,
        actual=actual_label,
        is_correct=actual_label == expected_label,
        seconds_to_outcome=seconds_to_outcome,
        answer=None if answer is None else answer.text,
        is_fallback=None if answer is None else answer.is_fallback,
        names_outside_facts=names_outside_facts,
        cost=price_usage(usage.usage_metadata),
        judge_cost=judge_cost,
    )


def _judge(answer: Answer | None, judge_model: BaseChatModel) -> tuple[list[str], float]:
    # A fallback answer is the facts themselves, so only the LLM's own text needs a judge.
    if answer is None or answer.is_fallback:
        return [], 0.0

    with get_usage_metadata_callback() as usage:
        names_outside_facts = find_names_outside_facts(judge_model, answer)

    return names_outside_facts, price_usage(usage.usage_metadata)


if __name__ == "__main__":
    main()
