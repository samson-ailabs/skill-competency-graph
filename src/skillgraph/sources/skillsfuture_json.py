"""The curated SkillsFuture JSON file provided with the assignment."""

from pathlib import Path
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

from skillgraph.domain import (
    Course,
    CourseSkill,
    Difficulty,
    Economy,
    LearnerProfile,
    Prerequisite,
    Role,
    RoleRequirement,
    Sector,
    Seniority,
    Skill,
    SkillGraph,
    Track,
    TrackSkill,
    Transferability,
    check_learner_profile,
)

# The file's ID convention: a type prefix and two digits, such as SKL-01.
SectorId = Annotated[str, Field(pattern=r"^SEC-\d{2}$")]
TrackId = Annotated[str, Field(pattern=r"^TRK-\d{2}$")]
SkillId = Annotated[str, Field(pattern=r"^SKL-\d{2}$")]
RoleId = Annotated[str, Field(pattern=r"^ROL-\d{2}$")]
CourseId = Annotated[str, Field(pattern=r"^CRS-\d{2}$")]
ProfileId = Annotated[str, Field(pattern=r"^LP-\d{2}$")]


class _Record(BaseModel):
    # Unknown fields fail, so a change in the file's shape shows up at load time.
    model_config = ConfigDict(frozen=True, extra="forbid")


class SourceSector(_Record):
    """A record of `sectors`."""

    id: SectorId
    name: str
    economy: Economy
    description: str


class SourceTrack(_Record):
    """A record of `skill_tracks`."""

    id: TrackId
    name: str
    sector_id: SectorId
    description: str


class SourceSkill(_Record):
    """A record of `skills`."""

    id: SkillId
    name: str
    track_ids: tuple[TrackId, ...] = Field(min_length=1)
    difficulty: Difficulty
    economy: Economy
    transferability: Transferability
    sdfe_priority: bool


class SourceRole(_Record):
    """A record of `job_roles`."""

    id: RoleId
    name: str
    sector_id: SectorId
    seniority: Seniority
    economy: Economy


class SourceCourse(_Record):
    """A record of `courses`."""

    id: CourseId
    name: str
    provider: str
    duration_hours: int
    skill_ids: tuple[SkillId, ...] = Field(min_length=1)
    difficulty: Difficulty
    sfc_funded: bool


class SourceSectorTrack(_Record):
    """A record of `edges.sector_has_track`."""

    source: SectorId
    target: TrackId


class SourceSkillRole(_Record):
    """A record of `edges.skill_required_by_role`."""

    source: SkillId
    target: RoleId


class SourcePrerequisite(_Record):
    """A record of `edges.skill_prerequisite_of`."""

    source: SkillId
    target: SkillId
    note: str


class SourceEdges(_Record):
    """The `edges` object."""

    sector_has_track: tuple[SourceSectorTrack, ...]
    skill_required_by_role: tuple[SourceSkillRole, ...]
    skill_prerequisite_of: tuple[SourcePrerequisite, ...]


class SourceLearnerProfile(_Record):
    """A record of `sample_learner_profiles`."""

    id: ProfileId
    name: str
    description: str
    current_skills: tuple[SkillId, ...]
    target_role: RoleId
    note: str


class SkillsFutureFile(_Record):
    """The whole file."""

    metadata: dict[str, object]
    sectors: tuple[SourceSector, ...]
    skill_tracks: tuple[SourceTrack, ...]
    skills: tuple[SourceSkill, ...]
    job_roles: tuple[SourceRole, ...]
    courses: tuple[SourceCourse, ...]
    edges: SourceEdges
    sample_learner_profiles: tuple[SourceLearnerProfile, ...]
    sample_queries: tuple[str, ...]


def load_file(path: Path) -> SkillsFutureFile:
    """Returns the file at `path`, checked against the file's shape.

    Raises:
        pydantic.ValidationError: The file does not have the expected shape.
    """
    return SkillsFutureFile.model_validate_json(path.read_bytes())


def build_graph(file: SkillsFutureFile) -> SkillGraph:
    """Returns the domain graph that the file describes.

    Raises:
        pydantic.ValidationError: The data breaks a domain rule, such as an unknown or
            duplicated ID.
        ValueError: A track's sector differs between `skill_tracks` and `sector_has_track`.
    """
    _require_matching_track_sectors(file)

    return SkillGraph(
        sectors=tuple(_build_sector(sector) for sector in file.sectors),
        tracks=tuple(_build_track(track) for track in file.skill_tracks),
        skills=tuple(_build_skill(skill) for skill in file.skills),
        roles=tuple(_build_role(role) for role in file.job_roles),
        courses=tuple(_build_course(course) for course in file.courses),
        track_skills=_build_track_skills(file),
        role_requirements=tuple(
            RoleRequirement(role_id=edge.target, skill_id=edge.source)
            for edge in file.edges.skill_required_by_role
        ),
        prerequisites=tuple(_build_prerequisite(edge) for edge in file.edges.skill_prerequisite_of),
        course_skills=_build_course_skills(file),
    )


def build_learner_profiles(file: SkillsFutureFile, graph: SkillGraph) -> tuple[LearnerProfile, ...]:
    """Returns the sample learner profiles, checked against `graph`.

    Raises:
        ValueError: A profile refers to a skill or role that the graph does not have.
    """
    profiles = tuple(
        LearnerProfile(
            id=profile.id,
            name=profile.name,
            skill_ids=profile.current_skills,
            target_role_id=profile.target_role,
        )
        for profile in file.sample_learner_profiles
    )
    for profile in profiles:
        check_learner_profile(profile, graph)
    return profiles


def _build_sector(sector: SourceSector) -> Sector:
    return Sector(
        id=sector.id, name=sector.name, economy=sector.economy, description=sector.description
    )


def _build_track(track: SourceTrack) -> Track:
    return Track(
        id=track.id, name=track.name, sector_id=track.sector_id, description=track.description
    )


def _build_skill(skill: SourceSkill) -> Skill:
    return Skill(
        id=skill.id,
        name=skill.name,
        difficulty=skill.difficulty,
        economy=skill.economy,
        transferability=skill.transferability,
        is_sdfe_priority=skill.sdfe_priority,
    )


def _build_role(role: SourceRole) -> Role:
    return Role(
        id=role.id,
        name=role.name,
        sector_id=role.sector_id,
        seniority=role.seniority,
        economy=role.economy,
    )


def _build_course(course: SourceCourse) -> Course:
    return Course(
        id=course.id,
        name=course.name,
        provider=course.provider,
        duration_hours=course.duration_hours,
        difficulty=course.difficulty,
        is_sfc_funded=course.sfc_funded,
    )


def _build_track_skills(file: SkillsFutureFile) -> tuple[TrackSkill, ...]:
    track_skills = []
    for skill in file.skills:
        for track_id in skill.track_ids:
            track_skills.append(TrackSkill(track_id=track_id, skill_id=skill.id))
    return tuple(track_skills)


def _build_prerequisite(edge: SourcePrerequisite) -> Prerequisite:
    # The file has no strength field, so the wording of the note decides (ADR-0005).
    strength = "hard" if "prerequisite" in edge.note.lower() else "soft"
    return Prerequisite(
        prerequisite_id=edge.source, skill_id=edge.target, strength=strength, note=edge.note
    )


def _build_course_skills(file: SkillsFutureFile) -> tuple[CourseSkill, ...]:
    course_skills = []
    for course in file.courses:
        for skill_id in course.skill_ids:
            course_skills.append(CourseSkill(course_id=course.id, skill_id=skill_id))
    return tuple(course_skills)


def _require_matching_track_sectors(file: SkillsFutureFile) -> None:
    # The file stores each track's sector twice; the two must agree.
    from_tracks = {(track.sector_id, track.id) for track in file.skill_tracks}
    from_edges = {(edge.source, edge.target) for edge in file.edges.sector_has_track}
    if from_tracks != from_edges:
        mismatches = sorted(from_tracks ^ from_edges)
        raise ValueError(
            f"skill_tracks and sector_has_track disagree on (sector, track): {mismatches}"
        )
