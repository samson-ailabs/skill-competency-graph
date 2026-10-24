---
description: The only way changes enter git history. Check, review, propose commits, and commit only after the user approves.
disable-model-invocation: true
allowed-tools: Bash(git status *) Bash(git diff *) Bash(git log *) Bash(git add *) Bash(git commit *) Bash(make check) Skill(review-changes)
---

## Changes

!`git status --short -uall`

!`git diff HEAD --stat 2>/dev/null || git diff --cached --stat`

## Task

Stop at the first step that fails, and tell the user why.

1. Run `make check`. If it fails, fix the cause and run it again.
2. Run the `review-changes` skill. Fix every finding, then run the skill again. Continue to step 3 only when no finding is left, or when the user accepts a finding you cannot fix.
3. Group the changes into commits with one purpose each, following the commit rules in CONTRIBUTING.md.
4. For each commit, show the files and the message. Then stop and wait for the user's answer.
5. Commit only what the user approves, with the approved message. Stage by path, never `git add -A` or `git add .`.
6. If a hook rejects a commit, show the error and propose a fix. Never bypass hooks with `--no-verify`.
7. Report the new commits with `git log --oneline`.
