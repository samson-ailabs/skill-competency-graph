"""Prints the size of the public Skills Framework and the data issues that a source must handle."""

import statistics
from collections import Counter, defaultdict
from pathlib import Path

from framework import (
    FRAMEWORK_FILE,
    MAPPING_FILE,
    UNIQUE_SKILLS_FILE,
    RoleSkillRow,
    get_folder,
    get_role_id,
    get_skill_id,
    load_role_skill_rows,
    load_sheet,
)


def main() -> None:
    """Prints the counts that the design document cites."""
    folder = get_folder()
    rows = load_role_skill_rows(folder)

    print_sizes(folder, rows)
    print_requirements(rows)
    print_title_conflicts(folder, rows)


def print_sizes(folder: Path, rows: list[RoleSkillRow]) -> None:
    """Prints the number of sectors, roles, role-skill rows and unique skills."""
    descriptions = list(load_sheet(folder / FRAMEWORK_FILE, "Job Role_Description"))
    roles = {(row["Sector"], row["Track"], row["Job Role"]) for row in descriptions}
    sectors = {sector for sector, _, _ in roles}
    unique_skills = list(load_sheet(folder / UNIQUE_SKILLS_FILE, "Unique Skills List"))

    print(f"sectors: {len(sectors)}")
    print(f"roles: {len(roles)}, with skill rows: {len({get_role_id(row) for row in rows})}")
    print(f"role-skill rows: {len(rows)}")
    print(f"skill titles on role-skill rows: {len({get_skill_id(row) for row in rows})}")
    print(f"unique skills: {len(unique_skills)}")


def print_requirements(rows: list[RoleSkillRow]) -> None:
    """Prints the role and skill pairs, those with more than one level, and skills per role."""
    levels_by_pair: dict[tuple[str, str], set[str]] = defaultdict(set)
    for row in rows:
        levels_by_pair[get_role_id(row), get_skill_id(row)].add(str(row.level))

    conflict_count = sum(1 for levels in levels_by_pair.values() if len(levels) > 1)
    print(f"role-skill pairs: {len(levels_by_pair)}, with more than one level: {conflict_count}")

    skill_counts = list(Counter(role_id for role_id, _ in levels_by_pair).values())
    print(f"skills per role: median {statistics.median(skill_counts)}, most {max(skill_counts)}")


def print_title_conflicts(folder: Path, rows: list[RoleSkillRow]) -> None:
    """Prints how many skill titles stand for more than one unique skill."""
    unique_skill_by_code = {
        str(row["skills_framework_skill_code"]): str(row["Unique skill_updated_skill_title"])
        for row in load_sheet(folder / MAPPING_FILE, "data")
    }

    unique_skills_by_title: dict[str, set[str]] = defaultdict(set)
    missing_code_count = 0
    for row in rows:
        unique_skill = unique_skill_by_code.get(row.skill_code)
        if unique_skill is None:
            missing_code_count += 1
            continue

        unique_skills_by_title[get_skill_id(row)].add(unique_skill)

    conflict_count = sum(1 for skills in unique_skills_by_title.values() if len(skills) > 1)
    print(f"skill titles that stand for more than one unique skill: {conflict_count}")
    print(f"role-skill rows whose code the mapping file lacks: {missing_code_count}")


if __name__ == "__main__":
    main()
