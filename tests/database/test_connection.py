import pytest
from neo4j.exceptions import ServiceUnavailable
from pydantic import SecretStr

from skillgraph.config import Settings
from skillgraph.database.connection import connect


def test_unreachable_server_fails_on_connect() -> None:
    settings = Settings(neo4j_uri="bolt://localhost:1", neo4j_password=SecretStr("unused"))

    with pytest.raises(ServiceUnavailable):
        connect(settings)


@pytest.mark.neo4j
def test_connects_and_runs_a_query() -> None:
    with connect(Settings()) as driver:
        records, _, _ = driver.execute_query("RETURN 1 AS one")

    assert records[0]["one"] == 1
