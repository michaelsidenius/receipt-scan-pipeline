#!/bin/bash
# check.sh - everything that must be right before a commit. The same runs on GitHub.
#
# Usage: scripts/check.sh        needs ruff, mypy, pytest, shellcheck; RUFF and MYPY may name other programs
#                                quicker with pytest-xdist, which runs the tests side by side
set -euo pipefail
cd -- "$(dirname -- "$0")/.."
"${RUFF:-ruff}" check .
"${RUFF:-ruff}" format --check .
"${MYPY:-mypy}"
shellcheck -- tests/*.sh scripts/*.sh packaging/examples/*.sh
side_by_side=()
! python3 -c "import xdist" 2>/dev/null || side_by_side=(--numprocesses=auto)
python3 -m pytest "${side_by_side[@]}"
