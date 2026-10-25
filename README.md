# Skill & Competency Graph

A knowledge graph over the SkillsFuture dataset, with structured queries (learning path, gap analysis, transferability) and a natural-language layer that only states facts the graph returns.

> Work in progress.

## Quickstart

You need [uv](https://docs.astral.sh/uv/) and Docker with Compose.

```bash
make install           # dependencies and git hooks
cp .env.example .env   # settings for compose.yaml and the app
make up                # start Neo4j and wait until it is healthy
make ingest            # write the dataset into Neo4j; safe to run again
```

The Neo4j browser is at http://localhost:7474 (user `neo4j`). `make down` stops Neo4j and keeps its data.

Neo4j stores the password from `.env` on its first start. To change the password later, run `docker compose down -v` to delete the data, then `make up` again.

## Data

The system loads the provided sample in `data/`. The [dataset card](docs/dataset-card.md) describes the structure, the mapping to the domain model and the data quality findings. It also lists the differences from `data/README.md` and from the full Skills Framework, and the assumptions of the system. `make audit` prints the data quality findings.

## Development

```bash
make check        # lint, types and unit tests
make test-neo4j   # integration tests; they clear Neo4j, so run make ingest after
make test-llm     # calls each LLM provider whose key is in .env or the shell (costs money)
```

`make help` lists every command. [CONTRIBUTING.md](CONTRIBUTING.md) has the code, commit and review rules.
