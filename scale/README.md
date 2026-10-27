# The system at the scale of the full Skills Framework

These scripts reproduce the numbers in [Scaling to the full framework](../docs/design.md#scaling-to-the-full-framework) of the design document. They run the system's own code on the public Skills Framework, whose 2,030 roles are about 17 times the 119 that the brief names. They are not part of the system, and `make check` lints and type-checks them like the rest of the code.

## Before you run them

1. Run `make install`, which installs the reader of the spreadsheets with the other development tools.
2. Download the three public files of the Skills Framework, about 15 MB in total, into `scale/data/`, which git ignores:

```bash
mkdir -p scale/data
curl -L -o scale/data/jobsandskills-skillsfuture-skills-framework-dataset.xlsx https://file.go.gov.sg/jobsandskills-skillsfuture-skills-framework-dataset.xlsx
curl -L -o scale/data/jobsandskills-skillsfuture-unique-skills-list.xlsx https://file.go.gov.sg/jobsandskills-skillsfuture-unique-skills-list.xlsx
curl -L -o scale/data/jobsandskills-skillsfuture-tsc-to-unique-skills-mapping.xlsx https://file.go.gov.sg/jobsandskills-skillsfuture-tsc-to-unique-skills-mapping.xlsx
```

The design document's numbers come from the files of July 2026. A later version of the files can give other numbers.

## Run the scripts

Each script takes under a minute. `compare_gap_ranks.py` is the slowest, at about 15 seconds on a recent laptop.

| Command | What it prints | Needs |
|---|---|---|
| `uv run python scale/profile_framework.py scale/data` | The size of the framework, and the data issues that a source must handle | the files |
| `uv run python scale/compare_gap_ranks.py scale/data` | How often each gap ranking puts a role's own specialist skills in its top five, and examples | the files |
| `uv run python scale/time_course_plan.py` | The time of the course plan on synthetic catalogues | nothing |
| `uv run python scale/time_load_and_path.py scale/data` | The load time of the framework, and the time of a few learning paths | the files and Neo4j (`make up`) |

> **`time_load_and_path.py` replaces the graph in Neo4j with the framework.** Run `make ingest` after it to load the sample again.

Compare the output with the design document. Counts and shares come out the same on every machine; times depend on the machine and on its load.

The scripts treat each skill title as one skill, as the design document describes. When a role lists a skill at several levels, they keep the highest.

## What the scripts do not cover

The name matching test of the design document called paid APIs: an embedding model and the decision model. The cost and the speed of a question come from the [evaluation](../eval/README.md) on the sample. Neither is scripted here.
