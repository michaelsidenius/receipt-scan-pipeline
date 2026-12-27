# Contributing

Profiles for other scanners and translations are especially welcome: [docs/extending.md](docs/extending.md).

**Never attach real receipts**, not even in part: they show names, card numbers and habits. Draw one with
`tests/synthetic.py` that shows the problem, or describe it with the lines from `journalctl -t receiptscan`.

## Changing the code

```bash
sudo apt install python3-numpy python3-pil python3-scipy python3-img2pdf python3-pikepdf python3-pytest \
     python3-pytest-xdist tesseract-ocr fonts-dejavu-core shellcheck
pip install ruff mypy            # in a virtual environment made with --system-site-packages
scripts/check.sh                 # style, types, tests
PYTHONPATH=src python3 -m receiptscan --help
```

`scripts/test-on-clean-system.sh` tests everything from the first `apt install` to the installed package. It changes the
system, so run it on one that you throw away: GitHub uses containers, and
[vm-testbed](https://github.com/michaelsidenius/vm-testbed) virtual machines.

- A bug fix comes with a test that fails without it.
- Values that somebody may want to change are settings, with a description. After changing one:
  `PYTHONPATH=src python3 -m receiptscan config reference > docs/configuration.md`
- A change to a stage needs a comparison over many scans, not one: see "Finding better settings" in
  [docs/stages.md](docs/stages.md). Put the totals in the commit message.
- A change to a question in `text/prompts/`, or to `text/checks.py`, is measured with `tools/score_readings.py` on receipts of
  your own. Never put values from them into tests, commit messages or issues; totals such as "97 of 97" are fine.
- Text, code and commit messages are in English. Texts for the desktop are in `messages/`, never in the code.
- Documentation changes in the same commit as the code.
