from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from neo4j import Driver

from skillgraph.config import Settings
from skillgraph.db import connect
from skillgraph.domain import SkillGraph
from skillgraph.ingest import (
    build_node_batches,
    build_relationship_batches,
    fetch_counts,
    write_graph,
)
from skillgraph.sources.skillsfuture_json import build_graph, load_file


def make_graph(**overrides: Any) -> SkillGraph:
    fields: dict[str, Any] = {
        "sectors": [{"id": "S1", "name": "ICT", "economy": "Digital"}],
        "tracks": [{"id": "T1", "name": "Data", "sector_id": "S1"}],
        "skills": [
            {"id": "K1", "name": "Statistics", "difficulty": "Foundation"},
            {"id": "K2", "name": "Machine Learning"},
        ],
        "roles": [
            {"id": "R1", "name": "Data Scientist", "sector_id": "S1", "track_id": "T1"},
            {"id": "R2", "name": "Data Analyst", "sector_id": "S1"},
        ],
        "courses": [{"id": "C1", "name": "ML Basics", "provider": "NUS", "duration_hours": 30}],
        "track_skills": [{"track_id": "T1", "skill_id": "K2"}],
        "role_requirements": [{"role_id": "R1", "skill_id": "K2", "proficiency_level": 3}],
        "prerequisites": [{"prerequisite_id": "K1", "skill_id": "K2", "note": "needed first"}],
        "course_skills": [{"course_id": "C1", "skill_id": "K2"}],
    }
    fields.update(overrides)
    return SkillGraph.model_validate(fields)


def get_relationship_rows(graph: SkillGraph, relationship_type: str) -> list[dict[str, Any]]:
    batches = {batch.type: batch for batch in build_relationship_batches(graph)}
    return batches[relationship_type].rows


def test_nodes_keep_attributes_but_not_references_or_absent_values() -> None:
    batches = {batch.label: batch.rows for batch in build_node_batches(make_graph())}

    assert batches["Sector"] == [{"id": "S1", "name": "ICT", "economy": "Digital"}]
    assert batches["Track"] == [{"id": "T1", "name": "Data"}]
    assert batches["Skill"] == [
        {"id": "K1", "name": "Statistics", "difficulty": "Foundation"},
        {"id": "K2", "name": "Machine Learning"},
    ]
    assert batches["Role"][0] == {"id": "R1", "name": "Data Scientist"}


@pytest.mark.parametrize(
    ("relationship_type", "expected_rows"),
    [
        ("HAS", [{"start": "S1", "end": "T1", "properties": {}}]),
        ("CONTAINS", [{"start": "T1", "end": "K2", "properties": {}}]),
        ("REQUIRED_BY", [{"start": "K2", "end": "R1", "properties": {"proficiency_level": 3}}]),
        ("PREREQUISITE_OF", [{"start": "K1", "end": "K2", "properties": {"note": "needed first"}}]),
        ("TEACHES", [{"start": "C1", "end": "K2", "properties": {}}]),
        (
            "IN_SECTOR",
            [
                {"start": "R1", "end": "S1", "properties": {}},
                {"start": "R2", "end": "S1", "properties": {}},
            ],
        ),
        # R2 has no track, so it has no IN_TRACK relationship.
        ("IN_TRACK", [{"start": "R1", "end": "T1", "properties": {}}]),
    ],
)
def test_relationships_point_from_subject_to_object(
    relationship_type: str, expected_rows: list[dict[str, Any]]
) -> None:
    assert get_relationship_rows(make_graph(), relationship_type) == expected_rows


@pytest.fixture
def empty_database() -> Iterator[Driver]:
    # Clears the development database; `make ingest` writes the dataset back.
    with connect(Settings()) as driver:
        driver.execute_query("MATCH (n) DETACH DELETE n")
        yield driver


def fetch_snapshot(driver: Driver) -> list[str]:
    records, _, _ = driver.execute_query(
        "MATCH (n) OPTIONAL MATCH (n)-[r]->(m) "
        "RETURN labels(n), properties(n), type(r), properties(r), m.id"
    )
    return sorted(str(record.values()) for record in records)


@pytest.mark.neo4j
def test_database_counts_match_the_dataset(empty_database: Driver, dataset_path: Path) -> None:
    graph = build_graph(load_file(dataset_path))

    write_graph(empty_database, graph)

    # The dataset card's numbers; no role has a track, so IN_TRACK has no count.
    assert fetch_counts(empty_database) == {
        "Sector": 8,
        "Track": 12,
        "Skill": 52,
        "Role": 18,
        "Course": 30,
        "HAS": 12,
        "CONTAINS": 66,
        "REQUIRED_BY": 74,
        "PREREQUISITE_OF": 30,
        "TEACHES": 55,
        "IN_SECTOR": 18,
    }


@pytest.mark.neo4j
def test_write_deletes_records_that_the_source_dropped(empty_database: Driver) -> None:
    write_graph(empty_database, make_graph())

    write_graph(empty_database, make_graph(roles=[], role_requirements=[], prerequisites=[]))

    counts = fetch_counts(empty_database)
    assert "Role" not in counts
    assert "PREREQUISITE_OF" not in counts
    assert counts["Skill"] == 2


@pytest.mark.neo4j
def test_write_keeps_data_outside_the_schema(empty_database: Driver) -> None:
    empty_database.execute_query("CREATE (:Note {id: 'X'})-[:ABOUT]->(:Note {id: 'Y'})")

    write_graph(empty_database, make_graph())

    counts = fetch_counts(empty_database)
    assert counts["Note"] == 2
    assert counts["ABOUT"] == 1


@pytest.mark.neo4j
def test_write_deletes_properties_that_the_source_dropped(empty_database: Driver) -> None:
    write_graph(empty_database, make_graph())
    skills = [{"id": "K1", "name": "Statistics"}, {"id": "K2", "name": "Machine Learning"}]
    prerequisites = [{"prerequisite_id": "K1", "skill_id": "K2"}]

    write_graph(empty_database, make_graph(skills=skills, prerequisites=prerequisites))

    records, _, _ = empty_database.execute_query(
        "MATCH (k:Skill {id: 'K1'})-[r:PREREQUISITE_OF]->() RETURN properties(k), properties(r)"
    )
    assert records[0].values() == [{"id": "K1", "name": "Statistics"}, {}]


@pytest.mark.neo4j
def test_second_write_changes_nothing(empty_database: Driver, dataset_path: Path) -> None:
    graph = build_graph(load_file(dataset_path))
    write_graph(empty_database, graph)
    snapshot = fetch_snapshot(empty_database)

    write_graph(empty_database, graph)

    assert fetch_snapshot(empty_database) == snapshot
