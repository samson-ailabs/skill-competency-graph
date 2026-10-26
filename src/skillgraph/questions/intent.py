"""Parses a learner's question into a typed intent (ADR-0010)."""

from typing import Literal

from langchain.chat_models import init_chat_model
from langchain_core.language_models import BaseChatModel
from pydantic import BaseModel, ConfigDict, Field

from skillgraph.config import Settings
from skillgraph.domain import Economy
from skillgraph.questions.templates import render_prompt
from skillgraph.tuning import PARSE_MODEL

# The class docstrings and field descriptions are part of the schema that the LLM reads.


class _Intent(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class RoleSkillsIntent(_Intent):
    """The skills that a role needs, when the learner gives no skills or role of their own."""

    kind: Literal["role_skills"]
    role: str = Field(description="The role, as the learner wrote it.")


class LearningPathIntent(_Intent):
    """An ordered path, or the fastest route, from the learner's skills to a target role."""

    kind: Literal["learning_path"]
    skills: list[str] = Field(
        description="The skills the learner has, each as written; empty if none."
    )
    role: str = Field(description="The target role, as the learner wrote it.")


class GapAnalysisIntent(_Intent):
    """What the learner lacks for a target role, given their skills or their current role."""

    kind: Literal["gap_analysis"]
    skills: list[str] = Field(
        description="The skills the learner has, each as written; empty if none."
    )
    current_role: str | None = Field(description="The learner's current role as written, if named.")
    role: str = Field(description="The target role, as the learner wrote it.")


class CourseSuggestionIntent(_Intent):
    """Courses to learn one skill."""

    kind: Literal["course_suggestion"]
    skill: str = Field(description="The skill to learn, as the learner wrote it.")


class TransferabilityIntent(_Intent):
    """Which skills of one economy transfer to another; tech is Digital, healthcare is Care."""

    kind: Literal["transferability"]
    source_economy: Economy
    target_economy: Economy
    both_directions: bool = Field(
        description="True when the question asks about transfer between two economies."
    )


class ClarificationIntent(_Intent):
    """A question that lacks a target role, a skill or an economy, or names another economy."""

    kind: Literal["clarification"]
    reason: Literal["missing_role", "missing_skill", "missing_economy", "unknown_economy"]
    mention: str | None = Field(description="The words that caused the clarification, if any.")


class OutOfScopeIntent(_Intent):
    """A question that none of the other kinds answers."""

    kind: Literal["out_of_scope"]


Intent = (
    RoleSkillsIntent
    | LearningPathIntent
    | GapAnalysisIntent
    | CourseSuggestionIntent
    | TransferabilityIntent
    | ClarificationIntent
    | OutOfScopeIntent
)


# Structured output takes one model, not a union. It has no discriminator either, because
# pydantic writes one as "oneOf", which the providers' schemas do not support; the literal
# kind still tells the members apart.
class _IntentReply(_Intent):
    intent: Intent


def build_parse_model(settings: Settings) -> BaseChatModel:
    """Returns the chat model that parses questions.

    Raises:
        ValueError: No Anthropic API key is set.
    """
    if settings.anthropic_api_key is None:
        raise ValueError("ANTHROPIC_API_KEY is not set; it is needed to parse questions")

    return init_chat_model(PARSE_MODEL, api_key=settings.anthropic_api_key.get_secret_value())


def parse_question(model: BaseChatModel, question: str) -> Intent:
    """Returns the intent of the question, with each name as the learner wrote it."""
    parser = model.with_structured_output(_IntentReply, method="json_schema")
    reply = parser.invoke([("system", render_prompt("parse_question", {})), ("user", question)])
    if not isinstance(reply, _IntentReply):
        raise TypeError(f"structured output returned {type(reply).__name__}")

    return reply.intent
