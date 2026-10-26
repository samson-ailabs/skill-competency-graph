from collections.abc import Iterator
from pathlib import Path

import pytest
from neo4j import Driver

from skillgraph.config import Settings
from skillgraph.database.connection import connect


@pytest.fixture
def dataset_path() -> Path:
    return Path(__file__).parents[1] / "data" / "skillsfuture_dataset.json"


@pytest.fixture
def empty_database() -> Iterator[Driver]:
    # Clears the development database; `make ingest` writes the dataset back.
    with connect(Settings()) as driver:
        driver.execute_query("MATCH (n) DETACH DELETE n")
        yield driver
