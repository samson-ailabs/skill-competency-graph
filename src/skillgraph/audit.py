"""Data audit of a skill graph: counts, completeness, coverage gaps and links across economies."""

from collections import Counter
from collections.abc import Sequence
from graphlib import CycleError, TopologicalSorter

from pydantic import BaseModel, ConfigDict

from skillgraph.domain import (
    DIFFICULTY_ORDER,
    Economy,
    Role,
    Skill,
    SkillGraph,
    Track,
)


class _FrozenModel(BaseModel):
    model_config = ConfigDict(frozen=True)


class AbsentCount(_FrozenModel):
    """How many records leave an optional attribute out."""

    absent: int
    total: int


class SkillPair(_FrozenModel):
    """A prerequisite and the skill that it comes before."""

    prerequisite: Skill
    skill: Skill


class SoftPrerequisite(SkillPair):
    """A prerequisite that only helps, with the source's note on it."""

    note: str | None


class RoleSkills(_FrozenModel):
    """A role with the hard prerequisites of its skills that it does not list."""

    role: Role
    skills: list[Skill]


class EconomyLink(_FrozenModel):
    """The number of role requirements from the skills of one economy to the roles of another."""

    skill_economy: Economy
    role_economy: Economy
    count: int


class RequirementLink(_FrozenModel):
    """A role and a skill that it requires."""

    role: Role
    skill: Skill


class TrackLink(_FrozenModel):
    """A track and a skill that it contains."""

    track: Track
    skill: Skill


class AuditReport(_FrozenModel):
    """The findings of the audit."""

    counts: dict[str, int]
    absent_attributes: dict[str, AbsentCount]
    roles_without_requirements: list[Role]
    skills_without_track: list[Skill]
    skills_without_role: list[Skill]
    skills_without_course: list[Skill]
    prerequisite_cycle: list[str] | None
    soft_prerequisites: list[SoftPrerequisite]
    difficulty_inversions: list[SkillPair]
    prerequisites_outside_role: list[RoleSkills]
    requirement_economies: list[EconomyLink]
    cross_economy_requirements: list[RequirementLink]
    cross_economy_track_skills: list[TrackLink]
    cross_economy_prerequisites: list[SkillPair]


def count_records(graph: SkillGraph) -> dict[str, int]:
    """Returns the number of records of each entity and relation type."""
    return {name: len(records) for name, records in graph}


def count_absent_attributes(graph: SkillGraph) -> dict[str, AbsentCount]:
    """Returns the absent count for each optional attribute, keyed as `records.attribute`."""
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
            absences[f"{name}.{field_name}"] = AbsentCount(absent=count, total=len(records))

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


def find_soft_prerequisites(graph: SkillGraph) -> list[SoftPrerequisite]:
    """Returns the prerequisites that only help and do not have to come first."""
    skills = _skills_by_id(graph)
    return [
        SoftPrerequisite(
            prerequisite=skills[edge.prerequisite_id], skill=skills[edge.skill_id], note=edge.note
        )
        for edge in graph.prerequisites
        if edge.strength == "soft"
    ]


def find_difficulty_inversions(graph: SkillGraph) -> list[SkillPair]:
    """Returns the prerequisites that are harder than the skill that they come before."""
    skills = _skills_by_id(graph)
    inversions = []

    for edge in graph.prerequisites:
        before = skills[edge.prerequisite_id]
        after = skills[edge.skill_id]
        if before.difficulty is None or after.difficulty is None:
            continue
        if DIFFICULTY_ORDER.index(before.difficulty) > DIFFICULTY_ORDER.index(after.difficulty):
            inversions.append(SkillPair(prerequisite=before, skill=after))

    return inversions


def find_prerequisites_outside_role(graph: SkillGraph) -> list[RoleSkills]:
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
            outside_skills = [skills[skill_id] for skill_id in sorted(outside_ids)]
            findings.append(RoleSkills(role=role, skills=outside_skills))

    return findings


def count_requirement_economies(graph: SkillGraph) -> list[EconomyLink]:
    """Returns how many role requirements link each skill economy to each role economy."""
    pairs: Counter[tuple[Economy, Economy]] = Counter()

    for skill, role in _requirement_pairs(graph):
        if skill.economy is not None and role.economy is not None:
            pairs[skill.economy, role.economy] += 1

    return [
        EconomyLink(skill_economy=skill_economy, role_economy=role_economy, count=count)
        for (skill_economy, role_economy), count in sorted(pairs.items())
    ]


def find_cross_economy_requirements(graph: SkillGraph) -> list[RequirementLink]:
    """Returns the role requirements where a role requires a skill of another economy."""
    return [
        RequirementLink(role=role, skill=skill)
        for skill, role in _requirement_pairs(graph)
        if _is_cross_economy(skill.economy, role.economy)
    ]


def find_cross_economy_track_skills(graph: SkillGraph) -> list[TrackLink]:
    """Returns the track skills where the track's sector has another economy."""
    skills = _skills_by_id(graph)
    tracks = {track.id: track for track in graph.tracks}
    sector_economies = {sector.id: sector.economy for sector in graph.sectors}
    links = []

    for link in graph.track_skills:
        track = tracks[link.track_id]
        skill = skills[link.skill_id]
        if _is_cross_economy(sector_economies[track.sector_id], skill.economy):
            links.append(TrackLink(track=track, skill=skill))

    return links


def find_cross_economy_prerequisites(graph: SkillGraph) -> list[SkillPair]:
    """Returns the prerequisites whose two skills belong to different economies."""
    skills = _skills_by_id(graph)
    pairs = [
        SkillPair(prerequisite=skills[edge.prerequisite_id], skill=skills[edge.skill_id])
        for edge in graph.prerequisites
    ]
    return [
        pair for pair in pairs if _is_cross_economy(pair.prerequisite.economy, pair.skill.economy)
    ]


def build_audit_report(graph: SkillGraph) -> AuditReport:
    """Returns every finding of the audit."""
    return AuditReport(
        counts=count_records(graph),
        absent_attributes=count_absent_attributes(graph),
        roles_without_requirements=find_roles_without_requirements(graph),
        skills_without_track=find_skills_without_track(graph),
        skills_without_role=find_skills_without_role(graph),
        skills_without_course=find_skills_without_course(graph),
        prerequisite_cycle=find_prerequisite_cycle(graph),
        soft_prerequisites=find_soft_prerequisites(graph),
        difficulty_inversions=find_difficulty_inversions(graph),
        prerequisites_outside_role=find_prerequisites_outside_role(graph),
        requirement_economies=count_requirement_economies(graph),
        cross_economy_requirements=find_cross_economy_requirements(graph),
        cross_economy_track_skills=find_cross_economy_track_skills(graph),
        cross_economy_prerequisites=find_cross_economy_prerequisites(graph),
    )


def render_report(report: AuditReport) -> str:
    """Returns the audit report as Markdown."""
    sections = [
        _render_counts(report),
        _render_completeness(report),
        _render_coverage(report),
        _render_prerequisites(report),
        _render_economy_links(report),
    ]
    return "\n\n".join(sections)


def _render_counts(report: AuditReport) -> str:
    lines = ["## Counts", ""]
    lines += [f"- {name}: {count}" for name, count in report.counts.items()]
    return "\n".join(lines)


def _render_completeness(report: AuditReport) -> str:
    lines = ["## Missing optional attributes", ""]
    for key, absence in report.absent_attributes.items():
        lines.append(f"- {key}: {absence.absent} of {absence.total}")
    return "\n".join(lines)


def _render_coverage(report: AuditReport) -> str:
    lines = [
        "## Coverage gaps",
        "",
        f"- Roles that require no skill {_names(report.roles_without_requirements)}",
        f"- Skills that no track contains {_names(report.skills_without_track)}",
        f"- Skills that no role requires {_names(report.skills_without_role)}",
        f"- Skills that no course teaches {_names(report.skills_without_course)}",
    ]
    return "\n".join(lines)


def _render_prerequisites(report: AuditReport) -> str:
    cycle = report.prerequisite_cycle
    lines = ["## Prerequisites", "", f"- Cycle: {' -> '.join(cycle) if cycle else 'none'}"]

    lines.append("- Soft prerequisites:")
    for edge in report.soft_prerequisites:
        note = edge.note or "no note"
        lines.append(f"  - {edge.prerequisite.name} before {edge.skill.name}: {note}")

    lines.append("- Prerequisites that are harder than the skill that follows:")
    for pair in report.difficulty_inversions:
        before, after = pair.prerequisite, pair.skill
        lines.append(
            f"  - {before.name} ({before.difficulty}) before {after.name} ({after.difficulty})"
        )

    lines.append("- Skills that a role's skills need first but the role does not list:")
    for finding in report.prerequisites_outside_role:
        skill_names = ", ".join(skill.name for skill in finding.skills)
        lines.append(f"  - {finding.role.name}: {skill_names}")

    return "\n".join(lines)


def _render_economy_links(report: AuditReport) -> str:
    lines = [
        "## Links across economies",
        "",
        "Role requirements (skill economy -> role economy):",
        "",
    ]
    for link in report.requirement_economies:
        lines.append(f"- {link.skill_economy} -> {link.role_economy}: {link.count}")

    lines += ["", "Roles that require a skill of another economy:", ""]
    for requirement in report.cross_economy_requirements:
        role, skill = requirement.role, requirement.skill
        lines.append(f"- {role.name} ({role.economy}) requires {skill.name} ({skill.economy})")

    lines += ["", "Tracks that contain a skill of another economy:", ""]
    for track_link in report.cross_economy_track_skills:
        skill = track_link.skill
        lines.append(f"- {track_link.track.name} contains {skill.name} ({skill.economy})")

    lines += ["", "Prerequisites that cross economies:", ""]
    for pair in report.cross_economy_prerequisites:
        before, after = pair.prerequisite, pair.skill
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
