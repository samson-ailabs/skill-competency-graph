"""The conversation flow from a question to a resolved request, with clarifications (ADR-0011)."""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Literal, TypedDict, get_args

import httpx
from langchain_core.language_models import BaseChatModel
from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import Command, interrupt
from pydantic import BaseModel, ConfigDict

from skillgraph.domain import EntityKind
from skillgraph.questions.intent import (
    ClarificationIntent,
    CourseSuggestionIntent,
    GapAnalysisIntent,
    Intent,
    LearningPathIntent,
    OutOfScopeIntent,
    RoleSkillsIntent,
    TransferabilityIntent,
    parse_question,
)
from skillgraph.questions.request import (
    Clarification,
    CourseSuggestionRequest,
    GapAnalysisRequest,
    LearningPathRequest,
    Outcome,
    Refusal,
    Request,
    RoleSkillsRequest,
    TransferabilityRequest,
)
from skillgraph.questions.resolve import Mention, Resolution, choose_candidate, resolve_mentions
from skillgraph.questions.templates import render_prompt
from skillgraph.tuning import MAX_CLARIFICATIONS

_NamingIntent = RoleSkillsIntent | LearningPathIntent | GapAnalysisIntent | CourseSuggestionIntent


class _MentionMatch(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    entity_kind: EntityKind
    mention: str
    entity_id: str


class _State(TypedDict, total=False):
    question: str
    intent: Intent
    mention_matches: list[_MentionMatch]
    clarifications: int
    outcome: Outcome


# The checkpointer reads back only these types; any other model comes back as a plain dict.
_STATE_TYPES: list[type[BaseModel]] = [
    _MentionMatch,
    Clarification,
    Refusal,
    *get_args(Request),
    *get_args(Intent),
]


@dataclass(frozen=True)
class _Steps:
    parse_model: BaseChatModel
    decision_client: httpx.Client | None
    names_by_kind: Mapping[EntityKind, Mapping[str, str]]

    def parse(self, state: _State) -> _State:
        return {"intent": parse_question(self.parse_model, state["question"])}

    def resolve(self, state: _State) -> _State:
        outcome, mention_matches = _resolve(
            state["question"],
            state["intent"],
            state["mention_matches"],
            self.names_by_kind,
            self.decision_client,
        )
        if isinstance(outcome, Clarification) and state["clarifications"] >= MAX_CLARIFICATIONS:
            outcome = Refusal(reason="not_understood")

        return {"outcome": outcome, "mention_matches": mention_matches}

    # On resume the node runs again from its start, so no service call before the interrupt.
    def ask(self, state: _State) -> Command[Literal["parse", "resolve"]]:
        clarification = state["outcome"]
        if not isinstance(clarification, Clarification):
            raise TypeError(f"ask needs a clarification, not {type(clarification).__name__}")

        reply = str(interrupt(clarification))
        clarifications = state["clarifications"] + 1

        mention_match = _match_reply(clarification, reply, self.names_by_kind, self.decision_client)
        if mention_match is not None:
            return Command(
                update={
                    "mention_matches": [*state["mention_matches"], mention_match],
                    "clarifications": clarifications,
                },
                goto="resolve",
            )

        question = render_prompt("follow_up", {"question": state["question"], "reply": reply})
        return Command(
            update={"question": question, "clarifications": clarifications}, goto="parse"
        )


def build_flow(
    parse_model: BaseChatModel,
    decision_client: httpx.Client | None,
    names_by_kind: Mapping[EntityKind, Mapping[str, str]],
) -> CompiledStateGraph[Any, Any, Any, Any]:
    """Returns the conversation flow, which keeps each conversation's state in memory."""
    steps = _Steps(parse_model, decision_client, names_by_kind)

    graph = StateGraph(_State)
    graph.add_node("parse", steps.parse)
    graph.add_node("resolve", steps.resolve)
    graph.add_node("ask", steps.ask)
    graph.add_edge(START, "parse")
    graph.add_edge("parse", "resolve")
    graph.add_conditional_edges("resolve", _next_step)

    serializer = JsonPlusSerializer(
        allowed_msgpack_modules=[
            (state_type.__module__, state_type.__name__) for state_type in _STATE_TYPES
        ]
    )
    return graph.compile(checkpointer=InMemorySaver(serde=serializer))


def ask_question(
    flow: CompiledStateGraph[Any, Any, Any, Any], conversation_id: str, text: str
) -> Outcome:
    """Returns the outcome of the learner's message, which can reply to a pending clarification."""
    config: RunnableConfig = {"configurable": {"thread_id": conversation_id}}
    if flow.get_state(config).interrupts:
        state = flow.invoke(Command(resume=text), config)
    else:
        state = flow.invoke({"question": text, "mention_matches": [], "clarifications": 0}, config)

    interrupts = state.get("__interrupt__")
    if interrupts:
        clarification: Clarification = interrupts[0].value
        return clarification

    outcome: Outcome = state["outcome"]
    return outcome


def _next_step(state: _State) -> str:
    if isinstance(state["outcome"], Clarification):
        return "ask"

    return END


def _resolve(
    question: str,
    intent: Intent,
    mention_matches: list[_MentionMatch],
    names_by_kind: Mapping[EntityKind, Mapping[str, str]],
    decision_client: httpx.Client | None,
) -> tuple[Outcome, list[_MentionMatch]]:
    match intent:
        case OutOfScopeIntent():
            return Refusal(reason="out_of_scope"), mention_matches

        case ClarificationIntent():
            return Clarification(reason=intent.reason, mention=intent.mention), mention_matches

        case TransferabilityIntent():
            return _build_transferability(intent), mention_matches

    return _resolve_names(question, intent, mention_matches, names_by_kind, decision_client)


def _build_transferability(intent: TransferabilityIntent) -> Outcome:
    if intent.source_economy == intent.target_economy:
        return Clarification(reason="same_economy", mention=intent.source_economy)

    directions = [(intent.source_economy, intent.target_economy)]
    if intent.both_directions:
        directions.append((intent.target_economy, intent.source_economy))

    # A request keeps its lists sorted, so one question gives one request.
    return TransferabilityRequest(directions=tuple(sorted(directions)))


def _resolve_names(
    question: str,
    intent: _NamingIntent,
    mention_matches: list[_MentionMatch],
    names_by_kind: Mapping[EntityKind, Mapping[str, str]],
    decision_client: httpx.Client | None,
) -> tuple[Outcome, list[_MentionMatch]]:
    ids_by_mention = {
        Mention(mention_match.entity_kind, mention_match.mention): mention_match.entity_id
        for mention_match in mention_matches
    }
    entity_ids: dict[Mention, str] = {}
    open_mentions: list[Mention] = []
    for mention in _mentions_of(intent):
        if mention in ids_by_mention:
            entity_ids[mention] = ids_by_mention[mention]
        else:
            open_mentions.append(mention)

    mention_matches = list(mention_matches)
    open_resolutions: list[Resolution] = []
    for resolution in resolve_mentions(question, open_mentions, names_by_kind, decision_client):
        if resolution.entity_id is None:
            open_resolutions.append(resolution)
            continue

        entity_ids[resolution.mention] = resolution.entity_id
        mention_matches.append(
            _MentionMatch(
                entity_kind=resolution.mention.kind,
                mention=resolution.mention.text,
                entity_id=resolution.entity_id,
            )
        )

    if open_resolutions:
        return _build_clarification(open_resolutions[0]), mention_matches

    return _build_request(intent, entity_ids), mention_matches


def _mentions_of(intent: _NamingIntent) -> list[Mention]:
    match intent:
        case RoleSkillsIntent():
            return [Mention("role", intent.role)]

        case LearningPathIntent() | GapAnalysisIntent():
            mentions = [Mention("role", intent.role)]
            if intent.current_role is not None:
                mentions.append(Mention("role", intent.current_role))

            mentions.extend(Mention("skill", skill) for skill in intent.skills)
            return mentions

        case CourseSuggestionIntent():
            return [Mention("skill", intent.skill)]


def _build_clarification(resolution: Resolution) -> Clarification:
    kind = resolution.mention.kind
    if resolution.candidate_ids:
        return Clarification(
            reason=f"ambiguous_{kind}",
            mention=resolution.mention.text,
            entity_kind=kind,
            candidate_ids=resolution.candidate_ids,
        )

    return Clarification(
        reason=f"unknown_{kind}", mention=resolution.mention.text, entity_kind=kind
    )


def _build_request(intent: _NamingIntent, entity_ids: Mapping[Mention, str]) -> Request:
    match intent:
        case RoleSkillsIntent():
            return RoleSkillsRequest(role_id=entity_ids[Mention("role", intent.role)])

        case LearningPathIntent():
            return LearningPathRequest(
                skill_ids=_skill_ids(intent.skills, entity_ids),
                current_role_id=_current_role_id(intent, entity_ids),
                role_id=entity_ids[Mention("role", intent.role)],
            )

        case GapAnalysisIntent():
            return GapAnalysisRequest(
                skill_ids=_skill_ids(intent.skills, entity_ids),
                current_role_id=_current_role_id(intent, entity_ids),
                role_id=entity_ids[Mention("role", intent.role)],
            )

        case CourseSuggestionIntent():
            return CourseSuggestionRequest(skill_id=entity_ids[Mention("skill", intent.skill)])


def _current_role_id(
    intent: LearningPathIntent | GapAnalysisIntent, entity_ids: Mapping[Mention, str]
) -> str | None:
    if intent.current_role is None:
        return None

    return entity_ids[Mention("role", intent.current_role)]


def _skill_ids(skills: list[str], entity_ids: Mapping[Mention, str]) -> tuple[str, ...]:
    # Two names can resolve to one skill, such as "Docker" and "Kubernetes".
    return tuple(sorted({entity_ids[Mention("skill", skill)] for skill in skills}))


def _match_reply(
    clarification: Clarification,
    reply: str,
    names_by_kind: Mapping[EntityKind, Mapping[str, str]],
    decision_client: httpx.Client | None,
) -> _MentionMatch | None:
    # Only for the types: a clarification with candidates always has a mention and a kind.
    kind = clarification.entity_kind
    mention_text = clarification.mention
    if not clarification.candidate_ids or kind is None or mention_text is None:
        return None

    names = names_by_kind[kind]
    candidate_names = {entity_id: names[entity_id] for entity_id in clarification.candidate_ids}

    entity_id = choose_candidate(
        Mention(kind, mention_text), candidate_names, reply, decision_client
    )
    if entity_id is None:
        return None

    return _MentionMatch(entity_kind=kind, mention=mention_text, entity_id=entity_id)
