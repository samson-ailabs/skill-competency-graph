"""Phrases what the system tells the learner, naming only entities from the graph (ADR-0012)."""

import re
from collections.abc import Callable, Mapping, Sequence
from functools import cache
from typing import NamedTuple, get_args

from langchain_core.language_models import BaseChatModel

from skillgraph.domain import Economy, EntityKind
from skillgraph.questions.facts import (
    MARKER,
    build_facts,
    get_names,
    mark,
    put_names,
    render_markdown_bold,
)
from skillgraph.questions.request import Clarification, ClarificationReason, Refusal, Report
from skillgraph.questions.templates import render_prompt
from skillgraph.tuning import MAX_OFFERED_CANDIDATES


def _join_choices(names: Sequence[str]) -> str:
    return f"{', '.join(names[:-1])} or {names[-1]}"


_ECONOMIES: tuple[str, ...] = get_args(Economy)
_ECONOMY_CHOICES = _join_choices(_ECONOMIES)

_FOLLOW_UPS: dict[ClarificationReason, str] = {
    "unknown_role": 'I could not find a role called "{mention}". Which role do you mean?',
    "unknown_skill": 'I could not find a skill called "{mention}". Which skill do you mean?',
    "ambiguous_role": 'Which role do you mean by "{mention}": {options}?',
    "ambiguous_skill": 'Which skill do you mean by "{mention}": {options}?',
    "missing_role": "Which role do you want to reach?",
    "missing_skill": "Which skill do you mean?",
    "missing_economy": f"Which economy do you mean: {_ECONOMY_CHOICES}?",
    "unknown_economy": f'"{{mention}}" is not an economy that I know. Is it {_ECONOMY_CHOICES}?',
    "same_economy": "Transfer needs two different economies. Which other one do you mean?",
}
_ONE_CANDIDATE = 'By "{mention}", do you mean {options}?'
_TOO_MANY_CANDIDATES = '"{mention}" fits {count} {kind}s. Please give a fuller name.'
_REFUSALS = {
    "out_of_scope": (
        "I can answer questions about the skills that a role needs, learning paths, skill gaps, "
        f"courses, and skills that transfer between the {', '.join(_ECONOMIES)} economies."
    ),
    "not_understood": "Sorry, I could not understand the question. Please ask it again.",
    "not_found": "Sorry, the skill graph has no role or skill by that name. Ask about another one.",
}


class Answer(NamedTuple):
    """The answer text, its facts, and whether the text is those facts because the LLM failed."""

    text: str
    facts: str
    is_fallback: bool
    # The graph IDs that the facts name, in the order of their first mention.
    entity_ids: tuple[str, ...]


def phrase_answer(
    model: BaseChatModel,
    question: str,
    reports: Sequence[Report],
    catalogue_names: frozenset[str],
    render_name: Callable[[str], str] = render_markdown_bold,
) -> Answer:
    """Returns the LLM's answer from the reports, or the facts when it names anything else."""
    facts = "\n".join(build_facts(reports))
    report_names = get_names(reports)
    names = {entity_id: report_names[entity_id] for entity_id in MARKER.findall(facts)}

    legend = "\n".join(f"{mark(entity_id)} = {name}" for entity_id, name in sorted(names.items()))
    answer_input = render_prompt(
        "phrase_answer_input", {"question": question, "facts": facts, "names": legend}
    )
    reply = model.invoke([("system", render_prompt("phrase_answer", {})), ("user", answer_input)])
    facts_with_names = put_names(facts, names, render_name)
    entity_ids = tuple(names)
    if is_grounded(reply.text, names, catalogue_names):
        reply_text = _drop_names_before_their_markers(reply.text, names)
        reply_with_names = put_names(reply_text, names, render_name)
        return Answer(reply_with_names, facts_with_names, is_fallback=False, entity_ids=entity_ids)

    return Answer(facts_with_names, facts_with_names, is_fallback=True, entity_ids=entity_ids)


def is_grounded(text: str, names: Mapping[str, str], catalogue_names: frozenset[str]) -> bool:
    """Returns whether each marker is a fact, each fact ID has a marker and no other name shows."""
    for entity_id in MARKER.findall(text):
        if entity_id not in names:
            return False

    prose = MARKER.sub(" ", text)
    for entity_id in names:
        if re.search(rf"(?<!\w){re.escape(entity_id)}(?!\w)", prose):
            return False

    fact_names = {name.lower() for name in names.values()}
    for name in _compile_name_pattern(catalogue_names).findall(prose):
        if name.lower() not in fact_names:
            return False

    return True


# The LLM can copy a name from the question and then write its marker too.
def _drop_names_before_their_markers(text: str, names: Mapping[str, str]) -> str:
    for entity_id, name in names.items():
        name_pattern = rf"(?<!\w){re.escape(name)}(?:\s+(?:role|skill|course|track))?,?\s+"
        text = re.sub(
            rf"{name_pattern}(?={re.escape(mark(entity_id))})", "", text, flags=re.IGNORECASE
        )

    return text


def phrase_clarification(
    clarification: Clarification, names_by_kind: Mapping[EntityKind, Mapping[str, str]]
) -> str:
    """Returns the follow-up question that asks the learner for the missing detail."""
    kind = clarification.entity_kind
    candidate_ids = clarification.candidate_ids
    if kind is None or not candidate_ids:
        return _FOLLOW_UPS[clarification.reason].format(mention=clarification.mention)

    if len(candidate_ids) > MAX_OFFERED_CANDIDATES:
        return _TOO_MANY_CANDIDATES.format(
            mention=clarification.mention, count=len(candidate_ids), kind=kind
        )

    candidate_names = [names_by_kind[kind][candidate_id] for candidate_id in candidate_ids]
    if len(candidate_names) == 1:
        return _ONE_CANDIDATE.format(mention=clarification.mention, options=candidate_names[0])

    return _FOLLOW_UPS[clarification.reason].format(
        mention=clarification.mention, options=_join_choices(candidate_names)
    )


def phrase_refusal(refusal: Refusal) -> str:
    """Returns why the system does not answer the question."""
    return _REFUSALS[refusal.reason]


# The longest names come first, so a name that contains a shorter name matches as itself.
@cache
def _compile_name_pattern(catalogue_names: frozenset[str]) -> re.Pattern[str]:
    alternatives = "|".join(
        re.escape(name) for name in sorted(catalogue_names, key=len, reverse=True)
    )
    return re.compile(rf"(?<!\w)(?:{alternatives})(?!\w)", re.IGNORECASE)
