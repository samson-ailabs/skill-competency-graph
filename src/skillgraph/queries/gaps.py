"""Ranks the gaps between a learner profile and a target role (ADR-0007)."""

import math
import statistics
from collections.abc import Collection, Mapping, Sequence, Set
from typing import NamedTuple

from skillgraph.domain import Prerequisite, RoleDemand, RoleRequirement, Skill
from skillgraph.queries.tuning import GAP_FACTOR_WEIGHTS, GAP_SCORE_DECIMALS, GapFactor


class FactorScore(NamedTuple):
    """One factor of a gap's score: its value from the graph and its share of the score."""

    factor: GapFactor
    value: float
    contribution: float


class Gap(NamedTuple):
    """A gap with its score, the factors behind the score, and its missing prerequisites."""

    skill_id: str
    score: float
    factors: tuple[FactorScore, ...]
    missing_prerequisite_ids: tuple[str, ...]


class GapAnalysis(NamedTuple):
    """The gaps from the highest score down, and the factors that cannot tell them apart."""

    gaps: list[Gap]
    factors_without_signal: list[GapFactor]


def rank_gaps(
    learner_skill_ids: Collection[str],
    requirements: Sequence[RoleRequirement],
    prerequisites: Sequence[Prerequisite],
    skills: Sequence[Skill],
    role_demand: RoleDemand,
) -> GapAnalysis:
    """Returns the gaps of the learner for the role, ranked by an equal-weight score.

    Args:
        learner_skill_ids: The skills that the learner has.
        requirements: The requirements of the target role.
        prerequisites: The prerequisites on every chain that leads to a required skill.
        skills: Every skill that the requirements name.
        role_demand: The roles that require each skill that the requirements name.
    """
    gap_ids = [
        requirement.skill_id
        for requirement in requirements
        if requirement.skill_id not in learner_skill_ids
    ]
    skills_by_id = {skill.id: skill for skill in skills}
    hard_prerequisites = _find_hard_prerequisites(prerequisites, learner_skill_ids)

    factor_values: dict[GapFactor, dict[str, float] | None] = {
        "unlocked_gaps": _count_unlocked_gaps(gap_ids, hard_prerequisites),
        "role_specificity": _find_role_specificities(gap_ids, role_demand),
        "skill_relatedness": _find_skill_relatedness(gap_ids, requirements, role_demand),
        "sdfe_priority": _find_sdfe_priorities(gap_ids, skills_by_id),
    }
    # A factor without data, or with one value for every gap, cannot rank the gaps.
    signal_values = {
        factor: values
        for factor, values in factor_values.items()
        if values is not None and len(set(values.values())) > 1
    }
    factors_without_signal = sorted(set(factor_values) - set(signal_values))
    contributions = _find_contributions(signal_values)

    gaps = []
    for gap_id in gap_ids:
        factors = tuple(
            FactorScore(factor, values[gap_id], contributions[factor][gap_id])
            for factor, values in signal_values.items()
        )
        missing_prerequisite_ids = tuple(sorted(hard_prerequisites.get(gap_id, [])))
        score = sum(factor.contribution for factor in factors)
        gaps.append(Gap(gap_id, score, factors, missing_prerequisite_ids))

    gaps.sort(key=lambda gap: _build_rank_key(gap, skills_by_id[gap.skill_id]))
    return GapAnalysis(gaps, factors_without_signal)


def _find_hard_prerequisites(
    prerequisites: Sequence[Prerequisite], learner_skill_ids: Collection[str]
) -> dict[str, list[str]]:
    hard_prerequisites: dict[str, list[str]] = {}
    for edge in prerequisites:
        if edge.strength == "hard" and edge.prerequisite_id not in learner_skill_ids:
            hard_prerequisites.setdefault(edge.skill_id, []).append(edge.prerequisite_id)

    return hard_prerequisites


def _count_unlocked_gaps(
    gap_ids: Sequence[str], hard_prerequisites: Mapping[str, list[str]]
) -> dict[str, float]:
    gap_id_set = set(gap_ids)
    unlocked_counts = dict.fromkeys(gap_ids, 0.0)
    for gap_id in gap_ids:
        prerequisite_ids: set[str] = set()
        to_visit = list(hard_prerequisites.get(gap_id, []))
        while to_visit:
            skill_id = to_visit.pop()
            if skill_id in prerequisite_ids:
                continue

            prerequisite_ids.add(skill_id)
            to_visit += hard_prerequisites.get(skill_id, [])

        for prerequisite_id in prerequisite_ids & gap_id_set:
            unlocked_counts[prerequisite_id] += 1

    return unlocked_counts


def _find_role_specificities(gap_ids: Sequence[str], role_demand: RoleDemand) -> dict[str, float]:
    # The inverse document frequency of the skill over the roles.
    return {
        gap_id: math.log(role_demand.total_roles / len(role_demand.role_ids_by_skill[gap_id]))
        for gap_id in gap_ids
    }


def _find_skill_relatedness(
    gap_ids: Sequence[str], requirements: Sequence[RoleRequirement], role_demand: RoleDemand
) -> dict[str, float]:
    # The mean Jaccard overlap of the other roles that need the gap and each other skill.
    if not gap_ids:
        return {}

    target_role_id = requirements[0].role_id
    relatedness = {}
    for gap_id in gap_ids:
        gap_role_ids = role_demand.role_ids_by_skill[gap_id] - {target_role_id}
        overlaps = [
            _find_jaccard(
                gap_role_ids,
                role_demand.role_ids_by_skill[requirement.skill_id] - {target_role_id},
            )
            for requirement in requirements
            if requirement.skill_id != gap_id
        ]
        relatedness[gap_id] = statistics.fmean(overlaps) if overlaps else 0.0

    return relatedness


def _find_jaccard(first: Set[str], second: Set[str]) -> float:
    union_ids = first | second
    if not union_ids:
        return 0.0

    return len(first & second) / len(union_ids)


def _find_sdfe_priorities(
    gap_ids: Sequence[str], skills_by_id: Mapping[str, Skill]
) -> dict[str, float] | None:
    priorities = {gap_id: skills_by_id[gap_id].is_sdfe_priority for gap_id in gap_ids}
    if None in priorities.values():
        return None

    return {gap_id: 1.0 if priority else 0.0 for gap_id, priority in priorities.items()}


def _find_contributions(
    signal_values: Mapping[GapFactor, Mapping[str, float]],
) -> dict[GapFactor, dict[str, float]]:
    total_weight = sum(GAP_FACTOR_WEIGHTS[factor] for factor in signal_values)

    contributions = {}
    for factor, values in signal_values.items():
        smallest_value = min(values.values())
        value_range = max(values.values()) - smallest_value
        share = GAP_FACTOR_WEIGHTS[factor] / total_weight
        contributions[factor] = {
            gap_id: share * (value - smallest_value) / value_range
            for gap_id, value in values.items()
        }

    return contributions


def _build_rank_key(gap: Gap, skill: Skill) -> tuple[float, int, str, str]:
    return (-round(gap.score, GAP_SCORE_DECIMALS), skill.difficulty_rank, skill.name, skill.id)
