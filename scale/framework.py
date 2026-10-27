"""Loads the public Skills Framework files, and builds a trial domain graph from them."""

import sys
from collections import defaultdict
from collections.abc import Iterator
from pathlib import Path
from typing import NamedTuple

from python_calamine import CalamineWorkbook

from skillgraph.domain import (
    CORE_SKILL_LEVEL_ORDER,
    ProficiencyLevel,
    Role,
    RoleRequirement,
    Sector,
    Skill,
    SkillGraph,
    Track,
)

FRAMEWORK_FILE = "jobsandskills-skillsfuture-skills-framework-dataset.xlsx"
UNIQUE_SKILLS_FILE = "jobsandskills-skillsfuture-unique-skills-list.xlsx"
MAPPING_FILE = "jobsandskills-skillsfuture-tsc-to-unique-skills-mapping.xlsx"

# The roles whose results the scripts print as examples.
EXAMPLE_ROLES = {"Data Scientist", "Software Engineer", "Nurse Manager"}


class RoleSkillRow(NamedTuple):
    """One row of the framework that links a role to a skill at a level."""

    sector: str
    track: str
    role: str
    skill_title: str
    skill_type: str
    skill_code: str
    level: ProficiencyLevel


def get_folder() -> Path:
    """Returns the folder of the downloaded files, which the command line names."""
    if len(sys.argv) != 2:  # noqa: PLR2004 -- the script name and the folder
        raise SystemExit(f"usage: uv run python {sys.argv[0]} FOLDER_OF_THE_DOWNLOADED_FILES")

    return Path(sys.argv[1])


def load_sheet(path: Path, sheet: str) -> Iterator[dict[str, object]]:
    """Yields each non-empty row of a sheet as a dict by its header."""
    rows = CalamineWorkbook.from_path(path).get_sheet_by_name(sheet).to_python()
    header = [str(cell).strip() for cell in rows[0]]

    for row in rows[1:]:
        if all(cell == "" for cell in row):
            continue

        yield {
            key: cell.strip() if isinstance(cell, str) else cell
            for key, cell in zip(header, row, strict=False)
        }


def load_role_skill_rows(folder: Path) -> list[RoleSkillRow]:
    """Returns every row of the framework's role-to-skill sheet."""
    rows = []
    for row in load_sheet(folder / FRAMEWORK_FILE, "Job Role_TSC_CCS"):
        rows.append(
            RoleSkillRow(
                sector=str(row["Sector"]),
                track=str(row["Track"]),
                role=str(row["Job Role"]),
                skill_title=str(row["TSC_CCS Title"]),
                skill_type=str(row["TSC_CCS Type"]).lower(),
                skill_code=str(row["TSC_CCS Code"]),
                level=_parse_level(row["Proficiency Level"]),
            )
        )

    return rows


def get_role_id(row: RoleSkillRow) -> str:
    """Returns the generated ID of a row's role; the framework gives roles no IDs."""
    return f"role:{row.sector}/{row.track}/{row.role}"


def get_skill_id(row: RoleSkillRow) -> str:
    """Returns the trial ID of a row's skill: one skill for each title."""
    return f"skill:{row.skill_title}"


def build_trial_graph(rows: list[RoleSkillRow]) -> SkillGraph:
    """Returns the domain graph of the rows, with the highest level of each role and skill."""
    sectors: dict[str, Sector] = {}
    tracks: dict[str, Track] = {}
    roles: dict[str, Role] = {}
    skills: dict[str, Skill] = {}
    levels_by_pair: dict[tuple[str, str], list[ProficiencyLevel]] = defaultdict(list)

    for row in rows:
        sector_id = f"sector:{row.sector}"
        track_id = f"track:{row.sector}/{row.track}"
        role_id = get_role_id(row)
        skill_id = get_skill_id(row)

        sectors[sector_id] = Sector(id=sector_id, name=row.sector)
        tracks[track_id] = Track(id=track_id, name=row.track, sector_id=sector_id)
        roles[role_id] = Role(id=role_id, name=row.role, sector_id=sector_id, track_id=track_id)
        skills[skill_id] = Skill(id=skill_id, name=row.skill_title)
        levels_by_pair[role_id, skill_id].append(row.level)

    requirements = [
        RoleRequirement(role_id=role_id, skill_id=skill_id, proficiency_level=_pick_level(levels))
        for (role_id, skill_id), levels in levels_by_pair.items()
    ]

    return SkillGraph(
        sectors=tuple(sectors.values()),
        tracks=tuple(tracks.values()),
        skills=tuple(skills.values()),
        roles=tuple(roles.values()),
        courses=(),
        track_skills=(),
        role_requirements=tuple(requirements),
        prerequisites=(),
        course_skills=(),
    )


def _parse_level(value: object) -> ProficiencyLevel:
    text = str(value).strip()
    if text.isdigit():
        return int(text)

    for level in CORE_SKILL_LEVEL_ORDER:
        if level.lower() == text.lower():
            return level

    raise ValueError(f"unknown proficiency level: {value!r}")


# The domain holds one level for each role and skill, so the scripts keep the highest one.
def _pick_level(levels: list[ProficiencyLevel]) -> ProficiencyLevel:
    numbers = [level for level in levels if isinstance(level, int)]
    if numbers:
        return max(numbers)

    words = [level for level in levels if isinstance(level, str)]
    return max(words, key=CORE_SKILL_LEVEL_ORDER.index)
