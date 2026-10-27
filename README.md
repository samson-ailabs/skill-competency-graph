# Skill & Competency Graph

A knowledge graph over the SkillsFuture dataset, with structured queries such as learning path, gap analysis and transferability. A natural-language layer turns a learner's question into one of these queries.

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

The natural-language layer needs `ANTHROPIC_API_KEY` in `.env`. `TYPESAFE_API_KEY` is optional: without it, the system asks the learner about every name that is not an exact title.

## Usage

| Command | What it prints |
|---|---|
| `uv run skillgraph ingest` | the counts after it writes the dataset into Neo4j |
| `uv run skillgraph audit` | the data quality findings |
| `uv run skillgraph path --profile LP-01` | the learning path to a role, with a course plan |
| `uv run skillgraph gaps --role "Sustainability Consultant" --current-role "Health Data Analyst"` | the ranked skill gaps, with courses |
| `uv run skillgraph transfer Digital Care` | the skills that transfer between two economies, with evidence |
| `uv run skillgraph ask "What skills does a Data Scientist need?"` | an answer to a question in plain English |
| `uv run skillgraph explore` | the path of the web page that it writes and opens, to explore the graph and the learners' paths |
| `uv run skillgraph serve` | the address where it serves the explorer page, with a chat that answers questions as `ask` does |

`path`, `gaps`, `transfer` and `explore` call no LLM, so the same options give the same result. Every command except `serve` prints JSON with `--json`. [docs/cli.md](docs/cli.md) shows every command with its output, and the three kinds of question that `ask` answers.

## Architecture

```mermaid
%%{init: {"theme": "neutral"}}%%
flowchart TB
    question([Learner's question]) --> parse["Parse the question (LLM)"]
    parse --> resolve["Resolve names<br/>to graph IDs"]
    resolve --> outcome{Next step?}
    outcome -->|all details known| query["Run the query<br/>(Cypher, Python)"]
    query --> phrase["Phrase the answer (LLM),<br/>check it against the facts"]
    phrase --> answer([Answer])
    outcome -->|out of scope, or limit reached| refusal([Refusal])
    outcome -->|missing or unclear details| ask[/Ask the learner/]
    ask -.->|reply picks an offered option| resolve
    ask -.->|reply adds details| parse
```

The limit caps the number of clarifications for one question; after it, the system stops asking and says that it did not understand.

- **The graph follows the Skills Framework, not the sample.** Each source loads into one domain model ([ADR-0001](docs/adr/0001-separate-source-format-from-domain-model.md), [ADR-0002](docs/adr/0002-base-domain-model-on-skills-framework.md)). The domain model maps to a Neo4j property graph ([ADR-0003](docs/adr/0003-map-the-domain-to-a-neo4j-property-graph.md)).
- **The LLM parses; code decides.** The LLM turns a question into a typed intent with the names as the learner wrote them ([ADR-0010](docs/adr/0010-parse-questions-into-typed-intents-for-fixed-queries.md)). It never writes a query.
- **Code resolves names to graph IDs.** A decision model chooses among the graph's names when a name is not an exact title. A name that matches no entity, or several, leads to a clarification, never a guess ([ADR-0009](docs/adr/0009-resolve-names-with-a-decision-model-over-candidates.md)).
- **A fixed LangGraph workflow runs the steps up to a request.** It pauses for a clarification and continues with the learner's reply. The caller then runs the query ([ADR-0011](docs/adr/0011-run-the-conversation-as-a-fixed-langgraph-workflow.md)).
- **Answers name only graph entities.** The LLM phrases the query facts and refers to each entity by its graph ID. Code checks the IDs and puts in the names. An answer that fails the check falls back to the facts themselves ([ADR-0012](docs/adr/0012-phrase-answers-with-id-markers-and-a-grounding-check.md)).
- **The queries fetch with Cypher and compute in Python** ([ADR-0004](docs/adr/0004-fetch-with-cypher-compute-in-python.md)): learning path ([ADR-0005](docs/adr/0005-build-learning-paths-from-hard-and-soft-prerequisites.md)), course plan ([ADR-0006](docs/adr/0006-plan-courses-by-fewest-total-hours.md)), gap ranking ([ADR-0007](docs/adr/0007-rank-gaps-by-equal-weight-graph-factors.md)) and transferability ([ADR-0008](docs/adr/0008-rank-transferable-skills-by-target-role-share.md)).

The code has one package per layer in `src/skillgraph/`. `sources` reads a source format, and `database` writes and reads Neo4j. `queries` holds the algorithms and reports, `questions` holds the natural-language layer, and `explorer` draws the graph in a web page and serves it with a chat. A decision has an ADR in [docs/adr](docs/adr) when it is hard to reverse, or when a reviewer would ask why. The [design document](docs/design.md) sums up the schema, the trade-offs and how the system scales to the full framework.

## Data

The system loads the provided sample in `data/`. The [dataset card](docs/dataset-card.md) describes the data, its quality, its differences from `data/README.md` and from the full Skills Framework, and the assumptions of the system. `make audit` prints the data quality findings.

## Evaluation

Labelled questions in two splits measure the natural-language layer: `dev` for prompt work and `test` for the final score. A question is correct when the system gives the expected outcome.

```bash
make eval SPLIT=dev    # or SPLIT=test; needs Neo4j and the API keys of .env; costs money
```

| Split | Questions | Correct |
|---|---|---|
| dev | 66 | 65 (98.5%) |
| test | 32 | 31 (96.9%) |

[eval/README.md](eval/README.md) gives the labelling rules, an analysis of the results and their limits.

## Development

```bash
make check        # lint, types and unit tests
make test-neo4j   # integration tests; they clear Neo4j, so run make ingest after
make test-llm     # calls each model API whose key is in .env or the shell (costs money)
```

Some `test-llm` tests also use Neo4j and clear it, so run `make ingest` after them too.

`make help` lists every command. [CONTRIBUTING.md](CONTRIBUTING.md) has the code, commit and review rules.
