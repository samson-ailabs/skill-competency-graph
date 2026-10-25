"""Writes a skill graph into Neo4j, following the schema of ADR-0003."""

import sys
from pathlib import Path
from typing import Any, NamedTuple

from neo4j import Driver, ManagedTransaction
from pydantic import BaseModel

from skillgraph.config import Settings
from skillgraph.db import connect
from skillgraph.domain import SkillGraph
from skillgraph.sources.skillsfuture_json import build_graph, load_file

Row = dict[str, Any]


class NodeBatch(NamedTuple):
    """The nodes of one label, as property maps."""

    label: str
    rows: list[Row]


class RelationshipBatch(NamedTuple):
    """The relationships of one type, as rows of start ID, end ID and properties."""

    type: str
    start_label: str
    end_label: str
    rows: list[Row]


def build_node_batches(graph: SkillGraph) -> list[NodeBatch]:
    """Returns one batch of nodes per label."""
    return [
        NodeBatch("Sector", [_properties(sector) for sector in graph.sectors]),
        NodeBatch("Track", [_properties(track, {"sector_id"}) for track in graph.tracks]),
        NodeBatch("Skill", [_properties(skill) for skill in graph.skills]),
        NodeBatch("Role", [_properties(role, {"sector_id", "track_id"}) for role in graph.roles]),
        NodeBatch("Course", [_properties(course) for course in graph.courses]),
    ]


def build_relationship_batches(graph: SkillGraph) -> list[RelationshipBatch]:
    """Returns one batch per relationship type, each pointing from the subject to the object."""
    sector_tracks = [_link(track.sector_id, track.id) for track in graph.tracks]
    track_skills = [_link(link.track_id, link.skill_id) for link in graph.track_skills]
    requirements = [
        _link(
            requirement.skill_id,
            requirement.role_id,
            _properties(requirement, {"role_id", "skill_id"}),
        )
        for requirement in graph.role_requirements
    ]
    prerequisites = [
        _link(
            edge.prerequisite_id, edge.skill_id, _properties(edge, {"prerequisite_id", "skill_id"})
        )
        for edge in graph.prerequisites
    ]
    course_skills = [_link(link.course_id, link.skill_id) for link in graph.course_skills]
    role_sectors = [_link(role.id, role.sector_id) for role in graph.roles]
    role_tracks = [
        _link(role.id, role.track_id) for role in graph.roles if role.track_id is not None
    ]

    return [
        RelationshipBatch("HAS", "Sector", "Track", sector_tracks),
        RelationshipBatch("CONTAINS", "Track", "Skill", track_skills),
        RelationshipBatch("REQUIRED_BY", "Skill", "Role", requirements),
        RelationshipBatch("PREREQUISITE_OF", "Skill", "Skill", prerequisites),
        RelationshipBatch("TEACHES", "Course", "Skill", course_skills),
        RelationshipBatch("IN_SECTOR", "Role", "Sector", role_sectors),
        RelationshipBatch("IN_TRACK", "Role", "Track", role_tracks),
    ]


def write_graph(driver: Driver, graph: SkillGraph) -> None:
    """Makes the database hold exactly this graph: it merges every record and deletes the rest.

    Only the labels and relationship types of the schema are touched.
    """
    node_batches = build_node_batches(graph)

    # Neo4j runs schema changes in their own transactions, apart from data writes.
    for batch in node_batches:
        driver.execute_query(
            f"""
            CREATE CONSTRAINT {batch.label.lower()}_id IF NOT EXISTS
            FOR (n:{batch.label}) REQUIRE n.id IS UNIQUE
            """
        )

    with driver.session() as session:
        session.execute_write(_write_batches, node_batches, build_relationship_batches(graph))


def fetch_counts(driver: Driver) -> dict[str, int]:
    """Returns the number of nodes per label and of relationships per type."""
    node_records, _, _ = driver.execute_query(
        """
        MATCH (n)
        UNWIND labels(n) AS name
        RETURN name, count(*) AS count
        """
    )
    relationship_records, _, _ = driver.execute_query(
        """
        MATCH ()-[r]->()
        RETURN type(r) AS name, count(*) AS count
        """
    )
    return {record["name"]: record["count"] for record in node_records + relationship_records}


def main() -> None:
    """Writes the dataset file named on the command line into Neo4j and prints the counts."""
    graph = build_graph(load_file(Path(sys.argv[1])))

    with connect(Settings()) as driver:
        write_graph(driver, graph)
        counts = fetch_counts(driver)

    for name, count in sorted(counts.items()):
        print(f"{name}: {count}")  # noqa: T201 -- the counts are the command's output


def _write_batches(
    tx: ManagedTransaction,
    node_batches: list[NodeBatch],
    relationship_batches: list[RelationshipBatch],
) -> None:
    # SET replaces all properties, so a property that the source drops is removed too.
    for label, rows in node_batches:
        tx.run(
            f"""
            UNWIND $rows AS row
            MERGE (n:{label} {{id: row.id}})
            SET n = row
            """,
            rows=rows,
        )

    for batch in relationship_batches:
        tx.run(
            f"""
            UNWIND $rows AS row
            MATCH (start:{batch.start_label} {{id: row.start}})
            MATCH (end:{batch.end_label} {{id: row.end}})
            MERGE (start)-[r:{batch.type}]->(end)
            SET r = row.properties
            """,
            rows=batch.rows,
        )
        _delete_stale_relationships(tx, batch)

    for label, rows in node_batches:
        tx.run(
            f"""
            MATCH (n:{label})
            WHERE NOT n.id IN $ids
            DETACH DELETE n
            """,
            ids=[row["id"] for row in rows],
        )


def _delete_stale_relationships(tx: ManagedTransaction, batch: RelationshipBatch) -> None:
    # Not in Cypher: `NOT [a, b] IN $pairs` scans the whole list for every relationship.
    records = tx.run(
        f"""
        MATCH (start:{batch.start_label})-[:{batch.type}]->(end:{batch.end_label})
        RETURN start.id AS start, end.id AS end
        """
    )
    existing_pairs = {(record["start"], record["end"]) for record in records}
    stale_pairs = existing_pairs - {(row["start"], row["end"]) for row in batch.rows}

    tx.run(
        f"""
        UNWIND $pairs AS pair
        MATCH (start:{batch.start_label} {{id: pair[0]}})
              -[r:{batch.type}]->(end:{batch.end_label} {{id: pair[1]}})
        DELETE r
        """,
        pairs=sorted(stale_pairs),
    )


def _properties(record: BaseModel, references: set[str] | None = None) -> Row:
    # References become relationships, and a missing property means that the source does
    # not give the attribute (ADR-0003).
    return record.model_dump(exclude=references, exclude_none=True)


def _link(start_id: str, end_id: str, properties: Row | None = None) -> Row:
    return {"start": start_id, "end": end_id, "properties": properties or {}}


if __name__ == "__main__":
    main()
