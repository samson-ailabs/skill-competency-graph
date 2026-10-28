"""Reads the skill graph from Neo4j, as domain records or as plain nodes (ADR-0004)."""

from collections import Counter
from collections.abc import Collection
from typing import Any, LiteralString, NamedTuple

from neo4j import Driver

from skillgraph.domain import (
    Course,
    CourseOffer,
    Economy,
    EconomyEvidence,
    EntityKind,
    Prerequisite,
    RoleDemand,
    RoleRequirement,
    Skill,
)


class GraphNode(NamedTuple):
    """A node of the stored graph; its kind is its Neo4j label, such as "Skill"."""

    kind: str
    id: str
    name: str
    properties: dict[str, Any]


class GraphRelationship(NamedTuple):
    """A relationship of the stored graph, from its start node to its end node."""

    relationship_type: str
    start_id: str
    end_id: str
    properties: dict[str, Any]


def fetch_graph_elements(
    driver: Driver,
) -> tuple[list[GraphNode], list[GraphRelationship]]:
    """Returns every node and relationship of the graph, whatever their labels and types."""
    node_records, _, _ = driver.execute_query(
        """
        MATCH (node)
        RETURN labels(node)[0] AS kind, node.id AS id, node.name AS name,
               properties(node) AS properties
        ORDER BY id
        """
    )
    relationship_records, _, _ = driver.execute_query(
        """
        MATCH (start)-[relationship]->(end)
        RETURN type(relationship) AS relationship_type, start.id AS start_id,
               end.id AS end_id, properties(relationship) AS properties
        ORDER BY relationship_type, start_id, end_id
        """
    )

    nodes = []
    for record in node_records:
        # The ID and the name have fields of their own.
        properties = {
            key: value for key, value in record["properties"].items() if key not in {"id", "name"}
        }
        nodes.append(GraphNode(record["kind"], record["id"], record["name"], properties))

    relationships = [GraphRelationship(**record.data()) for record in relationship_records]
    return nodes, relationships


def fetch_role_requirements(driver: Driver, role_id: str) -> list[RoleRequirement]:
    """Returns the skills that the role requires, in the order of their names.

    Raises:
        LookupError: The graph has no role with this ID.
    """
    records, _, _ = driver.execute_query(
        """
        MATCH (role:Role {id: $role_id})
        OPTIONAL MATCH (skill:Skill)-[requirement:REQUIRED_BY]->(role)
        RETURN requirement {.*, role_id: role.id, skill_id: skill.id} AS requirement
        ORDER BY skill.name, skill.id
        """,
        role_id=role_id,
    )
    # The OPTIONAL MATCH gives one empty row for a known role without requirements.
    if not records:
        raise LookupError(f"unknown role ID: {role_id}")

    return [
        RoleRequirement.model_validate(record["requirement"])
        for record in records
        if record["requirement"] is not None
    ]


def fetch_role_demand(driver: Driver, skill_ids: list[str]) -> RoleDemand:
    """Returns the roles that require each skill, and how many roles the graph has.

    Raises:
        LookupError: The graph lacks some of the skill IDs.
    """
    records, _, _ = driver.execute_query(
        """
        MATCH (skill:Skill)
        WHERE skill.id IN $skill_ids
        OPTIONAL MATCH (skill)-[:REQUIRED_BY]->(role:Role)
        RETURN skill.id AS skill_id, collect(role.id) AS role_ids
        """,
        skill_ids=skill_ids,
    )
    total_records, _, _ = driver.execute_query("MATCH (role:Role) RETURN count(role) AS total")

    role_ids_by_skill = {record["skill_id"]: frozenset(record["role_ids"]) for record in records}
    unknown_ids = sorted(set(skill_ids) - role_ids_by_skill.keys())
    if unknown_ids:
        raise LookupError(f"unknown skill IDs: {unknown_ids}")

    return RoleDemand(role_ids_by_skill, total_records[0]["total"])


def fetch_names(driver: Driver, ids: Collection[str]) -> dict[str, str]:
    """Returns the name of each sector, track, skill, role or course with one of the IDs."""
    # One branch per label, so that each lookup uses the label's index.
    records, _, _ = driver.execute_query(
        """
        MATCH (node:Sector) WHERE node.id IN $ids RETURN node.id AS id, node.name AS name
        UNION ALL
        MATCH (node:Track) WHERE node.id IN $ids RETURN node.id AS id, node.name AS name
        UNION ALL
        MATCH (node:Skill) WHERE node.id IN $ids RETURN node.id AS id, node.name AS name
        UNION ALL
        MATCH (node:Role) WHERE node.id IN $ids RETURN node.id AS id, node.name AS name
        UNION ALL
        MATCH (node:Course) WHERE node.id IN $ids RETURN node.id AS id, node.name AS name
        """,
        ids=list(ids),
    )
    return {record["id"]: record["name"] for record in records}


def fetch_entity_names(driver: Driver) -> dict[EntityKind, dict[str, str]]:
    """Returns every role and skill name by kind and ID; a shared role title adds its sector."""
    records, _, _ = driver.execute_query(
        """
        MATCH (role:Role)-[:IN_SECTOR]->(sector:Sector)
        RETURN 'role' AS kind, role.id AS id, role.name AS name, sector.name AS sector
        UNION ALL
        MATCH (skill:Skill)
        RETURN 'skill' AS kind, skill.id AS id, skill.name AS name, null AS sector
        """
    )
    role_title_counts = Counter(record["name"] for record in records if record["kind"] == "role")

    names_by_kind: dict[EntityKind, dict[str, str]] = {"role": {}, "skill": {}}
    for record in records:
        name = record["name"]
        if record["kind"] == "role" and role_title_counts[name] > 1:
            name = f"{name} ({record['sector']})"

        names_by_kind[record["kind"]][record["id"]] = name

    return names_by_kind


def fetch_catalogue_names(driver: Driver) -> frozenset[str]:
    """Returns the name of every role, skill, course and track, as the graph spells it."""
    records, _, _ = driver.execute_query(
        """
        MATCH (node) WHERE node:Role OR node:Skill OR node:Course OR node:Track
        RETURN DISTINCT node.name AS name
        """
    )
    return frozenset(record["name"] for record in records)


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
    # Not `WITH DISTINCT`: the planner drops it after a pruning expand and keeps duplicates.
    records, _, _ = driver.execute_query(
        """
        MATCH (next:Skill)-[:PREREQUISITE_OF*0..]->(skill:Skill)
        WHERE skill.id IN $skill_ids
        WITH collect(DISTINCT next) AS nexts
        UNWIND nexts AS next
        MATCH (prerequisite:Skill)-[edge:PREREQUISITE_OF]->(next)
        RETURN edge {.*, prerequisite_id: prerequisite.id, skill_id: next.id} AS prerequisite
        """,
        skill_ids=skill_ids,
    )
    return [Prerequisite.model_validate(record["prerequisite"]) for record in records]


def fetch_courses(driver: Driver, skill_ids: list[str]) -> list[CourseOffer]:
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
        CourseOffer(Course.model_validate(record["course"]), frozenset(record["skill_ids"]))
        for record in records
    ]


def fetch_economy_evidence(
    driver: Driver, source_economy: Economy, target_economy: Economy
) -> EconomyEvidence:
    """Returns the source economy's skills and the graph facts that tie them to the target.

    Raises:
        ValueError: The two economies are the same, so nothing transfers.
    """
    if source_economy == target_economy:
        raise ValueError(f"source and target are both the {source_economy} economy")

    skill_records, _, _ = driver.execute_query(
        "MATCH (skill:Skill {economy: $source}) RETURN properties(skill) AS skill",
        source=source_economy,
    )
    source_skills = [Skill.model_validate(record["skill"]) for record in skill_records]

    target_role_count = _fetch_role_count(driver, target_economy)

    role_ids_by_skill = _fetch_ids_by_skill(
        driver,
        """
        MATCH (skill:Skill {economy: $source})-[:REQUIRED_BY]->(role:Role)
              -[:IN_SECTOR]->(:Sector {economy: $target})
        RETURN skill.id AS skill_id, collect(role.id) AS ids
        """,
        source_economy,
        target_economy,
    )

    track_ids_by_skill = _fetch_ids_by_skill(
        driver,
        """
        MATCH (:Sector {economy: $target})-[:HAS]->(track:Track)
              -[:CONTAINS]->(skill:Skill {economy: $source})
        RETURN skill.id AS skill_id, collect(track.id) AS ids
        """,
        source_economy,
        target_economy,
    )

    target_skill_ids_by_skill = _fetch_ids_by_skill(
        driver,
        """
        MATCH (skill:Skill {economy: $source})-[:PREREQUISITE_OF]->(next:Skill {economy: $target})
        RETURN skill.id AS skill_id, collect(next.id) AS ids
        """,
        source_economy,
        target_economy,
    )

    return EconomyEvidence(
        source_skills,
        target_role_count,
        role_ids_by_skill,
        track_ids_by_skill,
        target_skill_ids_by_skill,
    )


def _fetch_role_count(driver: Driver, economy: Economy) -> int:
    records, _, _ = driver.execute_query(
        """
        MATCH (role:Role)-[:IN_SECTOR]->(:Sector {economy: $economy})
        RETURN count(role) AS role_count
        """,
        economy=economy,
    )
    return int(records[0]["role_count"])


def _fetch_ids_by_skill(
    driver: Driver, query: LiteralString, source_economy: Economy, target_economy: Economy
) -> dict[str, frozenset[str]]:
    records, _, _ = driver.execute_query(query, source=source_economy, target=target_economy)
    return {record["skill_id"]: frozenset(record["ids"]) for record in records}
