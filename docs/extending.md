# Extending

## Another scanner

A scanner is a file in `src/receiptscan/profiles/`: settings that belong to the machine, not to the user. Until it is part
of the program, the same lines can stand in `/etc/receiptscan/config.toml`.

1. **The command.** Find the options with `scanimage --help --device-name=...`. The program must write `page_001.*`,
   `page_002.*` and so on into the folder it is started in, front and back in turn. PNM, PNG, TIFF and JPEG are read; PNM is
   quickest. `{device}`, `{dpi}` and `{length_mm}` are replaced.

   ```toml
   [capture]
   command = ["scanimage", "--device-name={device}", "--source=ADF Duplex", "--resolution={dpi}",
              "--format=pnm", "--batch=page_%03d.pnm"]
   device = "fujitsu"
   length_mm = 355.5
   duplex = true
   ```
   Turn off everything the driver does to the image itself (cropping, straightening, thresholds): the stages need the
   scan as it is.

2. **Does it show the background around the paper?** Scan a receipt and look at the image.
   - *Yes, the background differs from the paper.* Use the stages of `canon-p208ii.toml`. Set `paper.background` to its tone
     (0-1, for example 190 / 255 = 0.745).
   - *No, both are white.* Use the stages of `canon-p208ii-stock.toml`, which start with `edge_shadow`.

3. **Do both sides start at the same row?** Compare where the paper begins in the two images. The difference in
   millimetres is `paper.sensor_offset_mm`, positive if the first image starts later. Shine-through is only removed if it
   is right.

4. **Is there always some background below the paper?** If so, set `paper.end_visible = true`: a scan in which the paper
   goes on in the last row on both sides was cut off, and a message asks to scan it again.

5. **Shadows** of the paper's edge: their width in `paper.shadow_side_mm` and `paper.shadow_end_mm`.

6. Run some receipts, look at the log, and send the profile as a pull request. `tests/test_settings.py` checks every
   profile by itself.

## Another stage

A stage is one file, `src/receiptscan/stages/<name>.py`:

```python
"""Makes the page darker.    <- the first lines explain what it does and how"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from ..model import Sheet
from ..settings import option
from . import Context


@dataclass(frozen=True)
class Settings:
    """Darker pages."""

    factor: float = option(0.8, "Every tone is multiplied by this.", minimum=0, maximum=1)


def run(sheet: Sheet, settings: Settings, context: Context) -> None:
    """See the text at the top of this file."""
    for side in sheet.kept():
        side.image = (side.image * settings.factor).astype(np.uint8)
        side.notes["darker"] = settings.factor
```

Put its name into `processing.stages`. The section `[<name>]` in the configuration, `--set`, `config show` and the
documentation follow from the file. What a stage can rely on:

- `side.image` is 8-bit RGB, rows first. Replace it; do not change it in place. Images can be tiny.
- `sheet.dpi`, `sheet.px(mm)` and `sheet.mm2(pixels)` turn sizes on paper into pixels, so that settings are right for
  every resolution.
- To leave a side out, set `side.dropped` to the reason. `sheet.kept()` gives the others.
- `side.notes` go into the log. Later stages may read them, but must work without.
- `side.outside`, if there, tells where there is no paper. It fits the image only until a stage turns or cuts it.
- `context.read_words` is text recognition.

Then add a test in `tests/test_stages.py` with a drawn receipt, a line in [stages.md](stages.md), and run
`PYTHONPATH=src python3 -m receiptscan config reference > docs/configuration.md`.

## Another reader

A reader is one file, `src/receiptscan/text/readers/<name>.py`, with `Settings`, `read` and `check`; the text at the top of
`readers/__init__.py` describes them. `tesseract.py` is the shortest example. Put its name into `text.readers`. What it can
rely on, and what it must do:

- `page.natural` has the tones of the scanner, `page.image` is cleaned; both are 8-bit RGB of the same size, the right
  way up.
- Places are parts of the page from 0 to 1: left, top, right, bottom.
- Raise `ReadError` if it cannot do its work, and the next reader is asked. The text of the error goes into the log, so it
  must not contain keys or anything from a receipt.
- Leave a detail out (`None`) rather than guess it.

A service with OpenAI's chat protocol needs no new reader, only [settings](text.md#an-ai-service).

## Another language

Copy `src/receiptscan/messages/en.toml` to `<code>.toml`, for example `de.toml`, and translate the texts. A test checks
that nothing is missing. The language of the desktop is used if there is a file for it.
