"""The outcomes of a conversation turn, and the queries that answer a resolved request."""

from typing import Literal

from neo4j import Driver
from pydantic import BaseModel, ConfigDict

from skillgraph.database.fetch import fetch_role_requirements
from skillgraph.domain import Economy, EntityKind
from skillgraph.queries.reports import (
    CourseReport,
    GapReport,
    PathReport,
    RoleReport,
    TransferReport,
    analyse_gaps,
    analyse_transfer,
    list_role_skills,
    plan_learning_path,
    suggest_courses,
)


class _Outcome(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


# The requests have the field names of the labelled questions in eval/.
class RoleSkillsRequest(_Outcome):
    """The skills that a role needs."""

    kind: Literal["role_skills"] = "role_skills"
    role_id: str


class LearningPathRequest(_Outcome):
    """A learning path to a role from the learner's skills and their current role."""

    kind: Literal["learning_path"] = "learning_path"
    skill_ids: tuple[str, ...]
    current_role_id: str | None = None
    role_id: str


class GapAnalysisRequest(_Outcome):
    """The gaps of the learner for a role, from their skills and their current role."""

    kind: Literal["gap_analysis"] = "gap_analysis"
    skill_ids: tuple[str, ...]
    current_role_id: str | None = None
    role_id: str


class CourseSuggestionRequest(_Outcome):
    """The courses that teach a skill."""

    kind: Literal["course_suggestion"] = "course_suggestion"
    skill_id: str


class TransferabilityRequest(_Outcome):
    """The skills that transfer from a source to a target economy, in each direction."""

    kind: Literal["transferability"] = "transferability"
    directions: tuple[tuple[Economy, Economy], ...]


Request = (
    RoleSkillsRequest
    | LearningPathRequest
    | GapAnalysisRequest
    | CourseSuggestionRequest
    | TransferabilityRequest
)

ClarificationReason = Literal[
    "unknown_role",
    "unknown_skill",
    "unknown_economy",
    "ambiguous_role",
    "ambiguous_skill",
    "missing_role",
    "missing_skill",
    "missing_economy",
    "same_economy",
]


class Clarification(_Outcome):
    """What the system asks the learner, with the candidates when a name is ambiguous."""

    reason: ClarificationReason
    mention: str | None = None
    entity_kind: EntityKind | None = None
    candidate_ids: tuple[str, ...] = ()


class Refusal(_Outcome):
    """A question that the system does not answer."""

    reason: Literal["out_of_scope", "not_understood", "not_found"]


Outcome = Request | Clarification | Refusal

Report = RoleReport | PathReport | GapReport | CourseReport | TransferReport


def run_request(driver: Driver, request: Request) -> list[Report]:
    """Returns the reports that answer the request; transferability has one per direction."""
    reports: list[Report]
    match request:
        case RoleSkillsRequest():
            reports = [list_role_skills(driver, request.role_id)]

        case LearningPathRequest():
            skill_ids = _learner_skill_ids(driver, request.skill_ids, request.current_role_id)
            reports = [plan_learning_path(driver, skill_ids, request.role_id)]

        case GapAnalysisRequest():
            skill_ids = _learner_skill_ids(driver, request.skill_ids, request.current_role_id)
            reports = [analyse_gaps(driver, skill_ids, request.role_id)]

        case CourseSuggestionRequest():
            reports = [suggest_courses(driver, request.skill_id)]

        case TransferabilityRequest():
            reports = [
                analyse_transfer(driver, source, target) for source, target in request.directions
            ]

    return reports


def _learner_skill_ids(
    driver: Driver, skill_ids: tuple[str, ...], current_role_id: str | None
) -> list[str]:
    # A current role stands for every skill that it requires (dataset card).
    learner_skill_ids = set(skill_ids)
    if current_role_id is not None:
        requirements = fetch_role_requirements(driver, current_role_id)
        learner_skill_ids |= {requirement.skill_id for requirement in requirements}

    return sorted(learner_skill_ids)
