"""Sums up the stored graph for the insights of the explorer page."""

import statistics
from collections import Counter
from collections.abc import Iterable, Sequence
from typing import Any, NamedTuple, get_args

from skillgraph.database.fetch import GraphNode, GraphRelationship
from skillgraph.domain import DIFFICULTY_ORDER, TRANSFERABILITY_ORDER, Economy
from skillgraph.tuning import TOP_SKILL_COUNT

# The node labels of the Skills Framework, from the widest to the narrowest.
_FRAMEWORK_KINDS = ("Sector", "Track", "Role", "Skill", "Course")
# The label of a skill or course that has no value for a property.
_UNKNOWN = "unknown"


class LabelCount(NamedTuple):
    """How many nodes or relationships carry one value, such as a kind or a label."""

    label: str
    item_count: int


class SkillDemand(NamedTuple):
    """A skill with the number of roles that require it."""

    skill_id: str
    name: str
    economy: str
    role_count: int


class EconomyRequirements(NamedTuple):
    """The number of role requirements from the skills of one economy to the roles of another."""

    skill_economy: str
    role_economy: str
    requirement_count: int


class CourseSummary(NamedTuple):
    """The course catalogue in numbers."""

    course_count: int
    median_hours: float
    shortest_hours: int
    longest_hours: int
    sfc_funded_count: int
    skill_count_without_course: int
    difficulty_counts: list[LabelCount]


class Insights(NamedTuple):
    """The numbers that the insights tab draws."""

    kind_counts: list[LabelCount]
    relationship_counts: list[LabelCount]
    top_skills: list[SkillDemand]
    economies: list[str]
    economy_requirements: list[EconomyRequirements]
    transferability_counts: list[LabelCount]
    courses: CourseSummary


def build_insights(
    nodes: Sequence[GraphNode], relationships: Sequence[GraphRelationship]
) -> Insights:
    """Returns the numbers of the insights tab, for any labels and property values."""
    kind_counts = _count_labels((node.kind for node in nodes), _FRAMEWORK_KINDS)
    relationship_types = (relationship.relationship_type for relationship in relationships)
    relationship_counts = _count_labels(relationship_types, ())

    nodes_by_id = {node.id: node for node in nodes}
    requirements = [
        relationship
        for relationship in relationships
        if relationship.relationship_type == "REQUIRED_BY"
    ]
    top_skills = _find_top_skills(requirements, nodes_by_id)
    economies, economy_requirements = _count_economy_requirements(requirements, nodes_by_id)

    skills = [node for node in nodes if node.kind == "Skill"]
    # The page shows the most transferable first.
    transferability_order = tuple(reversed(TRANSFERABILITY_ORDER))
    transferability_counts = _count_labels(
        (_get_label(skill.properties, "transferability") for skill in skills),
        transferability_order,
    )

    return Insights(
        kind_counts,
        relationship_counts,
        top_skills,
        economies,
        economy_requirements,
        transferability_counts,
        _summarise_courses(nodes, relationships),
    )


def _count_labels(labels: Iterable[str], framework_order: Sequence[str]) -> list[LabelCount]:
    counts = Counter(labels)
    label_order = sorted(counts, key=lambda label: _get_label_rank(label, framework_order))
    return [LabelCount(label, counts[label]) for label in label_order]


def _get_label_rank(label: str, framework_order: Sequence[str]) -> tuple[int, int, str]:
    # The framework's values keep their order; a value from another source follows them, and
    # "unknown" comes last.
    if label in framework_order:
        return (0, framework_order.index(label), label)
    if label == _UNKNOWN:
        return (2, 0, label)
    return (1, 0, label)


def _find_top_skills(
    requirements: Sequence[GraphRelationship], nodes_by_id: dict[str, GraphNode]
) -> list[SkillDemand]:
    role_counts = Counter(requirement.start_id for requirement in requirements)
    demands = []
    for skill_id, role_count in role_counts.items():
        skill = nodes_by_id[skill_id]
        demands.append(
            SkillDemand(skill_id, skill.name, _get_label(skill.properties, "economy"), role_count)
        )

    # Ties go by name, so that the same graph always gives the same list.
    demands.sort(key=lambda demand: (-demand.role_count, demand.name))
    if len(demands) <= TOP_SKILL_COUNT:
        return demands

    cut_role_count = demands[TOP_SKILL_COUNT - 1].role_count
    return [demand for demand in demands if demand.role_count >= cut_role_count]


def _count_economy_requirements(
    requirements: Sequence[GraphRelationship], nodes_by_id: dict[str, GraphNode]
) -> tuple[list[str], list[EconomyRequirements]]:
    pair_counts: Counter[tuple[str, str]] = Counter()
    economy_labels: set[str] = set()
    for requirement in requirements:
        skill_economy = _get_label(nodes_by_id[requirement.start_id].properties, "economy")
        role_economy = _get_label(nodes_by_id[requirement.end_id].properties, "economy")
        pair_counts[skill_economy, role_economy] += 1
        economy_labels.update((skill_economy, role_economy))

    framework_order = get_args(Economy)
    economies = sorted(economy_labels, key=lambda label: _get_label_rank(label, framework_order))

    # Every pair gets a count, zero included, so that the page draws a full matrix.
    economy_requirements = []
    for skill_economy in economies:
        for role_economy in economies:
            requirement_count = pair_counts[skill_economy, role_economy]
            economy_requirements.append(
                EconomyRequirements(skill_economy, role_economy, requirement_count)
            )

    return economies, economy_requirements


def _get_label(properties: dict[str, Any], key: str) -> str:
    return str(properties.get(key, _UNKNOWN))


def _summarise_courses(
    nodes: Sequence[GraphNode], relationships: Sequence[GraphRelationship]
) -> CourseSummary:
    courses = [node for node in nodes if node.kind == "Course"]
    hours = [course.properties["duration_hours"] for course in courses]
    sfc_funded_count = sum(course.properties.get("is_sfc_funded") is True for course in courses)
    difficulty_counts = _count_labels(
        (_get_label(course.properties, "difficulty") for course in courses), DIFFICULTY_ORDER
    )

    skill_ids = {node.id for node in nodes if node.kind == "Skill"}
    course_skill_ids = {
        relationship.end_id
        for relationship in relationships
        if relationship.relationship_type == "TEACHES"
    }

    return CourseSummary(
        len(courses),
        # The median, because one very long course would pull a mean far above a typical course.
        statistics.median(hours) if hours else 0,
        min(hours, default=0),
        max(hours, default=0),
        sfc_funded_count,
        len(skill_ids - course_skill_ids),
        difficulty_counts,
    )
