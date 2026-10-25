"""Reads parts of the skill graph from Neo4j into domain records (ADR-0004)."""

from neo4j import Driver

from skillgraph.domain import Course, Prerequisite, RoleRequirement, Skill


def fetch_role_requirements(driver: Driver, role_id: str) -> list[RoleRequirement]:
    """Returns the skills that the role requires.

    Raises:
        LookupError: The graph has no role with this ID.
    """
    records, _, _ = driver.execute_query(
        """
        MATCH (role:Role {id: $role_id})
        OPTIONAL MATCH (skill:Skill)-[requirement:REQUIRED_BY]->(role)
        RETURN role.id AS role_id, skill.id AS skill_id,
               requirement.proficiency_level AS proficiency_level
        """,
        role_id=role_id,
    )
    # The OPTIONAL MATCH gives one row with no skill for a known role without requirements.
    if not records:
        raise LookupError(f"unknown role ID: {role_id}")

    return [
        RoleRequirement.model_validate(record.data())
        for record in records
        if record["skill_id"] is not None
    ]


def fetch_skills(driver: Driver, skill_ids: list[str]) -> list[Skill]:
    """Returns the skills with these IDs.

    Raises:
        LookupError: The graph lacks some of the IDs.
    """
    records, _, _ = driver.execute_query(
        """
        MATCH (skill:Skill)
        WHERE skill.id IN $skill_ids
        RETURN properties(skill) AS skill
        """,
        skill_ids=skill_ids,
    )
    skills = [Skill.model_validate(record["skill"]) for record in records]

    unknown_ids = sorted(set(skill_ids) - {skill.id for skill in skills})
    if unknown_ids:
        raise LookupError(f"unknown skill IDs: {unknown_ids}")
    return skills


def fetch_prerequisites(driver: Driver, skill_ids: list[str]) -> list[Prerequisite]:
    """Returns every prerequisite on a chain that leads to one of the skills."""
    records, _, _ = driver.execute_query(
        """
        MATCH (next:Skill)-[:PREREQUISITE_OF*0..]->(skill:Skill)
        WHERE skill.id IN $skill_ids
        WITH DISTINCT next
        MATCH (prerequisite:Skill)-[edge:PREREQUISITE_OF]->(next)
        RETURN prerequisite.id AS prerequisite_id, next.id AS skill_id, edge.note AS note
        """,
        skill_ids=skill_ids,
    )
    return [Prerequisite.model_validate(record.data()) for record in records]


def fetch_courses(driver: Driver, skill_ids: list[str]) -> list[tuple[Course, frozenset[str]]]:
    """Returns each course that teaches one of the skills, with every skill that it teaches."""
    records, _, _ = driver.execute_query(
        """
        MATCH (course:Course)-[:TEACHES]->(skill:Skill)
        WHERE skill.id IN $skill_ids
        WITH DISTINCT course
        MATCH (course)-[:TEACHES]->(course_skill:Skill)
        RETURN properties(course) AS course, collect(course_skill.id) AS skill_ids
        """,
        skill_ids=skill_ids,
    )
    return [
        (Course.model_validate(record["course"]), frozenset(record["skill_ids"]))
        for record in records
    ]
