"""Connection to the Neo4j graph database."""

from neo4j import Driver, GraphDatabase

from skillgraph.config import Settings

# The official Neo4j image accepts no other admin user name.
NEO4J_USER = "neo4j"


def connect(settings: Settings) -> Driver:
    """Returns a driver that has reached the server, so a wrong address or password fails here."""
    driver = GraphDatabase.driver(
        settings.neo4j_uri,
        auth=(NEO4J_USER, settings.neo4j_password.get_secret_value()),
    )
    try:
        driver.verify_connectivity()
    except Exception:
        driver.close()
        raise
    return driver
