#!/usr/bin/env bash
# PostToolUse on Edit|Write: format the Python file that was just written and apply
# safe fixes. Never blocks: half-written code fails lint, and the Stop gate checks it.
set -euo pipefail

file=$(jq -r '.tool_input.file_path // empty')
[[ "$file" == *.py && -f "$file" ]] || exit 0

cd "$CLAUDE_PROJECT_DIR"
# ruff format exits 2 on a syntax error, which Claude Code would treat as a block.
uv run --quiet ruff format --quiet "$file" || exit 0
# Keep unused imports and variables: they are often used by the next edit.
uv run --quiet ruff check --fix --unfixable F401,F841 --exit-zero --quiet "$file"
