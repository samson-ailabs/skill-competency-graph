"""Measures how often each gap ranking puts a role's own specialist skills in its top five."""

import statistics
import time
from collections import Counter, defaultdict
from collections.abc import Callable, Sequence
from functools import partial

from framework import (
    EXAMPLE_ROLES,
    RoleSkillRow,
    build_trial_graph,
    get_folder,
    get_role_id,
    get_skill_id,
    load_role_skill_rows,
)

from skillgraph.domain import RoleDemand, RoleRequirement, Skill, SkillGraph
from skillgraph.queries.gaps import rank_gaps

# Roles with fewer skills have too few gaps for a top five to mean much.
MIN_SKILL_COUNT = 10
TOP_COUNT = 5

Ranker = Callable[[Sequence[RoleRequirement]], list[str]]
SpecialistCheck = Callable[[str, str], bool]


def main() -> None:
    """Prints the top-five share of each ranking, and the system's top five for a few roles."""
    rows = load_role_skill_rows(get_folder())
    graph = build_trial_graph(rows)
    is_specialist = build_specialist_check(rows)
    requirements_by_role = group_requirements(graph)
    role_demand = build_role_demand(graph)
    role_ids = [
        role_id
        for role_id, requirements in requirements_by_role.items()
        if len(requirements) >= MIN_SKILL_COUNT
    ]

    rankers: dict[str, Ranker] = {
        "skills that most roles require": partial(rank_by_demand, role_demand),
        "role specificity alone": partial(rank_by_specificity, role_demand),
        "the system": partial(rank_by_system, graph.skills, role_demand),
    }

    print(f"roles with {MIN_SKILL_COUNT} or more skills: {len(role_ids)}")
    all_skills_share = find_specialist_share(role_ids, requirements_by_role, is_specialist)
    print(f"share of specialist skills among all skills of a role: {all_skills_share:.2f}")
    print("share of specialist skills in the top five, by ranking:")
    for name, ranker in rankers.items():
        share = find_top_share(role_ids, requirements_by_role, is_specialist, ranker)
        print(f"  {name}: {share:.2f}")

    print_rank_times(list(requirements_by_role.values()), rankers["the system"])

    for name in ("role specificity alone", "the system"):
        print(f"\ntop five by {name}:")
        print_examples(graph, requirements_by_role, rankers[name])


def build_specialist_check(rows: list[RoleSkillRow]) -> SpecialistCheck:
    """Returns a check of whether a skill is a technical skill of a role's own sector."""
    # A skill's home sector is the sector whose roles require it most often, so a skill that
    # many sectors use, such as Stakeholder Management, belongs to one sector only.
    sector_counts: dict[str, Counter[str]] = defaultdict(Counter)
    for row in rows:
        sector_counts[get_skill_id(row)][row.sector] += 1

    # Ties go to the sector name that sorts first, so that a rerun gives the same result.
    home_sectors = {
        skill_id: min(counts, key=lambda sector: (-counts[sector], sector))
        for skill_id, counts in sector_counts.items()
    }
    specialist_pairs = {
        (get_role_id(row), get_skill_id(row))
        for row in rows
        if row.skill_type == "tsc" and home_sectors[get_skill_id(row)] == row.sector
    }

    def is_specialist(role_id: str, skill_id: str) -> bool:
        return (role_id, skill_id) in specialist_pairs

    return is_specialist


def group_requirements(graph: SkillGraph) -> dict[str, list[RoleRequirement]]:
    """Returns the requirements of each role."""
    requirements_by_role: dict[str, list[RoleRequirement]] = defaultdict(list)
    for requirement in graph.role_requirements:
        requirements_by_role[requirement.role_id].append(requirement)

    return requirements_by_role


def build_role_demand(graph: SkillGraph) -> RoleDemand:
    """Returns the roles that require each skill, as the system reads it from Neo4j."""
    role_ids_by_skill: dict[str, set[str]] = defaultdict(set)
    for requirement in graph.role_requirements:
        role_ids_by_skill[requirement.skill_id].add(requirement.role_id)

    return RoleDemand(
        {skill_id: frozenset(role_ids) for skill_id, role_ids in role_ids_by_skill.items()},
        len(graph.roles),
    )


def rank_by_demand(role_demand: RoleDemand, requirements: Sequence[RoleRequirement]) -> list[str]:
    """Returns the role's skills, those that the most roles require first."""
    role_ids_by_skill = role_demand.role_ids_by_skill
    skill_ids = [requirement.skill_id for requirement in requirements]
    return sorted(skill_ids, key=lambda skill_id: (-len(role_ids_by_skill[skill_id]), skill_id))


def rank_by_specificity(
    role_demand: RoleDemand, requirements: Sequence[RoleRequirement]
) -> list[str]:
    """Returns the role's skills, those that the fewest roles require first."""
    role_ids_by_skill = role_demand.role_ids_by_skill
    skill_ids = [requirement.skill_id for requirement in requirements]
    return sorted(skill_ids, key=lambda skill_id: (len(role_ids_by_skill[skill_id]), skill_id))


def rank_by_system(
    skills: Sequence[Skill], role_demand: RoleDemand, requirements: Sequence[RoleRequirement]
) -> list[str]:
    """Returns the role's skills in the system's gap ranking, for a learner with no skills."""
    analysis = rank_gaps([], requirements, [], skills, role_demand)
    return [gap.skill_id for gap in analysis.gaps]


def find_specialist_share(
    role_ids: list[str],
    requirements_by_role: dict[str, list[RoleRequirement]],
    is_specialist: SpecialistCheck,
) -> float:
    """Returns the mean share of specialist skills among all the skills of each role."""
    shares = []
    for role_id in role_ids:
        skill_ids = [requirement.skill_id for requirement in requirements_by_role[role_id]]
        shares.append(
            sum(is_specialist(role_id, skill_id) for skill_id in skill_ids) / len(skill_ids)
        )

    return statistics.fmean(shares)


def find_top_share(
    role_ids: list[str],
    requirements_by_role: dict[str, list[RoleRequirement]],
    is_specialist: SpecialistCheck,
    ranker: Ranker,
) -> float:
    """Returns the mean share of specialist skills in the top five of each role's ranking."""
    shares = []
    for role_id in role_ids:
        top_skill_ids = ranker(requirements_by_role[role_id])[:TOP_COUNT]
        shares.append(
            sum(is_specialist(role_id, skill_id) for skill_id in top_skill_ids) / TOP_COUNT
        )

    return statistics.fmean(shares)


def print_rank_times(requirements_of_roles: list[list[RoleRequirement]], ranker: Ranker) -> None:
    """Prints the median and the longest time of the system's ranking over every role."""
    milliseconds = []
    for requirements in requirements_of_roles:
        start = time.perf_counter()
        ranker(requirements)
        milliseconds.append((time.perf_counter() - start) * 1000)

    median = statistics.median(milliseconds)
    print(f"system ranking of one role: median {median:.1f} ms, longest {max(milliseconds):.1f} ms")


def print_examples(
    graph: SkillGraph, requirements_by_role: dict[str, list[RoleRequirement]], ranker: Ranker
) -> None:
    """Prints the top five of a few roles, because the share alone favours rarely used skills."""
    names = {skill.id: skill.name for skill in graph.skills}
    for role in graph.roles:
        if role.name not in EXAMPLE_ROLES:
            continue

        top_skill_ids = ranker(requirements_by_role[role.id])[:TOP_COUNT]
        print(f"  {role.name}: {'; '.join(names[skill_id] for skill_id in top_skill_ids)}")


if __name__ == "__main__":
    main()
