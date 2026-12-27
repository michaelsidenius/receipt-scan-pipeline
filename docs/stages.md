# Stages

A receipt passes these stages in the order given by `processing.stages`. Each one is a file in
`src/receiptscan/stages/`, whose first lines explain the method. All settings: [configuration.md](configuration.md).

The log line of a side shows what each stage found, for example
`paper_found=True, shine_through=0.21, ink_mm2=512.4, faded_percent=12, angle=-3.2, turned=0, clear_words=31`.

| Stage | What it does | If it goes wrong, try |
|---|---|---|
| `paper` | finds the paper on the background, lines up both sides, brings bare paper to one tone, takes out punched holes, notices if the end is missing | `background` (the tone around the paper in an untouched scan, 0-1), `sensor_offset_mm`, `hole_spacing_mm`, `end_visible` |
| `shine_through` | removes print of the other side; needs `paper` | `max_strength`, `default_strength` |
| `tone` | makes tinted or grey paper, pale coloured fields, creases and stains white | `white_from` higher if very pale print is lost, `crease_mm = 0` if wide pale marks are print, `darkest_tint` higher if a pale coloured logo is lost |
| `edge_shadow` | removes the line that the edge of the paper leaves; for scans without a visible background, instead of the three above | `max_width_mm`, `shadow_below` |
| `blank` | leaves out empty sides | `ink_mm2` lower if short notes are lost, higher if dirty backs are kept |
| `clarify` | dark print, white paper; strengthens faded print place by place | `faded_from`, `faded_fully` higher if good print becomes too heavy; `faded_black`; `bar_mm` lower if print on a small grey bar becomes black |
| `straighten` | turns the page until the lines of text are level | `max_degrees` |
| `trim` | cuts off the empty border | `margin_mm` |
| `orientation` | reads the text in every direction and turns the page to the best one | `processing.languages`; `turn_words` for very faded pages |
| `order` | puts the side with the amounts first | |
| `logo_back` | leaves out a back with nothing but coloured logos | take it out of `processing.stages` |

A side is never judged by one property alone where a mistake would lose something: `logo_back`, for example, wants hardly
any different words, plenty of colour, and a front that can be read. A sheet always keeps at least one side.

## Finding better settings

1. Keep the untouched scans (`folders.archive`), ideally as `png`.
2. `receiptscan reprocess --output before`, then the same with `--set section.name=value` and another folder.
3. `python3 tools/compare_results.py before after` counts the clear words, amounts and digits that can be read in each.
   Look at the pages that differ most, too: a page can be easier to read for a program and worse for you.

The defaults were found that way with about seventy real scans of shop receipts, good and faded.
