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
    DECISION_RETRIES,
    DECISION_TIMEOUT_SECONDS,
    MATCH_PROBABILITY,
    MAX_CANDIDATES,
)

NO_MATCH = "no_match"
_JEV_URL = "https://api.typesafe.ai/v1"
_YES_WORDS = frozenset({"yes", "y", "yeah", "yep", "yup", "sure", "ok", "okay", "correct"})
# Words that can stand next to a yes without changing it, as in "yes please, that one".
_FILLER_WORDS = frozenset({"please", "that", "this", "one", "it", "is"})
_NO_WORDS = frozenset({"no", "n", "nope", "not", "neither", "none", "wrong"})
_LOGGER = logging.getLogger(__name__)


class Mention(NamedTuple):
    """A role or skill name as the learner wrote it."""

    kind: EntityKind
    text: str


class Resolution(NamedTuple):
    """The ID that a mention names; without one, the candidates to offer, or none if unknown."""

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

        exact_ids = find_exact_ids(mention.text, names)
        if len(exact_ids) == 1:
            resolutions[mention] = Resolution(mention, exact_ids[0], ())
            continue

        # Until the model answers, a single title that contains the name is offered, not taken.
        containing_ids = find_containing_ids(mention.text, names)
        resolutions[mention] = Resolution(mention, None, tuple(containing_ids))
        if len(containing_ids) > 1:
            continue

        open_mentions.append(mention)

    answers = _ask_about_mentions(question, open_mentions, names_by_kind, client)
    for mention, probabilities in zip(open_mentions, answers, strict=True):
        if probabilities is not None:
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


def choose_candidate(
    mention: Mention,
    candidate_names: Mapping[str, str],
    reply: str,
    client: httpx.Client | None,
) -> str | None:
    """Returns the ID of the offered candidate that the learner's reply picks, or None."""
    yes_id = _find_yes_id(reply, candidate_names)
    if yes_id is not None:
        return yes_id

    # A reply can name a candidate only to reject it, so only a reply whose words all lie in
    # one name picks it.
    reply_ids = find_containing_ids(reply, candidate_names)
    if len(reply_ids) == 1:
        return reply_ids[0]

    if client is None:
        return None

    options = "\n".join(
        f"{number}. {name}" for number, name in enumerate(candidate_names.values(), start=1)
    )
    instructions = render_prompt(
        "choose_candidate",
        {"kind": mention.kind, "mention": mention.text, "options": options, "no_match": NO_MATCH},
    )
    choice_question = _build_choice_question(instructions, mention.kind, candidate_names)

    answers = _ask_or_none(reply, {"reply": choice_question}, client)
    if answers is None:
        return None

    return decide_resolution(mention, answers[0]).entity_id


def is_rejection(reply: str) -> bool:
    """Returns whether the reply rejects the offered candidates, as "no" or "neither" does."""
    # Any other word, as in "not sure" or "not that one", changes what the reply means.
    reply_words = set(_words(reply))
    return bool(reply_words) and reply_words <= _NO_WORDS


def find_exact_ids(text: str, names: Mapping[str, str]) -> list[str]:
    """Returns the IDs whose name has the same words as the text, ignoring case and punctuation."""
    words = _words(text)
    if not words:
        return []

    return sorted(entity_id for entity_id, name in names.items() if _words(name) == words)


def find_containing_ids(text: str, names: Mapping[str, str]) -> list[str]:
    """Returns the IDs whose name contains every word of the text."""
    words = set(_words(text))
    if not words:
        return []

    return sorted(entity_id for entity_id, name in names.items() if words <= set(_words(name)))


def _find_yes_id(reply: str, candidate_names: Mapping[str, str]) -> str | None:
    if len(candidate_names) != 1:
        return None

    [(candidate_id, candidate_name)] = candidate_names.items()
    reply_words = set(_words(reply))
    if not reply_words & _YES_WORDS:
        return None

    # Any other word, such as "not" or "but", can turn the reply into a rejection.
    if not reply_words <= _YES_WORDS | _FILLER_WORDS | set(_words(candidate_name)):
        return None

    return candidate_id


def _words(name: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", name.lower())


def _ask_about_mentions(
    question: str,
    mentions: Sequence[Mention],
    names_by_kind: Mapping[EntityKind, Mapping[str, str]],
    client: httpx.Client | None,
) -> Sequence[Mapping[str, float] | None]:
    if not mentions or client is None:
        return [None] * len(mentions)

    choice_questions = _build_choice_questions(mentions, names_by_kind)
    answers = _ask_or_none(question, choice_questions, client)
    if answers is None:
        return [None] * len(mentions)

    return answers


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

        instructions = render_prompt(
            "resolve_mention", {"kind": mention.kind, "mention": mention.text, "no_match": NO_MATCH}
        )
        choice_questions[f"mention_{index}"] = _build_choice_question(
            instructions, mention.kind, names
        )

    return choice_questions


def _build_choice_question(
    instructions: str, kind: EntityKind, names: Mapping[str, str]
) -> _ChoiceQuestion:
    no_match_option = render_prompt("no_match_option", {"kind": kind})
    return _ChoiceQuestion(instructions=instructions, criteria={**names, NO_MATCH: no_match_option})


def _ask_or_none(
    text: str, choice_questions: Mapping[str, _ChoiceQuestion], client: httpx.Client
) -> list[dict[str, float]] | None:
    # A failure counts as no answer; pydantic and JSON errors are both ValueErrors.
    try:
        return _ask_decision_model(text, choice_questions, client)
    except (httpx.HTTPError, ValueError) as error:
        _LOGGER.warning("decision model gave no valid answer: %s", error)
        return None


def _ask_decision_model(
    text: str, choice_questions: Mapping[str, _ChoiceQuestion], client: httpx.Client
) -> list[dict[str, float]]:
    request = {
        "model": DECISION_MODEL,
        "state": text,
        "questions": {
            name: choice_question.model_dump() for name, choice_question in choice_questions.items()
        },
    }
    response = _post_decision_request(request, client)
    response.raise_for_status()
    answers = _DecisionResponse.model_validate(response.json()).answers

    return _check_answers(choice_questions, answers)


def _post_decision_request(request: Mapping[str, object], client: httpx.Client) -> httpx.Response:
    # A dropped connection is often a stale pooled one, so a new attempt can succeed at once.
    for _ in range(DECISION_RETRIES):
        try:
            return client.post("/systemone", json=request)
        except (httpx.NetworkError, httpx.RemoteProtocolError) as error:
            _LOGGER.warning("decision model connection dropped, trying again: %s", error)

    return client.post("/systemone", json=request)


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
