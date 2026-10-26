---
description: Review all uncommitted changes against the CONTRIBUTING.md checklist, as a colleague who did not write them.
argument-hint: "[focus-area]"
allowed-tools: Bash(git status *) Bash(git diff *) Bash(make check) Bash(make audit) Read Grep Glob
context: fork
---

## Changes

!`git status --short -uall`

!`git diff HEAD 2>/dev/null || git diff --cached`

## Task

Review the changes above against the review checklist in CONTRIBUTING.md, in its order. Extra focus: $ARGUMENTS

- The copies of CLAUDE.md and CONTRIBUTING.md in your context can be older than the files. Read the files from disk before you report on them.
- `git diff` does not show untracked files. Read every untracked file that `git status` lists, except files in `data/`.
- Judge the change on the page, not the intent behind it. Read the surrounding code where the change alone is not enough.
- Read every changed document in full, not only its diff, so that you see whether the change fits the document.
- Verify every factual claim in the docs (numbers, "all X give Y") against the code or the data. Run `make audit` or read the data files when the code alone cannot settle it.
- Check the sentence limits of the writing rules: count the words of long sentences.
- A finding that removes something is as useful as one that adds something. Do not propose more tests, docs or ADRs unless the change needs them.
- Look hard for what generated code gets wrong: speculative or dead code, duplicated logic, needless wrappers, participle names (`parsed_x`, `processed_y`), comments or docstrings that restate the code or another document, comments that tell history such as measured results, docstrings longer than their summary line, functions out of call order, swallowed errors, and dense one-liners.
- Report every such finding, however small, and say so when you find none. The focus area never lowers this bar.
- Check that the tests would fail if the code broke.
- Run `make check` and report the result.

Report findings most severe first. Give each one `file:line`, the checklist item, and the concrete fix. Skip checklist items with no findings. Keep the report short; do not praise or summarise the change. Do not edit files.
