#!/bin/bash
# test_installed.sh - tries the program as the package installed it, in an almost empty environment, as services have.
#
# Usage: tests/test_installed.sh
set -euo pipefail
here=$(cd -- "$(dirname -- "$0")" && pwd)
# A folder that everybody can write to, with a module that must not be loaded
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
odd="$work/Køb & 'salg' \$HOME"
mkdir -p -- "$odd"/{work,output,events,paper,archive,again}
echo 'raise SystemExit("a module from the current folder was loaded")' | tee "$work/json.py" "$work/numpy.py" >/dev/null

PYTHONPATH="$here" python3 - "$odd/paper" <<'PYTHON'
import pathlib, sys
import synthetic
synthetic.save(synthetic.scan(synthetic.Receipt(angle=5)), pathlib.Path(sys.argv[1]))
PYTHON

# Tabs, quotes and backslashes do not occur in the folder names, so they can stand in TOML as they are.
cat > "$work/config.toml" <<TOML
profile = "canon-p208ii"
[folders]
work = "$odd/work"
output = "$odd/output"
events = "$odd/events"
archive = "$odd/archive"
[capture]
command = ["cp", "--", "$odd/paper/page_001.pnm", "$odd/paper/page_002.pnm", "."]
[processing]
languages = "eng"
[text]
readers = ["tesseract"]
TOML
cd -- "$work"
env -i PATH=/usr/bin:/bin RECEIPTSCAN_CONFIG="$work/config.toml" receiptscan --verbose scan --wait
ls -- "$odd/output"
[ "$(find "$odd/output" -name '*.pdf' | wc -l)" = 1 ]
[ -z "$(ls -A -- "$odd/work")" ]
python3 -I - "$odd/output" <<'PYTHON'
import pathlib, sys
import pikepdf
(file,) = pathlib.Path(sys.argv[1]).glob("*.pdf")
with pikepdf.open(file) as pdf:
    assert "/ReceiptText" in pdf.pages[0].Resources.Font, "the PDF has no text"
PYTHON
# Starts processes of its own, which load the start program again.
env -i PATH=/usr/bin:/bin RECEIPTSCAN_CONFIG="$work/config.toml" receiptscan reprocess --output "$odd/again"
[ "$(find "$odd/again" -name '*.pdf' | wc -l)" = 1 ]
env -i PATH=/usr/bin:/bin RECEIPTSCAN_CONFIG="$work/config.toml" receiptscan original --output "$odd/shop" "$odd"/output/*.pdf
[ "$(find "$odd/shop" -name '*.pdf' | wc -l)" = 1 ]
env -i PATH=/usr/bin:/bin RECEIPTSCAN_CONFIG="$work/config.toml" receiptscan config check
for folder in /var/spool/receiptscan /var/lib/receiptscan; do
    if command -v systemd-tmpfiles >/dev/null; then
        stat -c '%a %U:%G %n' "$folder" | grep -Fx "2770 root:scanner $folder"
    fi
done
echo "the installed program works"
