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
from skillgraph.questions.answer import phrase_clarification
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
from skillgraph.questions.resolve import (
    Mention,
    Resolution,
    choose_candidate,
    is_rejection,
    resolve_mentions,
)
from skillgraph.questions.templates import render_prompt
from skillgraph.tuning import MAX_UNSETTLED_REPLIES

_NamingIntent = RoleSkillsIntent | LearningPathIntent | GapAnalysisIntent | CourseSuggestionIntent


class _MentionEntity(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    entity_kind: EntityKind
    mention: str
    entity_id: str


class _State(TypedDict, total=False):
    question: str
    # Unlike `question`, it gains every reply, not only those that the LLM parses again.
    question_with_replies: str
    intent: Intent
    mention_matches: list[_MentionEntity]
    # The candidates that the learner turned down; the system does not offer them again.
    rejections: list[_MentionEntity]
    unsettled_replies: int
    # The number of matched entities and rejections when a reply goes to parse; None otherwise.
    settled_count_before_reply: int | None
    outcome: Outcome


# The checkpointer reads back only these types; any other model comes back as a plain dict.
_STATE_TYPES: list[type[BaseModel]] = [
    _MentionEntity,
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
        outcome, mention_matches = _resolve(state, self.names_by_kind, self.decision_client)

        unsettled_replies = state["unsettled_replies"]
        settled_count = _count_settled(mention_matches, state["rejections"])
        if settled_count == state["settled_count_before_reply"]:
            unsettled_replies += 1

        if isinstance(outcome, Clarification) and unsettled_replies >= MAX_UNSETTLED_REPLIES:
            outcome = _build_refusal(outcome)

        return {
            "outcome": outcome,
            "mention_matches": mention_matches,
            "unsettled_replies": unsettled_replies,
            "settled_count_before_reply": None,
        }

    # On resume the node runs again from its start, so no service call before the interrupt.
    def ask(self, state: _State) -> Command[Literal["parse", "resolve"]]:
        clarification = state["outcome"]
        if not isinstance(clarification, Clarification):
            raise TypeError(f"ask needs a clarification, not {type(clarification).__name__}")

        reply = str(interrupt(clarification))
        is_rejection_reply = is_rejection(reply)
        follow_up = phrase_clarification(clarification, self.names_by_kind)
        question_with_replies = _join_reply(state["question_with_replies"], follow_up, reply)

        # A plain "no" picks nothing, so the decision model need not read it.
        mention_match = None
        if not is_rejection_reply:
            mention_match = _match_reply(
                clarification, reply, self.names_by_kind, self.decision_client
            )

        if mention_match is not None:
            return Command(
                update={
                    "mention_matches": [*state["mention_matches"], mention_match],
                    "question_with_replies": question_with_replies,
                },
                goto="resolve",
            )

        settled_count = _count_settled(state["mention_matches"], state["rejections"])
        rejections = state["rejections"]
        if is_rejection_reply:
            rejections = [*rejections, *_build_rejections(clarification)]

        return Command(
            update={
                "question": _join_reply(state["question"], follow_up, reply),
                "question_with_replies": question_with_replies,
                "rejections": rejections,
                "settled_count_before_reply": settled_count,
            },
            goto="parse",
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
    config = _build_config(conversation_id)
    if flow.get_state(config).interrupts:
        state = flow.invoke(Command(resume=text), config)
    else:
        state = flow.invoke(
            {
                "question": text,
                "question_with_replies": text,
                "mention_matches": [],
                "rejections": [],
                "unsettled_replies": 0,
                "settled_count_before_reply": None,
            },
            config,
        )

    interrupts = state.get("__interrupt__")
    if interrupts:
        clarification: Clarification = interrupts[0].value
        return clarification

    outcome: Outcome = state["outcome"]
    return outcome


def get_question_with_replies(
    flow: CompiledStateGraph[Any, Any, Any, Any], conversation_id: str
) -> str:
    """Returns the conversation's question with every follow-up and reply, for the answer."""
    state = flow.get_state(_build_config(conversation_id))
    question_with_replies: str = state.values["question_with_replies"]
    return question_with_replies


def _build_config(conversation_id: str) -> RunnableConfig:
    return {"configurable": {"thread_id": conversation_id}}


def _join_reply(question: str, follow_up: str, reply: str) -> str:
    return render_prompt(
        "follow_up", {"question": question, "follow_up": follow_up, "reply": reply}
    )


def _next_step(state: _State) -> str:
    if isinstance(state["outcome"], Clarification):
        return "ask"

    return END


def _count_settled(mention_matches: list[_MentionEntity], rejections: list[_MentionEntity]) -> int:
    # Two wordings of one name point to the same entity, so count entities, not mentions. Each
    # rejected entity is ruled out for good, so it counts as settled too.
    entities = {(match.entity_kind, match.entity_id) for match in mention_matches}
    rejected_entities = {(rejection.entity_kind, rejection.entity_id) for rejection in rejections}
    return len(entities) + len(rejected_entities)


def _build_refusal(clarification: Clarification) -> Refusal:
    if clarification.reason in ("unknown_role", "unknown_skill"):
        return Refusal(reason="not_found")

    return Refusal(reason="not_understood")


def _resolve(
    state: _State,
    names_by_kind: Mapping[EntityKind, Mapping[str, str]],
    decision_client: httpx.Client | None,
) -> tuple[Outcome, list[_MentionEntity]]:
    intent = state["intent"]
    mention_matches = state["mention_matches"]

    match intent:
        case OutOfScopeIntent():
            return Refusal(reason="out_of_scope"), mention_matches

        case ClarificationIntent():
            return Clarification(reason=intent.reason, mention=intent.mention), mention_matches

        case TransferabilityIntent():
            return _build_transferability(intent), mention_matches

    return _resolve_names(state, intent, names_by_kind, decision_client)


def _build_transferability(intent: TransferabilityIntent) -> Outcome:
    if intent.source_economy == intent.target_economy:
        return Clarification(reason="same_economy", mention=intent.source_economy)

    directions = [(intent.source_economy, intent.target_economy)]
    if intent.both_directions:
        directions.append((intent.target_economy, intent.source_economy))

    # A request keeps its lists sorted, so one question gives one request.
    return TransferabilityRequest(directions=tuple(sorted(directions)))


def _resolve_names(
    state: _State,
    intent: _NamingIntent,
    names_by_kind: Mapping[EntityKind, Mapping[str, str]],
    decision_client: httpx.Client | None,
) -> tuple[Outcome, list[_MentionEntity]]:
    ids_by_mention = {
        Mention(mention_match.entity_kind, mention_match.mention): mention_match.entity_id
        for mention_match in state["mention_matches"]
    }
    entity_ids: dict[Mention, str] = {}
    open_mentions: list[Mention] = []
    for mention in _mentions_of(intent):
        if mention in ids_by_mention:
            entity_ids[mention] = ids_by_mention[mention]
        else:
            open_mentions.append(mention)

    mention_matches = list(state["mention_matches"])
    open_resolutions: list[Resolution] = []
    resolutions = resolve_mentions(state["question"], open_mentions, names_by_kind, decision_client)
    for resolution in _drop_rejections(resolutions, state["rejections"]):
        if resolution.entity_id is None:
            open_resolutions.append(resolution)
            continue

        entity_ids[resolution.mention] = resolution.entity_id
        mention_matches.append(
            _MentionEntity(
                entity_kind=resolution.mention.kind,
                mention=resolution.mention.text,
                entity_id=resolution.entity_id,
            )
        )

    if open_resolutions:
        return _build_clarification(open_resolutions[0]), mention_matches

    return _build_request(intent, entity_ids), mention_matches


def _drop_rejections(
    resolutions: list[Resolution], rejections: list[_MentionEntity]
) -> list[Resolution]:
    # The LLM parses the question again after each reply and can change the case of a name.
    rejection_ids_by_mention: dict[Mention, set[str]] = {}
    for rejection in rejections:
        mention = _fold_case(Mention(rejection.entity_kind, rejection.mention))
        rejection_ids_by_mention.setdefault(mention, set()).add(rejection.entity_id)

    resolutions_left = []
    for resolution in resolutions:
        rejection_ids = rejection_ids_by_mention.get(_fold_case(resolution.mention), set())
        resolutions_left.append(_drop_ids(resolution, rejection_ids))

    return resolutions_left


def _fold_case(mention: Mention) -> Mention:
    return Mention(mention.kind, mention.text.casefold())


def _drop_ids(resolution: Resolution, entity_ids: set[str]) -> Resolution:
    if resolution.entity_id in entity_ids:
        return resolution._replace(entity_id=None, candidate_ids=())

    candidate_ids = tuple(
        entity_id for entity_id in resolution.candidate_ids if entity_id not in entity_ids
    )
    return resolution._replace(candidate_ids=candidate_ids)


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
    # Several names can resolve to one skill.
    return tuple(sorted({entity_ids[Mention("skill", skill)] for skill in skills}))


def _match_reply(
    clarification: Clarification,
    reply: str,
    names_by_kind: Mapping[EntityKind, Mapping[str, str]],
    decision_client: httpx.Client | None,
) -> _MentionEntity | None:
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

    return _MentionEntity(entity_kind=kind, mention=mention_text, entity_id=entity_id)


def _build_rejections(clarification: Clarification) -> list[_MentionEntity]:
    # Only for the types: a clarification without a kind or a mention offers no candidates.
    kind = clarification.entity_kind
    mention = clarification.mention
    if kind is None or mention is None:
        return []

    return [
        _MentionEntity(entity_kind=kind, mention=mention, entity_id=entity_id)
        for entity_id in clarification.candidate_ids
    ]
