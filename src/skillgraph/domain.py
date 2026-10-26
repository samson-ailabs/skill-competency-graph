"""Canonical domain model of the skill graph, independent of any source format (ADR-0002)."""

from collections import Counter
from collections.abc import Hashable, Iterable, Set
from typing import Annotated, Literal, NamedTuple, Self, get_args

from pydantic import BaseModel, ConfigDict, Field, model_validator

# Value sets: the sample's README plus the values its data uses.
Economy = Literal["Digital", "Care", "Green"]
# The order of each ranked value set is its rank, from lowest to highest.
Difficulty = Literal["Foundation", "Intermediate", "Advanced"]
DIFFICULTY_ORDER: tuple[Difficulty, ...] = get_args(Difficulty)
Transferability = Literal["Low", "Medium", "High"]
TRANSFERABILITY_ORDER: tuple[Transferability, ...] = get_args(Transferability)
Seniority = Literal["Junior", "Mid", "Mid-Senior", "Senior"]
PrerequisiteStrength = Literal["hard", "soft"]
# The Skills Framework scales: 1 to 6 for technical skills, words for critical core skills.
CoreSkillLevel = Literal["Basic", "Intermediate", "Advanced"]
CORE_SKILL_LEVEL_ORDER: tuple[CoreSkillLevel, ...] = get_args(CoreSkillLevel)
ProficiencyLevel = Annotated[int, Field(ge=1, le=6)] | CoreSkillLevel
# The kinds of entity that a learner names in a question.
EntityKind = Literal["role", "skill"]


class _Record(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Sector(_Record):
    """An industry sector, such as Infocomm Technology."""

    id: str
    name: str
    economy: Economy | None = None
    description: str | None = None


class Track(_Record):
    """A group of related roles and skills inside a sector."""

    id: str
    name: str
    sector_id: str
    description: str | None = None


class Skill(_Record):
    """One competency."""

    id: str
    name: str
    difficulty: Difficulty | None = None
    economy: Economy | None = None
    transferability: Transferability | None = None
    is_sdfe_priority: bool | None = None

    @property
    def difficulty_rank(self) -> int:
        """The rank of the difficulty from the easiest; a skill without one ranks last."""
        if self.difficulty is None:
            return len(DIFFICULTY_ORDER)

        return DIFFICULTY_ORDER.index(self.difficulty)

    @property
    def transferability_rank(self) -> int:
        """The rank of the transferability label from the lowest; a skill without one is -1."""
        if self.transferability is None:
            return -1

        return TRANSFERABILITY_ORDER.index(self.transferability)


class Role(_Record):
    """A job role in a sector, and in one of its tracks when the source says which."""

    id: str
    name: str
    sector_id: str
    track_id: str | None = None
    seniority: Seniority | None = None
    economy: Economy | None = None


class Course(_Record):
    """A training course."""

    id: str
    name: str
    provider: str
    duration_hours: int = Field(gt=0)
    difficulty: Difficulty | None = None
    is_sfc_funded: bool | None = None


class TrackSkill(_Record):
    """A track contains a skill, as the sample states; the framework links skills to sectors."""

    track_id: str
    skill_id: str


class RoleRequirement(_Record):
    """A role requires a skill, at a proficiency level when the source gives one."""

    role_id: str
    skill_id: str
    proficiency_level: ProficiencyLevel | None = None


class Prerequisite(_Record):
    """A skill comes before another skill; `note` keeps the source's wording, if any."""

    prerequisite_id: str
    skill_id: str
    strength: PrerequisiteStrength = "hard"
    note: str | None = None


class CourseSkill(_Record):
    """A course teaches a skill."""

    course_id: str
    skill_id: str


class RoleDemand(NamedTuple):
    """The roles of the graph that require each skill, and how many roles the graph has."""

    role_ids_by_skill: dict[str, frozenset[str]]
    total_roles: int


class EconomyEvidence(NamedTuple):
    """The graph facts that tie skills of one economy to another economy."""

    source_skills: list[Skill]
    target_role_count: int
    target_role_ids_by_skill: dict[str, frozenset[str]]
    target_track_ids_by_skill: dict[str, frozenset[str]]
    target_skill_ids_by_skill: dict[str, frozenset[str]]


class CourseOffer(NamedTuple):
    """A course with every skill that it teaches."""

    course: Course
    skill_ids: frozenset[str]


class LearnerProfile(_Record):
    """A learner's current skills and target role."""

    id: str
    name: str
    skill_ids: tuple[str, ...]
    target_role_id: str


class SkillGraph(_Record):
    """All entities and relations of the graph, with every ID checked."""

    sectors: tuple[Sector, ...]
    tracks: tuple[Track, ...]
    skills: tuple[Skill, ...]
    roles: tuple[Role, ...]
    courses: tuple[Course, ...]
    track_skills: tuple[TrackSkill, ...]
    role_requirements: tuple[RoleRequirement, ...]
    prerequisites: tuple[Prerequisite, ...]
    course_skills: tuple[CourseSkill, ...]

    @model_validator(mode="after")
    def _check_consistency(self) -> Self:
        for entities in (self.sectors, self.tracks, self.skills, self.roles, self.courses):
            _require_unique("ID", (entity.id for entity in entities))

        self._check_entity_references()
        self._check_relation_references()
        self._check_relation_duplicates()
        return self

    def _check_entity_references(self) -> None:
        sector_ids = {sector.id for sector in self.sectors}
        track_sectors = {track.id: track.sector_id for track in self.tracks}

        _require_known("track sector", (track.sector_id for track in self.tracks), sector_ids)
        _require_known("role sector", (role.sector_id for role in self.roles), sector_ids)
        role_track_ids = (role.track_id for role in self.roles if role.track_id is not None)
        _require_known("role track", role_track_ids, track_sectors.keys())

        for role in self.roles:
            if role.track_id is not None and track_sectors[role.track_id] != role.sector_id:
                raise ValueError(f"role {role.id} has track {role.track_id} of another sector")

    def _check_relation_references(self) -> None:
        track_ids = {track.id for track in self.tracks}
        skill_ids = {skill.id for skill in self.skills}
        role_ids = {role.id for role in self.roles}
        course_ids = {course.id for course in self.courses}

        _require_known(
            "track_skills track", (link.track_id for link in self.track_skills), track_ids
        )
        _require_known(
            "track_skills skill", (link.skill_id for link in self.track_skills), skill_ids
        )
        _require_known(
            "role_requirements role",
            (requirement.role_id for requirement in self.role_requirements),
            role_ids,
        )
        _require_known(
            "role_requirements skill",
            (requirement.skill_id for requirement in self.role_requirements),
            skill_ids,
        )
        _require_known(
            "prerequisites prerequisite",
            (edge.prerequisite_id for edge in self.prerequisites),
            skill_ids,
        )
        _require_known(
            "prerequisites skill", (edge.skill_id for edge in self.prerequisites), skill_ids
        )
        _require_known(
            "course_skills course", (link.course_id for link in self.course_skills), course_ids
        )
        _require_known(
            "course_skills skill", (link.skill_id for link in self.course_skills), skill_ids
        )

    def _check_relation_duplicates(self) -> None:
        _require_unique(
            "track_skills pair", ((link.track_id, link.skill_id) for link in self.track_skills)
        )
        _require_unique(
            "role_requirements pair",
            ((requirement.role_id, requirement.skill_id) for requirement in self.role_requirements),
        )
        _require_unique(
            "prerequisites pair",
            ((edge.prerequisite_id, edge.skill_id) for edge in self.prerequisites),
        )
        _require_unique(
            "course_skills pair", ((link.course_id, link.skill_id) for link in self.course_skills)
        )

        self_loops = sorted(
            edge.skill_id for edge in self.prerequisites if edge.prerequisite_id == edge.skill_id
        )
        if self_loops:
            raise ValueError(f"skills are their own prerequisite: {self_loops}")


def check_learner_profile(profile: LearnerProfile, graph: SkillGraph) -> None:
    """Raises ValueError when the profile refers to a skill or role that the graph lacks."""
    _require_known(f"{profile.id} skill", profile.skill_ids, {skill.id for skill in graph.skills})
    _require_known(
        f"{profile.id} target role", [profile.target_role_id], {role.id for role in graph.roles}
    )


def _require_unique(kind: str, keys: Iterable[Hashable]) -> None:
    duplicates = sorted(str(key) for key, count in Counter(keys).items() if count > 1)
    if duplicates:
        raise ValueError(f"duplicate {kind}s: {duplicates}")


def _require_known(relation: str, ids: Iterable[str], known: Set[str]) -> None:
    unknown = sorted(set(ids) - known)
    if unknown:
        raise ValueError(f"{relation} refers to unknown IDs: {unknown}")
