#!/usr/bin/env bash
# Stop: while uncommitted Python or dependency changes exist, Claude cannot end a turn
# with `make check` failing.
# Exit 2 sends the failure back to Claude, which then keeps working on it.
set -euo pipefail

# A second stop in a row after a block: let it end, so a failure Claude cannot fix
# reaches the user instead of looping.
[[ $(jq -r '.stop_hook_active') == "true" ]] && exit 0

cd "$CLAUDE_PROJECT_DIR"
# Skip when no Python or dependency file differs from the last commit.
[[ -n $(git status --porcelain -- '*.py' pyproject.toml uv.lock) ]] || exit 0

if ! output=$(make check 2>&1); then
  echo "make check failed. Fix it before you report the task as done:" >&2
  echo "$output" | tail -40 >&2
  exit 2
fi
