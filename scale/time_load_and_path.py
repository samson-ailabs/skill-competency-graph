"""Loads the framework into the running Neo4j, replacing its graph, and times loads and paths."""

import time

from framework import EXAMPLE_ROLES, build_trial_graph, get_folder, load_role_skill_rows
from neo4j import Driver

from skillgraph.config import Settings
from skillgraph.database.connection import connect
from skillgraph.database.fetch import fetch_prerequisites, fetch_role_requirements, fetch_skills
from skillgraph.database.ingest import write_graph
from skillgraph.domain import SkillGraph
from skillgraph.queries.paths import find_learning_path


def main() -> None:
    """Prints the size of the trial graph, the load times and the path times."""
    graph = build_trial_graph(load_role_skill_rows(get_folder()))
    print(
        f"trial graph: {len(graph.roles)} roles, {len(graph.skills)} skills, "
        f"{len(graph.role_requirements)} role requirements"
    )

    with connect(Settings()) as driver:
        for attempt in ("first", "repeat"):
            start = time.perf_counter()
            write_graph(driver, graph)
            print(f"{attempt} load: {time.perf_counter() - start:.1f} s")

        print_path_times(driver, graph)


def print_path_times(driver: Driver, graph: SkillGraph) -> None:
    """Prints the time to read one role's data and build its path, once Neo4j has it cached."""
    for role in graph.roles:
        if role.name not in EXAMPLE_ROLES:
            continue

        # The first run warms Neo4j's cache; the second is the time that a request sees.
        for _ in range(2):
            start = time.perf_counter()
            requirements = fetch_role_requirements(driver, role.id)
            skill_ids = [requirement.skill_id for requirement in requirements]
            prerequisites = fetch_prerequisites(driver, skill_ids)
            path = find_learning_path(
                [], requirements, prerequisites, fetch_skills(driver, skill_ids)
            )
            milliseconds = (time.perf_counter() - start) * 1000

        print(f"{role.name}: {len(path.steps)} steps in {milliseconds:.0f} ms")


if __name__ == "__main__":
    main()
