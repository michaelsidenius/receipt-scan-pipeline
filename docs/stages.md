# Stages

A receipt passes these stages in the order given by `processing.stages`. Each one is a file in
`src/receiptscan/stages/`, whose first lines explain the method. All settings: [configuration.md](configuration.md).

The log line of a side shows what each stage found, for example
`paper_found=True, shine_through=0.21, ink_mm2=512.4, faded_percent=12, pale_percent=0, angle=-3.2, turned=0, clear_words=31`.

| Stage | What it does | If it goes wrong, try |
|---|---|---|
| `paper` | finds the paper on the background, lines up both sides, brings bare paper to one tone, takes out punched holes, notices if the end is missing | `background` (the tone around the paper in an untouched scan, 0-1), `sensor_offset_mm`, `hole_spacing_mm`, `end_visible` |
| `shine_through` | removes print of the other side; needs `paper` | `max_strength`, `default_strength` |
| `tone` | makes tinted or grey paper, pale coloured fields, creases and stains white | `white_from` higher if very pale print is lost on a page that is not faded otherwise, `crease_mm = 0` if wide pale marks are print, `darkest_tint` higher if a pale coloured logo is lost |
| `edge_shadow` | removes the line that the edge of the paper leaves; for scans without a visible background, instead of the three above | `max_width_mm`, `shadow_below` |
| `vanished` | brings back print so faded that the page looks blank, if words can be read there and the other side is no better front; needs `tone` | `words` lower if a blank page is not brought back, higher if an empty page becomes full of grain |
| `blank` | leaves out empty sides | `ink_mm2` lower if short notes are lost, higher if dirty backs are kept; `line_width_mm` higher if backs with creases or dark edges are kept |
| `clarify` | dark print, white paper; strengthens faded print place by place | `faded_from`, `faded_fully` higher if good print becomes too heavy; `faded_black`; `bar_mm` lower if print on a small grey bar becomes black |
| `pale_print` | on a page that is faded for the most part, draws the palest print again, which `tone` took for paper; needs `tone` | `faded_page` lower if a faded page is not improved, `1` = never; `palest` lower if creases or print of the other side become dark |
| `straighten` | turns the page until the lines of text are level; a back with slanted advertisements follows its front | `max_degrees`, `disagree_degrees` |
| `trim` | cuts off the empty border | `margin_mm` |
| `orientation` | reads the text in every direction and turns the page to the best one | `processing.languages`; `turn_words` for very faded pages; `sideways_share` higher if pages stay on their side |
| `order` | puts the side with the amounts first | |
| `logo_back` | leaves out a back with nothing but coloured logos | take it out of `processing.stages` |

A side is never judged by one property alone where a mistake would lose something: `logo_back`, for example, wants hardly
any different words, plenty of colour, and a front that can be read. A sheet always keeps at least one side.

## Afterwards: did the cleaning do harm?

The stages follow rules, and a new kind of paper can break them. With `mend.enabled = true` every finished page is
compared with the untouched one once its text was read, and mended if necessary (`src/receiptscan/mend.py`):

| Harm | Found by | What happens |
|---|---|---|
| Print is gone | arithmetic: text was read there on the untouched page, but less than `mend.least_left` of its print is on the cleaned one | it is put back in that place |
| Grain, dirty areas | arithmetic finds pages that became darker beside the text (`mend.grain_percent`), then a vision model looks at both images (`mend.model`) | the page is replaced by a version with white paper and darker print, but no other cleaning |

It needs a [reader](text.md), best `ai`: tesseract reads the cleaned page, so it does not know what is missing there. The
model belongs to the service in `[ai]`. Only pages with a suspicion are sent to it, hardly one in thirty, and a page stays
as it is if there is no answer. The page may already have been shown on the desktop; the mended one is in the PDF that is
delivered.

Measured on the 72 good pages of 51 receipts, in December 2026:

| | Good pages called bad | Real or made faults found |
|---|---|---|
| Lost print, arithmetic | 0 | the one real case, and 271 of 279 pieces of text wiped out for the test |
| Lost print, the model alone | 7 | not the real case; earlier 2 of 6 wiped lines |
| Grain, arithmetic alone | 2, both with big logos | 3 of 3 |
| Grain, the model alone | 6, with a question that says what not to count; 7 with a simpler one | 3 of 3 |
| Grain, both together | 1, one of those with a logo | 3 of 3 |

## Finding better settings

1. Keep the untouched scans (`folders.archive`), ideally as `png`.
2. `receiptscan reprocess --output before`, then the same with `--set section.name=value` and another folder.
3. `python3 tools/compare_results.py before after` counts the clear words, amounts and digits that can be read in each.
   Look at the pages that differ most, too: a page can be easier to read for a program and worse for you.

The defaults were found that way with about seventy real scans of shop receipts, good and faded.
