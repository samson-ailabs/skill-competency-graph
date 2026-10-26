"""Resolves the role and skill names in a question to graph IDs (ADR-0009)."""

import logging
import re
from collections.abc import Mapping, Sequence
from typing import Literal, NamedTuple

import httpx
from pydantic import BaseModel

from skillgraph.config import Settings
from skillgraph.domain import EntityKind
from skillgraph.questions.templates import render_prompt
from skillgraph.tuning import (
    CANDIDATE_PROBABILITY,
    DECISION_MODEL,
    DECISION_TIMEOUT_SECONDS,
    MATCH_PROBABILITY,
    MAX_CANDIDATES,
)

NO_MATCH = "no_match"
_JEV_URL = "https://api.typesafe.ai/v1"
_LOGGER = logging.getLogger(__name__)


class Mention(NamedTuple):
    """A role or skill name as the learner wrote it."""

    kind: EntityKind
    text: str


class Resolution(NamedTuple):
    """The ID that a mention names; without one, candidates if ambiguous, none if unknown."""

    mention: Mention
    entity_id: str | None
    candidate_ids: tuple[str, ...]


class _ChoiceQuestion(BaseModel):
    type: Literal["choice"] = "choice"
    instructions: str
    criteria: dict[str, str]


class _ChoiceAnswer(BaseModel):
    probabilities: dict[str, float]


class _DecisionResponse(BaseModel):
    answers: dict[str, _ChoiceAnswer]


def build_decision_client(settings: Settings) -> httpx.Client | None:
    """Returns a client for the Jev decision model, or None when no key is set."""
    if settings.typesafe_api_key is None:
        return None

    return httpx.Client(
        base_url=_JEV_URL,
        headers={"Authorization": f"Bearer {settings.typesafe_api_key.get_secret_value()}"},
        timeout=DECISION_TIMEOUT_SECONDS,
    )


def resolve_mentions(
    question: str,
    mentions: Sequence[Mention],
    names_by_kind: Mapping[EntityKind, Mapping[str, str]],
    client: httpx.Client | None,
) -> list[Resolution]:
    """Returns the resolution of each mention in the question; without a client, titles alone.

    Raises:
        ValueError: A catalogue has more names than one choice question takes.
    """
    resolutions: dict[Mention, Resolution] = {}
    open_mentions: list[Mention] = []
    for mention in mentions:
        names = names_by_kind[mention.kind]

        exact_ids = _find_exact_ids(mention.text, names)
        if len(exact_ids) == 1:
            resolutions[mention] = Resolution(mention, exact_ids[0], ())
            continue

        # A name whose words lie inside several titles, such as "engineer", is ambiguous.
        containing_ids = _find_containing_ids(mention.text, names)
        if len(containing_ids) > 1:
            resolutions[mention] = Resolution(mention, None, tuple(containing_ids))
            continue

        open_mentions.append(mention)

    answers = _ask_decision_model_if_available(client, question, open_mentions, names_by_kind)
    for mention, probabilities in zip(open_mentions, answers, strict=True):
        if probabilities is None:
            resolutions[mention] = Resolution(mention, None, ())
        else:
            resolutions[mention] = decide_resolution(mention, probabilities)

    return [resolutions[mention] for mention in mentions]


def decide_resolution(mention: Mention, probabilities: Mapping[str, float]) -> Resolution:
    """Returns the resolution that the decision model's probabilities support."""
    ids_by_probability = sorted(
        (option for option in probabilities if option != NO_MATCH),
        key=lambda entity_id: (-probabilities[entity_id], entity_id),
    )

    if ids_by_probability and probabilities[ids_by_probability[0]] >= MATCH_PROBABILITY:
        return Resolution(mention, ids_by_probability[0], ())

    candidate_ids = tuple(
        entity_id
        for entity_id in ids_by_probability
        if probabilities[entity_id] >= CANDIDATE_PROBABILITY
    )
    return Resolution(mention, None, candidate_ids)


def _find_exact_ids(text: str, names: Mapping[str, str]) -> list[str]:
    words = _words(text)
    if not words:
        return []

    return sorted(entity_id for entity_id, name in names.items() if _words(name) == words)


def _find_containing_ids(text: str, names: Mapping[str, str]) -> list[str]:
    words = set(_words(text))
    if not words:
        return []

    return sorted(entity_id for entity_id, name in names.items() if words <= set(_words(name)))


def _words(name: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", name.lower())


def _ask_decision_model_if_available(
    client: httpx.Client | None,
    question: str,
    mentions: Sequence[Mention],
    names_by_kind: Mapping[EntityKind, Mapping[str, str]],
) -> Sequence[Mapping[str, float] | None]:
    if not mentions or client is None:
        return [None] * len(mentions)

    choice_questions = _build_choice_questions(mentions, names_by_kind)

    # A failed or invalid answer makes the system ask the learner, not fail. A pydantic
    # ValidationError and a JSON decode error are both ValueErrors.
    try:
        return _ask_decision_model(client, question, choice_questions)
    except (httpx.HTTPError, ValueError) as error:
        _LOGGER.warning("decision model gave no valid answer, asking the learner: %s", error)
        return [None] * len(mentions)


def _build_choice_questions(
    mentions: Sequence[Mention], names_by_kind: Mapping[EntityKind, Mapping[str, str]]
) -> dict[str, _ChoiceQuestion]:
    choice_questions = {}
    for index, mention in enumerate(mentions):
        names = names_by_kind[mention.kind]
        if len(names) > MAX_CANDIDATES:
            raise ValueError(
                f"{len(names)} {mention.kind} names do not fit one choice question; "
                "the catalogue needs a coarse gate (ADR-0009)"
            )

        no_match_option = render_prompt("no_match_option", {"kind": mention.kind})
        instructions = render_prompt(
            "resolve_mention", {"kind": mention.kind, "mention": mention.text, "no_match": NO_MATCH}
        )
        choice_questions[f"mention_{index}"] = _ChoiceQuestion(
            instructions=instructions, criteria={**names, NO_MATCH: no_match_option}
        )
    return choice_questions


def _ask_decision_model(
    client: httpx.Client, question: str, choice_questions: Mapping[str, _ChoiceQuestion]
) -> list[dict[str, float]]:
    response = client.post(
        "/systemone",
        json={
            "model": DECISION_MODEL,
            "state": question,
            "questions": {
                name: choice_question.model_dump()
                for name, choice_question in choice_questions.items()
            },
        },
    )
    response.raise_for_status()
    answers = _DecisionResponse.model_validate(response.json()).answers

    return _check_answers(choice_questions, answers)


def _check_answers(
    choice_questions: Mapping[str, _ChoiceQuestion], answers: Mapping[str, _ChoiceAnswer]
) -> list[dict[str, float]]:
    if answers.keys() != choice_questions.keys():
        raise ValueError("the decision model did not answer exactly the questions that were asked")

    mention_probabilities = []
    for name, choice_question in choice_questions.items():
        probabilities = answers[name].probabilities
        if not probabilities.keys() <= choice_question.criteria.keys():
            raise ValueError(f"the decision model returned an option that was not offered: {name}")

        mention_probabilities.append(probabilities)
    return mention_probabilities
