# CLAUDE.md

Receipts from a scanner button to clean PDF files. Python 3.10+, packages of the distribution only. Start with README.md
and docs/architecture.md.

- Everything that must pass: `scripts/check.sh` (RUFF and MYPY may name programs in a virtual environment).
- After changing a setting: `PYTHONPATH=src python3 -m receiptscan config reference > docs/configuration.md`.
- Package: `scripts/package.sh`; output goes to `~/.cache/receipt-scan-pipeline/dist`, never into this folder.
- A change to a stage is measured with `tools/compare_results.py` on many scans before and after.
- A change to how text is read is measured with `tools/score_readings.py`; it costs a little money at the AI service.
- Never publish: real scans or text from them, names of machines, addresses. Tests use `tests/synthetic.py`.
