# Skill & Competency Graph

A knowledge graph over the SkillsFuture dataset, with structured queries (learning path, gap analysis, transferability) and a natural-language layer that only states facts the graph returns.

@CONTRIBUTING.md

## Priorities

This is a take-home assignment. The assessment weighs graph modelling, query logic and LLM integration most, then code quality and interface design. A visualisation is only a bonus.

- Build for the real product, not the sample: the domain model must hold for the full SkillsFuture framework and for other data sources.
- Finish the graph, the queries and the natural-language layer well before any bonus work.
- A reviewer must run the system within fifteen minutes by following the README alone.
- Every design choice must have a reason that we can explain.
- Document every assumption about the data or the requirements.

## Find things at the source

- **Tasks:** the Claude Code task list. Each task's description holds its "done when" criteria.
- **Design decisions and their reasons:** `docs/adr/`. Read the related ADRs before you change a component.
- **Assignment brief and private planning notes:** `.docs/` (git-ignored). Use the brief as the requirements. Never copy the private notes into tracked files.
- **Research on the real SkillsFuture data:** `.local/research/` (git-ignored, with downloaded data). Put its conclusions into tracked documentation, never the raw notes or data.
- **Commands:** `make help`. Python tools run through `uv run`.
- **Versions and dependencies:** `pyproject.toml`.

## Workflow

These steps apply to every change, whatever asked for it.

1. Before you change a component, read its related ADRs and code. If the change belongs to a task in the task list, read the task's "done when" criteria too.
2. If the plan or an ADR turns out wrong, propose the change. Never deviate quietly.
3. Keep the change inside the requested scope, with tests. Write an ADR for each new decision that meets the rule in CONTRIBUTING.md, and update the README section that the change affects.
4. Run `/review-changes` and fix its findings before you report, so the user reviews only what the review passed. Then report the change. If it completes a task, mark the task completed.
5. Leave the changes uncommitted. They enter git history only through `/commit`, which runs `make check` and an independent review first.

Hooks support this: each edit of a Python file is formatted, and while uncommitted Python or dependency changes exist, a turn cannot end with `make check` failing. Run `/review-changes` for a review at any time.

## Reports

Write to the user in the user's language, in full sentences; the labels below are only the structure. Lead with the result. Don't restate the request or narrate the steps. End each change with this report and nothing more:

```
Done: <one line: what now works>
Files: <changed files>
Checks: make check <green/red>
Needs your call: <decisions for the user, or "none">
```

## Boundaries

- `data/` holds the provided dataset. Read it; never change it.
- Never read `.env`, and never print, log or commit secrets. Refer to environment variables by name.
- Ask first before destructive actions: deleting files you did not create, rewriting git history, removing Docker volumes.
- Change files with the editing tools, never through shell heredocs, `sed` or scripts, so that every change shows as a reviewable diff.
