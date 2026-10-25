"""Data audit of a skill graph: counts, completeness, coverage gaps and links across economies.

Run `make audit` to print the report for the provided dataset.
"""

import sys
from collections import Counter
from collections.abc import Sequence
from graphlib import CycleError, TopologicalSorter
from pathlib import Path

from skillgraph.domain import (
    DIFFICULTY_ORDER,
    Economy,
    Prerequisite,
    Role,
    Skill,
    SkillGraph,
    Track,
)
from skillgraph.sources.skillsfuture_json import build_graph, load_file


def count_records(graph: SkillGraph) -> dict[str, int]:
    """Returns the number of records of each entity and relation type."""
    return {name: len(records) for name, records in graph}


def count_absent_attributes(graph: SkillGraph) -> dict[str, tuple[int, int]]:
    """Returns (absent, total) for each optional attribute, keyed as `records.attribute`."""
    absences = {}

    for name, records in graph:
        if not records:
            continue

        fields = type(records[0]).model_fields
        optional_names = [
            field_name for field_name, field in fields.items() if not field.is_required()
        ]

        for field_name in optional_names:
            count = sum(1 for record in records if getattr(record, field_name) is None)
            absences[f"{name}.{field_name}"] = (count, len(records))

    return absences


def find_roles_without_requirements(graph: SkillGraph) -> list[Role]:
    """Returns the roles that require no skill."""
    requirement_role_ids = {requirement.role_id for requirement in graph.role_requirements}
    return [role for role in graph.roles if role.id not in requirement_role_ids]


def find_skills_without_track(graph: SkillGraph) -> list[Skill]:
    """Returns the skills that no track contains."""
    track_skill_ids = {link.skill_id for link in graph.track_skills}
    return [skill for skill in graph.skills if skill.id not in track_skill_ids]


def find_skills_without_role(graph: SkillGraph) -> list[Skill]:
    """Returns the skills that no role requires."""
    requirement_skill_ids = {requirement.skill_id for requirement in graph.role_requirements}
    return [skill for skill in graph.skills if skill.id not in requirement_skill_ids]


def find_skills_without_course(graph: SkillGraph) -> list[Skill]:
    """Returns the skills that no course teaches."""
    course_skill_ids = {link.skill_id for link in graph.course_skills}
    return [skill for skill in graph.skills if skill.id not in course_skill_ids]


def find_prerequisite_cycle(graph: SkillGraph) -> list[str] | None:
    """Returns the skill IDs of one prerequisite cycle, or None when there is no cycle."""
    sorter: TopologicalSorter[str] = TopologicalSorter()

    for edge in graph.prerequisites:
        sorter.add(edge.skill_id, edge.prerequisite_id)

    try:
        sorter.prepare()
    except CycleError as error:
        return list(error.args[1])
    return None


def find_soft_prerequisites(graph: SkillGraph) -> list[Prerequisite]:
    """Returns the prerequisites that only help and do not have to come first."""
    return [edge for edge in graph.prerequisites if edge.strength == "soft"]


def find_difficulty_inversions(graph: SkillGraph) -> list[tuple[Skill, Skill]]:
    """Returns the (prerequisite, skill) pairs where the prerequisite is the harder skill."""
    skills = _skills_by_id(graph)
    inversions = []

    for edge in graph.prerequisites:
        before = skills[edge.prerequisite_id]
        after = skills[edge.skill_id]
        if before.difficulty is None or after.difficulty is None:
            continue
        if DIFFICULTY_ORDER.index(before.difficulty) > DIFFICULTY_ORDER.index(after.difficulty):
            inversions.append((before, after))

    return inversions


def find_prerequisites_outside_role(graph: SkillGraph) -> list[tuple[Role, list[Skill]]]:
    """Returns each role with the hard prerequisites of its skills that the role does not list."""
    skills = _skills_by_id(graph)
    prerequisites_by_skill: dict[str, set[str]] = {}
    for edge in graph.prerequisites:
        if edge.strength == "hard":
            prerequisites_by_skill.setdefault(edge.skill_id, set()).add(edge.prerequisite_id)

    findings = []
    for role in graph.roles:
        role_skill_ids = {
            requirement.skill_id
            for requirement in graph.role_requirements
            if requirement.role_id == role.id
        }
        all_prerequisite_ids = _all_prerequisites(role_skill_ids, prerequisites_by_skill)
        outside_ids = all_prerequisite_ids - role_skill_ids
        if outside_ids:
            findings.append((role, [skills[skill_id] for skill_id in sorted(outside_ids)]))

    return findings


def count_requirement_economies(graph: SkillGraph) -> Counter[tuple[Economy, Economy]]:
    """Returns how many role requirements link each (skill economy, role economy) pair."""
    pairs: Counter[tuple[Economy, Economy]] = Counter()

    for skill, role in _requirement_pairs(graph):
        if skill.economy is not None and role.economy is not None:
            pairs[skill.economy, role.economy] += 1
    return pairs


def find_cross_economy_requirements(graph: SkillGraph) -> list[tuple[Skill, Role]]:
    """Returns the (skill, role) pairs where a role requires a skill of another economy."""
    return [
        (skill, role)
        for skill, role in _requirement_pairs(graph)
        if _is_cross_economy(skill.economy, role.economy)
    ]


def find_cross_economy_track_skills(graph: SkillGraph) -> list[tuple[Track, Skill]]:
    """Returns the (track, skill) pairs where a track's sector has another economy."""
    skills = _skills_by_id(graph)
    tracks = {track.id: track for track in graph.tracks}
    sector_economies = {sector.id: sector.economy for sector in graph.sectors}
    pairs = []

    for link in graph.track_skills:
        track = tracks[link.track_id]
        skill = skills[link.skill_id]
        if _is_cross_economy(sector_economies[track.sector_id], skill.economy):
            pairs.append((track, skill))

    return pairs


def find_cross_economy_prerequisites(graph: SkillGraph) -> list[tuple[Skill, Skill]]:
    """Returns the (prerequisite, skill) pairs whose skills belong to different economies."""
    skills = _skills_by_id(graph)
    pairs = [(skills[edge.prerequisite_id], skills[edge.skill_id]) for edge in graph.prerequisites]
    return [
        (before, after)
        for before, after in pairs
        if _is_cross_economy(before.economy, after.economy)
    ]


def render_report(graph: SkillGraph) -> str:
    """Returns the audit report as Markdown."""
    sections = [
        _render_counts(graph),
        _render_completeness(graph),
        _render_coverage(graph),
        _render_prerequisites(graph),
        _render_economy_links(graph),
    ]
    return "\n\n".join(sections)


def main() -> None:
    """Prints the audit report for the dataset file named on the command line."""
    graph = build_graph(load_file(Path(sys.argv[1])))
    print(render_report(graph))  # noqa: T201 -- the report is the command's output


def _render_counts(graph: SkillGraph) -> str:
    lines = ["## Counts", ""]
    lines += [f"- {name}: {count}" for name, count in count_records(graph).items()]
    return "\n".join(lines)


def _render_completeness(graph: SkillGraph) -> str:
    lines = ["## Missing optional attributes", ""]
    for key, (absent, total) in count_absent_attributes(graph).items():
        lines.append(f"- {key}: {absent} of {total}")
    return "\n".join(lines)


def _render_coverage(graph: SkillGraph) -> str:
    lines = [
        "## Coverage gaps",
        "",
        f"- Roles that require no skill {_names(find_roles_without_requirements(graph))}",
        f"- Skills that no track contains {_names(find_skills_without_track(graph))}",
        f"- Skills that no role requires {_names(find_skills_without_role(graph))}",
        f"- Skills that no course teaches {_names(find_skills_without_course(graph))}",
    ]
    return "\n".join(lines)


def _render_prerequisites(graph: SkillGraph) -> str:
    cycle = find_prerequisite_cycle(graph)
    lines = ["## Prerequisites", "", f"- Cycle: {' -> '.join(cycle) if cycle else 'none'}"]

    lines.append("- Soft prerequisites:")
    skills = _skills_by_id(graph)
    for edge in find_soft_prerequisites(graph):
        prerequisite_name = skills[edge.prerequisite_id].name
        skill_name = skills[edge.skill_id].name
        lines.append(f"  - {prerequisite_name} before {skill_name}: {edge.note or 'no note'}")

    lines.append("- Prerequisites that are harder than the skill that follows:")
    for before, after in find_difficulty_inversions(graph):
        lines.append(
            f"  - {before.name} ({before.difficulty}) before {after.name} ({after.difficulty})"
        )

    lines.append("- Skills that a role's skills need first but the role does not list:")
    for role, outside_skills in find_prerequisites_outside_role(graph):
        lines.append(f"  - {role.name}: {', '.join(skill.name for skill in outside_skills)}")

    return "\n".join(lines)


def _render_economy_links(graph: SkillGraph) -> str:
    lines = [
        "## Links across economies",
        "",
        "Role requirements (skill economy -> role economy):",
        "",
    ]
    for (skill_economy, role_economy), count in sorted(count_requirement_economies(graph).items()):
        lines.append(f"- {skill_economy} -> {role_economy}: {count}")

    lines += ["", "Roles that require a skill of another economy:", ""]
    for skill, role in find_cross_economy_requirements(graph):
        lines.append(f"- {role.name} ({role.economy}) requires {skill.name} ({skill.economy})")

    lines += ["", "Tracks that contain a skill of another economy:", ""]
    for track, skill in find_cross_economy_track_skills(graph):
        lines.append(f"- {track.name} contains {skill.name} ({skill.economy})")

    lines += ["", "Prerequisites that cross economies:", ""]
    for before, after in find_cross_economy_prerequisites(graph):
        lines.append(f"- {before.name} ({before.economy}) before {after.name} ({after.economy})")

    return "\n".join(lines)


def _skills_by_id(graph: SkillGraph) -> dict[str, Skill]:
    return {skill.id: skill for skill in graph.skills}


def _requirement_pairs(graph: SkillGraph) -> list[tuple[Skill, Role]]:
    skills = _skills_by_id(graph)
    roles = {role.id: role for role in graph.roles}
    return [
        (skills[requirement.skill_id], roles[requirement.role_id])
        for requirement in graph.role_requirements
    ]


def _all_prerequisites(
    skill_ids: set[str], prerequisites_by_skill: dict[str, set[str]]
) -> set[str]:
    prerequisite_ids: set[str] = set()
    to_visit = list(skill_ids)

    while to_visit:
        skill_id = to_visit.pop()
        for prerequisite_id in prerequisites_by_skill.get(skill_id, set()):
            if prerequisite_id not in prerequisite_ids:
                prerequisite_ids.add(prerequisite_id)
                to_visit.append(prerequisite_id)

    return prerequisite_ids


def _is_cross_economy(first: Economy | None, second: Economy | None) -> bool:
    return first is not None and second is not None and first != second


def _names(records: Sequence[Skill | Role]) -> str:
    names = ", ".join(record.name for record in records)
    if not names:
        names = "none"
    return f"({len(records)}): {names}"


if __name__ == "__main__":
    main()
