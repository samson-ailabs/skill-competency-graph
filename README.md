# Skill & Competency Graph

A knowledge graph of sectors, tracks, roles, skills and courses from the SkillsFuture Skills Framework, stored in Neo4j. It plans learning paths, ranks skill gaps with courses for each, and finds the skills that transfer between economies. Learners can ask all of this in plain English, and every answer names only what the graph holds.

![The learning path of LP-01 in the explorer page](docs/images/explorer-roadmap.png)

## The assignment at a glance

| The brief asks for | Where to find it |
|---|---|
| Part A: graph schema | [The schema in the design document](docs/design.md#schema-design) |
| Part A: data ingestion | `make ingest`; the code is in [the source readers](src/skillgraph/sources) and [the Neo4j layer](src/skillgraph/database) |
| Part B: learning path and gap analysis | [Examples of both queries](#learning-path-and-gap-analysis) |
| Part C: questions in plain English | [The three question templates, with answers](#questions-in-plain-english) |
| Part C: accuracy of the natural-language layer | [The evaluation scores](#evaluation-and-scale) |
| Part D: visualisation (bonus) | [The explorer page](#explore-the-graph) |
| Design document | [Schema, trade-offs and scale to the full framework](docs/design.md) |
| Assumptions about the data and the requirements | [The main assumptions](#data-and-assumptions) |
| Demo | [A four-minute walkthrough video](https://drive.google.com/file/d/1N96k-DlSVYTc1R4XQ_fuvALR7dzrm5Mg/view?usp=sharing) |

## Quickstart

### Prerequisites

- [Docker](https://docs.docker.com/get-docker/), running. Docker Desktop includes Compose. Ports 7474 and 7687 must be free.
- [uv](https://docs.astral.sh/uv/getting-started/installation/), which installs Python 3.14 by itself: `curl -LsSf https://astral.sh/uv/install.sh | sh`
- `git` and `make`. On macOS, `xcode-select --install` gives both. On Windows, use WSL.
- An [Anthropic API key](https://console.anthropic.com/), as described under Setup.

Check them with `docker compose version`, `uv --version` and `make --version`.

### Setup

```bash
git clone https://github.com/samson-ailabs/skill-competency-graph.git && cd skill-competency-graph
make install           # Python, the dependencies and the git hooks
cp .env.example .env   # then put your API keys in .env
make up                # start Neo4j and wait until it is healthy
make ingest            # load the dataset into Neo4j; safe to run again
```

The API keys:

- Only `ask`, `serve` and the evaluation need `ANTHROPIC_API_KEY`. Every other command works without it.
- `TYPESAFE_API_KEY`, for the [Jev decision model](https://docs.typesafe.ai), is optional but recommended. Without it, the system asks about every name that is not an exact title. When exactly one title contains the name, a "yes" accepts it.

Try it with `uv run skillgraph explore`, which opens the explorer page, or with the examples under [Usage](#usage).

The Neo4j browser is at http://localhost:7474 (user `neo4j`, password from `.env`). `make down` stops Neo4j and keeps its data. Neo4j stores the password on its first start. To change it, run `docker compose down -v` to delete the data, then run `make up`.

## Usage

| Command | What it prints |
|---|---|
| `uv run skillgraph ingest` | the counts after it loads the dataset into Neo4j |
| `uv run skillgraph audit` | the data quality findings |
| `uv run skillgraph path --profile LP-01` | the learning path to a role, with a course plan |
| `uv run skillgraph gaps --role "Sustainability Consultant" --current-role "Health Data Analyst"` | the ranked skill gaps, with courses |
| `uv run skillgraph transfer Digital Care` | the skills that transfer between two economies, with evidence |
| `uv run skillgraph ask "What skills do I need to become a Data Scientist?"` | an answer to a question in plain English |
| `uv run skillgraph explore` | the path of the web page that it writes and opens |
| `uv run skillgraph serve` | the address where it serves the web page, with a chat |

`path` and `gaps` take a sample profile with `--profile`, or a target role with `--role`. A learner's skills come with `--skill`, once for each skill, and an optional `--current-role`. A name must be a full title, but case and punctuation do not matter. Graph IDs such as `ROL-01` work too. Every command except `serve` prints JSON with `--json`. The [command reference](docs/cli.md) shows every command and option with its output.

### Learning path and gap analysis

A learning path lists the skills to learn, in an order that respects the prerequisites, with the course plan of the fewest total hours:

```console
$ uv run skillgraph path --profile LP-01
The learner already has these skills: Data Analytics, Agile Project Management, Data Visualisation

Learning path to Data Scientist, in order:
1. Python Programming: Data Scientist requires it; it is a hard prerequisite of Machine Learning
2. SQL & Database Management: Data Scientist requires it
3. Statistical Analysis: Data Scientist requires it; it is a hard prerequisite of Machine Learning
4. Machine Learning: Data Scientist requires it
A hard prerequisite must come before its skill. A soft prerequisite on the path comes before its skill too, but only as a suggestion. Any other order follows difficulty, then the skill name, not a prerequisite.
No prerequisite on the path places these steps; their order follows difficulty, then the skill name: SQL & Database Management.

Course plan with the fewest total hours (108 hours):
- Data Visualisation with Python & Tableau (NUS-ISS, 24 hours, SFC-funded) covers Python Programming
- SQL for Data Professionals (Temasek Polytechnic, 24 hours, SFC-funded) covers SQL & Database Management
- Machine Learning Fundamentals (NTU PaCE, 60 hours, SFC-funded) covers Statistical Analysis, Machine Learning
The fastest path means the fewest total course hours.
```

A gap analysis ranks the missing skills by priority and suggests courses for each:

```console
$ uv run skillgraph gaps --role "Sustainability Consultant" --current-role "Health Data Analyst"
The learner already has these skills: Data Analytics, SQL & Database Management, Health Informatics, Patient Data Analytics

Skill gaps for Sustainability Consultant, the most important first:
1. Sustainability Management: other gaps need it first; few other roles need it
   Courses: Sustainability Strategy for Leaders (SMU Academy, 16 hours, SFC-funded)
2. Carbon Accounting: few other roles need it
   Hard prerequisites that the learner must learn first: Sustainability Management
   Courses: Carbon Accounting & ESG Reporting (Singapore Green Building Council, 24 hours, SFC-funded)
3. ESG Reporting: few other roles need it
   Hard prerequisites that the learner must learn first: Sustainability Management
   Courses: Sustainability Strategy for Leaders (SMU Academy, 16 hours, SFC-funded), Carbon Accounting & ESG Reporting (Singapore Green Building Council, 24 hours, SFC-funded)
4. Sustainable Engineering: no factor sets it apart
   No course teaches it.
Courses that are not easier than the skill come first, then SFC-funded courses, then the fewest hours.
```

### Questions in plain English

`ask` answers the three question templates of the brief. When a detail is missing or unclear, it asks back and waits for the reply.

```console
$ uv run skillgraph ask "What skills do I need to become a Data Scientist?"
To become a Data Scientist, you need these six skills:

- Data Analytics
- Data Visualisation
...

$ uv run skillgraph ask "I know Python and SQL. What's the fastest path to becoming an AI Engineer?"
You already have Python Programming and SQL & Database Management, and neither appears on this path. The route to AI / Machine Learning Engineer has seven skills, in this order:

1. Statistical Analysis, through Machine Learning Fundamentals (60 hours)
2. AI Ethics & Governance, through Responsible AI & Governance (24 hours)
...

$ uv run skillgraph ask "Which Digital skills are most transferable to Care?"
Here are the Digital skills that transfer to Care, ranked best first:

1. Generative AI: It is required by EdTech Product Developer, one of the four Care roles, and it appears in the Care track Learning Design & Technology.
...
```

The answers differ in wording between runs, because an LLM phrases them. Without `TYPESAFE_API_KEY`, the second question first asks the learner to confirm "AI Engineer", "Python" and "SQL". The [command reference](docs/cli.md#ask) shows the full answers, and a question that gets a follow-up question first.

### Explore the graph

`explore` writes a web page with three tabs: the learner's roadmap, the whole graph, and insights such as the most demanded skills. It needs no API key, but it loads two libraries from the internet. `serve` serves the same page with a chat, so an answer marks its skills and roles on the graph.

![The whole graph, with Machine Learning selected](docs/images/explorer-graph.png)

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

The limit caps the replies that settle nothing; after it, the system stops asking.

- **The graph follows the Skills Framework, not the sample.** Each source loads into one domain model, which maps to a Neo4j property graph ([ADR-0001](docs/adr/0001-separate-source-format-from-domain-model.md), [ADR-0002](docs/adr/0002-base-domain-model-on-skills-framework.md), [ADR-0003](docs/adr/0003-map-the-domain-to-a-neo4j-property-graph.md)).
- **The LLM parses; code decides.** The LLM turns a question into a typed intent and never writes a query ([ADR-0010](docs/adr/0010-parse-questions-into-typed-intents-for-fixed-queries.md)). A fixed LangGraph workflow pauses for a clarification and continues with the learner's reply ([ADR-0011](docs/adr/0011-run-the-conversation-as-a-fixed-langgraph-workflow.md)).
- **Names resolve only to graph entities.** A decision model chooses among the graph's names when a name is not an exact title. A name that matches no entity, or several, leads to a clarification, never a guess ([ADR-0009](docs/adr/0009-resolve-names-with-a-decision-model-over-candidates.md)).
- **Answers name only graph entities.** The LLM writes graph IDs, and code checks each one against the facts before it puts in the names. An answer that fails the check falls back to the facts ([ADR-0012](docs/adr/0012-phrase-answers-with-id-markers-and-a-grounding-check.md)).
- **The queries fetch with Cypher and compute in Python** ([ADR-0004](docs/adr/0004-fetch-with-cypher-compute-in-python.md)): learning path ([ADR-0005](docs/adr/0005-build-learning-paths-from-hard-and-soft-prerequisites.md)), course plan ([ADR-0006](docs/adr/0006-plan-courses-by-fewest-total-hours.md)), gap ranking ([ADR-0007](docs/adr/0007-rank-gaps-by-equal-weight-graph-factors.md)) and transferability ([ADR-0008](docs/adr/0008-rank-transferable-skills-by-target-role-share.md)).

The [design document](docs/design.md) sums up the schema, the trade-offs and how the system scales to the full framework. A decision has an [architecture decision record](docs/adr) (ADR) when it is hard to reverse, or when a reviewer would ask why.

## Project layout

```
src/skillgraph/
  sources/      reads a source format, such as the sample's JSON file
  database/     writes the graph to Neo4j and reads it back
  queries/      learning path, course plan, gap ranking, transferability
  questions/    the natural-language layer: intents, name resolution, answers
  explorer/     the web page and its server
  evaluation/   the scoring of the labelled questions
  domain.py     the domain model that every source builds
  audit.py      the data quality findings
  llm.py        the chat models, with a schema check of each reply
  config.py     the settings from .env
  tuning.py     the weights, limits and model names, in one place
  cli.py        the skillgraph command
data/           the provided dataset, unchanged
docs/           the design document, the ADRs, the dataset card, the command reference
eval/           the labelled questions and their results
scale/          scripts that run the system on the full Skills Framework
tests/          unit tests, and tests marked for Neo4j or a real LLM
```

## Data and assumptions

The system loads the provided sample in `data/`. The [dataset card](docs/dataset-card.md) describes the data and its quality, and lists each difference from `data/README.md` and from the full Skills Framework. `make audit` prints the data quality findings.

The main assumptions:

- **"Fastest path" means the fewest total course hours**, because the data has no course dates or weekly study time.
- **A learner who names a current role has every skill that the role requires.**
- **A learner either has a skill or not.** Learner profiles hold no levels.
- **Transferability counts the roles of the target economy that require a skill.** The sample's High, Medium or Low label names no target economy. So the label only breaks ties, or ranks the skills when the graph has no evidence.
- **Prerequisites, course difficulty, role seniority, course-to-skill links and the SkillsFuture Credit funding flag come only from the sample.** Every query still works without them.

The [design document](docs/design.md#assumptions-and-limitations) gives the limits that follow from these assumptions.

## Evaluation and scale

Labelled questions measure the natural-language layer: `dev` for prompt work, and `test`, which a separate AI agent wrote without seeing any prompt. A question is correct when the system gives the expected outcome. The scores assume `TYPESAFE_API_KEY`; without it, more names lead to a clarification.

| Split | Questions | Correct |
|---|---|---|
| dev | 66 | 65 (98.5%) |
| test | 32 | 31 (96.9%) |

`make eval SPLIT=dev` runs them; it needs Neo4j and the API keys, and costs money. The [evaluation report](eval/README.md) gives the labelling rules, an analysis of the results and their limits.

The [scale scripts](scale/README.md) run the system on the full public Skills Framework, which has 2,030 roles. They reproduce most of the scaling numbers of the design document.

## Development

```bash
make check        # lint, types and unit tests
make test-neo4j   # integration tests; they clear Neo4j, so run make ingest after
make test-llm     # calls each model API whose key is in .env or the shell (costs money)
```

Some `test-llm` tests also use Neo4j and clear it, so run `make ingest` after them too. `make help` lists every command, and the [contributing guide](CONTRIBUTING.md) has the code, commit and review rules.
