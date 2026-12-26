#!/bin/bash
# check.sh - everything that must be right before a commit. The same runs on GitHub.
#
# Usage: scripts/check.sh        needs ruff, mypy, pytest, shellcheck; RUFF and MYPY may name other programs
set -euo pipefail
cd -- "$(dirname -- "$0")/.."
"${RUFF:-ruff}" check .
"${RUFF:-ruff}" format --check .
"${MYPY:-mypy}"
shellcheck -- tests/*.sh scripts/*.sh packaging/examples/*.sh
python3 -m pytest
