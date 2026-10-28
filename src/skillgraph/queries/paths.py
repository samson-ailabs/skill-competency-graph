"""Builds a learning path toward a target role (ADR-0005)."""

from collections.abc import Collection, Mapping, Sequence
from graphlib import TopologicalSorter
from typing import Literal, NamedTuple

from skillgraph.domain import (
    CORE_SKILL_LEVEL_ORDER,
    Prerequisite,
    PrerequisiteStrength,
    ProficiencyLevel,
    RoleRequirement,
    Skill,
)

OrderFactor = Literal["difficulty", "level", "name"]


class PathStep(NamedTuple):
    """One skill to learn, and why it is on the path."""

    skill_id: str
    is_gap: bool
    proficiency_level: ProficiencyLevel | None
    needed_for: tuple[str, ...]
    helps_before: tuple[str, ...]


class LearningPath(NamedTuple):
    """The skills to learn in order, and the soft prerequisites that would help."""

    steps: list[PathStep]
    recommendations: list[Prerequisite]
    # The sort keys that the path's data has, in sort order (ADR-0005).
    order_factors: tuple[OrderFactor, ...]


def find_learning_path(
    learner_skill_ids: Collection[str],
    requirements: Sequence[RoleRequirement],
    prerequisites: Sequence[Prerequisite],
    skills: Sequence[Skill],
) -> LearningPath:
    """Returns the learning path toward the role for the learner.

    Args:
        learner_skill_ids: The skills that the learner has.
        requirements: The requirements of the target role.
        prerequisites: The prerequisites on every chain that leads to a required skill.
        skills: Every skill that the requirements and the prerequisites name.

    Raises:
        graphlib.CycleError: The prerequisites form a cycle.
    """
    gap_levels = {
        requirement.skill_id: requirement.proficiency_level
        for requirement in requirements
        if requirement.skill_id not in learner_skill_ids
    }

    path_ids = _find_path_skill_ids(gap_levels.keys(), learner_skill_ids, prerequisites)
    path_prerequisites = [
        edge
        for edge in prerequisites
        if edge.prerequisite_id in path_ids and edge.skill_id in path_ids
    ]
    hard_dependent_ids = _find_dependent_ids(path_prerequisites, "hard")
    soft_dependent_ids = _find_dependent_ids(path_prerequisites, "soft")

    steps = [
        PathStep(
            skill_id,
            is_gap=skill_id in gap_levels,
            proficiency_level=gap_levels.get(skill_id),
            needed_for=hard_dependent_ids.get(skill_id, ()),
            helps_before=soft_dependent_ids.get(skill_id, ()),
        )
        for skill_id in _order_skills(path_ids, path_prerequisites, skills, gap_levels)
    ]

    recommendations = _find_recommendations(path_ids, learner_skill_ids, prerequisites)
    return LearningPath(steps, recommendations, _find_order_factors(steps, skills))


def _find_path_skill_ids(
    gap_ids: Collection[str],
    learner_skill_ids: Collection[str],
    prerequisites: Sequence[Prerequisite],
) -> set[str]:
    hard_prerequisites: dict[str, list[str]] = {}
    for edge in prerequisites:
        if edge.strength == "hard":
            hard_prerequisites.setdefault(edge.skill_id, []).append(edge.prerequisite_id)

    path_ids: set[str] = set()
    to_visit = list(gap_ids)
    while to_visit:
        skill_id = to_visit.pop()
        if skill_id in path_ids or skill_id in learner_skill_ids:
            continue
        path_ids.add(skill_id)
        to_visit += hard_prerequisites.get(skill_id, [])

    return path_ids


def _order_skills(
    path_ids: set[str],
    path_prerequisites: Sequence[Prerequisite],
    skills: Sequence[Skill],
    gap_levels: Mapping[str, ProficiencyLevel | None],
) -> list[str]:
    # Rounds, soft prerequisites and the order inside a round follow ADR-0005.
    sorter: TopologicalSorter[str] = TopologicalSorter({skill_id: set() for skill_id in path_ids})
    for edge in path_prerequisites:
        sorter.add(edge.skill_id, edge.prerequisite_id)
    sorter.prepare()

    sort_keys = {skill.id: _build_sort_key(skill, gap_levels.get(skill.id)) for skill in skills}
    order = []
    while sorter.is_active():
        ready_ids = sorted(sorter.get_ready(), key=lambda skill_id: sort_keys[skill_id])
        order += ready_ids
        sorter.done(*ready_ids)

    return order


def _build_sort_key(
    skill: Skill, level: ProficiencyLevel | None
) -> tuple[int, tuple[int, int], str, str]:
    # Names can repeat, so the ID settles the last ties.
    return (skill.difficulty_rank, _get_level_rank(level), skill.name, skill.id)


def _get_level_rank(level: ProficiencyLevel | None) -> tuple[int, int]:
    if level is None:
        return (2, 0)
    if isinstance(level, int):
        return (0, level)
    return (1, CORE_SKILL_LEVEL_ORDER.index(level))


def _find_dependent_ids(
    path_prerequisites: Sequence[Prerequisite], strength: PrerequisiteStrength
) -> dict[str, tuple[str, ...]]:
    dependent_ids: dict[str, list[str]] = {}
    for edge in path_prerequisites:
        if edge.strength == strength:
            dependent_ids.setdefault(edge.prerequisite_id, []).append(edge.skill_id)

    return {skill_id: tuple(sorted(ids)) for skill_id, ids in dependent_ids.items()}


def _find_recommendations(
    path_ids: set[str], learner_skill_ids: Collection[str], prerequisites: Sequence[Prerequisite]
) -> list[Prerequisite]:
    # Only a soft prerequisite can be missing: a hard one is on the path or held already.
    learner_and_path_ids = path_ids | set(learner_skill_ids)

    recommendations = []
    for edge in prerequisites:
        if edge.skill_id in path_ids and edge.prerequisite_id not in learner_and_path_ids:
            recommendations.append(edge)

    return recommendations


def _find_order_factors(
    steps: Sequence[PathStep], skills: Sequence[Skill]
) -> tuple[OrderFactor, ...]:
    step_ids = {step.skill_id for step in steps}
    factors: list[OrderFactor] = []

    if any(skill.difficulty is not None for skill in skills if skill.id in step_ids):
        factors.append("difficulty")

    if any(step.proficiency_level is not None for step in steps):
        factors.append("level")

    factors.append("name")
    return tuple(factors)
