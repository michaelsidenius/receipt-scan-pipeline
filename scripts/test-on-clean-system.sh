#!/bin/bash
# test-on-clean-system.sh - installs what this project needs on a new system, tests it, then builds and installs the
# package and tries that. Changes the system.
#
# Usage: scripts/test-on-clean-system.sh      on a machine or container that is thrown away afterwards; Debian or Ubuntu
#
# GitHub runs it in containers. On whole virtual machines, with systemd:
# testbed test (https://github.com/michaelsidenius/vm-testbed)
set -euo pipefail
cd -- "$(dirname -- "$0")/.."
as_root=()
[ "$(id -u)" = 0 ] || as_root=(sudo)
export DEBIAN_FRONTEND=noninteractive
install=("${as_root[@]}" apt-get install -yq --no-install-recommends)

"${as_root[@]}" apt-get update -q
"${install[@]}" ca-certificates git python3 python3-numpy python3-pil python3-scipy python3-img2pdf python3-pikepdf \
    python3-tomli python3-pytest python3-pytest-xdist tesseract-ocr tesseract-ocr-eng fonts-dejavu-core
# The tests write more than 1 GB. On newer systems /tmp is in memory, and a small machine would run out of it.
export TMPDIR=/var/tmp
python3 -m pytest --numprocesses=auto

BUILD_DIR=$(mktemp -d)
export BUILD_DIR
# apt reads the package as another user.
chmod 755 -- "$BUILD_DIR"
scripts/package.sh
"${install[@]}" "$BUILD_DIR"/receiptscan_*_all.deb
tests/test_installed.sh
