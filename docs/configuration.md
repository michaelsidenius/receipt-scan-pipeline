# Configuration

This page is made by `receiptscan config reference`; do not edit it by hand.

Settings are read from `/etc/receiptscan/config.toml`, or from the file named by `--config` or by the environment
variable `RECEIPTSCAN_CONFIG`. A file needs only the settings that differ:

```toml
profile = "canon-p208ii"        # receiptscan config profiles lists them

[folders]
output = "/srv/paperless/consume"
archive = "/srv/scans/raw"

[processing]
languages = "dan+eng"
```

Later sources win: the defaults below, the scanner profile, the configuration file, and
`--set section.name=value` on the command line. `receiptscan config check` finds mistakes, and
`receiptscan config show` prints every value in use.

Tones are numbers from 0 (black) to 1 (white). Lengths are in millimetres on the paper, so they are right for
every resolution.

## [folders]

Where files are kept. Every folder must exist and be writable for the user who scans.

| Setting | Default | Allowed | Meaning |
|---|---|---|---|
| `work` | `"/var/spool/receiptscan"` | path | Scans that are being processed or could not be. |
| `output` | `"/srv/scans"` | path | Finished PDF files. |
| `archive` | `""` | path | Untouched scans, to process them again later. "" = do not keep them. |
| `events` | `"/var/lib/receiptscan"` | path | Notes for the desktop part, and the request for a fine scan. |

## [capture]

Reading the paper with a scan program.

| Setting | Default | Allowed | Meaning |
|---|---|---|---|
| `command` | `["scanimage", "--device-name={device}", "--resolution={dpi}", "--format=pnm", "--batch=page_%03d.pnm"]` | list: text | Program and arguments. It must write page_001, page_002, ... into the folder it is started in. {device}, {dpi} and {length_mm} are replaced. |
| `device` | `""` | text | Name of the scanner. The environment variable SCANBD_DEVICE wins over it. |
| `dpi` | `300` | 75 to 1200 | Resolution of a normal scan. |
| `fine_dpi` | `600` | 75 to 1200 | Resolution of a fine scan (receiptscan fine). |
| `fine_minutes` | `15` | 1 or more | A request for a fine scan is forgotten after this time. |
| `length_mm` | `355.5` | 10 or more | Longest page to read. |
| `duplex` | `true` | true or false | Both sides are read: two images belong to one sheet. |
| `attempts` | `15` | 1 or more | How often to start the program while it answers with a code in retry_codes. |
| `retry_codes` | `[4]` | list: whole number | Exit codes that mean: try again. scanimage: 4 = invalid argument. |
| `retry_pause` | `0.2` | 0 or more | Seconds between the attempts. |
| `jam_codes` | `[6]` | list: whole number | Exit codes that mean: paper jam. scanimage: 6. |
| `cover_codes` | `[8]` | list: whole number | Exit codes that mean: the cover is open. scanimage: 8. |
| `cancel_codes` | `[8]` | list: whole number | Exit codes that cancel a scan although there are pages: opening the cover stops it. [] = use what came. |
| `empty_codes` | `[0, 7]` | list: whole number | Exit codes that mean: no paper, if there is no page. scanimage: 7. Other codes count as a refusal. |
| `timeout` | `600` | 1 or more | Seconds after which a scan is stopped. |
| `too_long_percent` | `92` | 1 to 100 | After a jam, print that reaches this far down the page means: the paper was too long. |

## [archive]

The untouched scans (folders.archive).

| Setting | Default | Allowed | Meaning |
|---|---|---|---|
| `format` | `"jpeg"` | jpeg, png | jpeg = small, hardly any loss. png = no loss, about four times as big. |
| `jpeg_quality` | `95` | 50 to 100 | For jpeg. Colours are kept at full resolution. |

## [processing]

What happens to the images.

| Setting | Default | Allowed | Meaning |
|---|---|---|---|
| `stages` | `["blank", "clarify", "straighten", "trim", "orientation", "order"]` | list: text | The steps, in this order. Each has a section of its own with its settings. |
| `dpi` | `300` | 75 to 1200 | Scans with a higher resolution are averaged down to this. |
| `languages` | `"eng"` | text | Languages for the text recognition that decides which way is up, for example dan+eng. |
| `attempts` | `3` | 1 or more | How often a scan is tried before it is put aside in folders.work/failed. |

## [pdf]

The finished file.

| Setting | Default | Allowed | Meaning |
|---|---|---|---|
| `jpeg_quality` | `90` | 30 to 100 | Quality of the pages. |
| `name` | `"receipt_{id}"` | text | File name without .pdf. {id} is the date and time of the scan. If the text is read (text.readers), {date} is the date on the receipt and {merchant} the shop, for example {date}-{merchant}. A name that is taken gets _2, _3 ... |
| `name_if_unknown` | `"receipt_{id}"` | text | The name if neither the date nor the shop in pdf.name is known. |
| `no_date` | `"undated"` | text | Stands for {date} if the date is not known or doubtful. |
| `no_merchant` | `"receipt"` | text | Stands for {merchant} if the shop is not known. |
| `merchants` | `[]` | list: text | Shops as they shall be called in file names: with "Bakery", BAKERY NORTH and Bakery Ltd. are both Bakery. The first one that fits is taken; other shops are called what the receipt says. |
| `original_layer` | `false` | true or false | Put the page as the scanner saw it into the PDF, too, as a layer that is hidden until somebody turns it on in the viewer. The file becomes two to three times as big. |
| `original_quality` | `85` | 30 to 100 | JPEG quality of the pages in that layer. |
| `original_title` | `"Original scan"` | text | What viewers call the layer. |

## [text]

Making the text of the receipts searchable, and finding shop, date and amounts.

| Setting | Default | Allowed | Meaning |
|---|---|---|---|
| `readers` | `[]` | list: text | Who reads the pages: ai, tesseract. The first that can do it is used, the next ones are for when it cannot. An empty list leaves the PDF files without text. |
| `save_data` | `true` | true or false | Keep text and details as receipt_{id}.text.json in folders.archive. |
| `message` | `true` | true or false | A message on the desktop if total or date should be looked at. |
| `tax_rates` | `[25, 24, 22, 21, 20, 19, 17, 10, 9, 8, 7, 6, 5.5, 5]` | list: number | Tax rates in percent. A tax that comes close to one of them without being right was misread. |
| `max_age_years` | `15` | 1 or more | A date further back than this was misread. |
| `refund_words` | `["retur", "refund", "return", "gutschrift", "erstattung", "remboursement"]` | list: text | One of these alone on a line, or in front of the total, means money was paid back: the amounts become negative. |
| `tip_words` | `["drikkepenge", "tip", "tips", "trinkgeld", "pourboire", "gratuity", "dricks", "driks"]` | list: text | An amount on a line with one of these is a tip, which is neither among the items nor taxed. |

## [mend]

Looking for harm that the cleaning did to a page, and mending it. Needs a reader (text.readers).

| Setting | Default | Allowed | Meaning |
|---|---|---|---|
| `enabled` | `false` | true or false | Compare every cleaned page with the untouched one. |
| `least_left` | `0.4` | 0 to 1 | Print is lost, and put back, where less than this part of it (0-1) is left. |
| `model` | `""` | text | Vision model of the service in [ai] that looks at pages that may have got grain. Only those are sent to it. "" = grain is not looked for. |
| `effort` | `""` | text | How much the model thinks first, for example none or low. "" = the service decides. |
| `question` | `""` | path | File with another question for the model. "" = the one of the program. |
| `grain_percent` | `10` | 0 to 100 | The model is asked if this much of a page became darker beside the text. |

## [desktop]

Messages and preview for the person at the scanner (receiptscan desktop).

| Setting | Default | Allowed | Meaning |
|---|---|---|---|
| `language` | `""` | text | Language of the messages, for example da. "" = the language of the desktop. |
| `viewer` | `["xdg-open", "{file}"]` | list: text | Program that shows a finished PDF. An empty list shows nothing. |
| `player` | `[]` | list: text | Program that plays the sounds, for example ["pw-play", "{file}"]. An empty list: no sounds. |
| `good_sound` | `""` | path | Sound file for "scanned, feed the next one". "" = a ping of our own. |
| `trouble_sound` | `""` | path | Sound file for "something needs a look". "" = a low pooong of our own. |

## [blank]

Leaving out empty sides.

Stage `blank`: what it does is described in `src/receiptscan/stages/blank.py`.

| Setting | Default | Allowed | Meaning |
|---|---|---|---|
| `ink_mm2` | `5.0` | 0 or more | A side with less print than this is empty. |
| `ink_below` | `0.55` | 0 to 1 | Print is darker than this (0-1). |
| `line_length_mm` | `5.0` | 0 or more | A mark of at least this length is no print but a crease, a tear or the edge of the paper, |
| `line_width_mm` | `1.5` | 0 or more | if it fits into a strip of this width. 0 = all marks count. |

## [clarify]

Making print clearer.

Stage `clarify`: what it does is described in `src/receiptscan/stages/clarify.py`.

| Setting | Default | Allowed | Meaning |
|---|---|---|---|
| `faded_from` | `0.2` | 0 to 1 | Strokes up to this tone (0-1) are not faded. |
| `faded_fully` | `0.28` | 0.01 to 1 | Strokes from this tone on (0-1) are strengthened fully; in between partly. |
| `area_mm` | `4.0` | 0.5 to 100 | How big an area is judged by its average. |
| `colourful` | `0.25` | 0 to 1 | Colours that differ by more than this (0-1) are kept as they are. |
| `bar_mm` | `3.5` | 0 to 100 | Print wider and higher than this can be a bar with print on it. 0 = there are none. |
| `print_below` | `0.843` | 0 to 1 | What is darker than this (0-1) counts as print. |
| `blur_mm` | `0.06` | 0 to 1 | Faded print: blur that closes gaps in the strokes. |
| `thicken_mm` | `0.127` | 0 to 1 | Faded print: strokes grow by this on every side. |
| `faded_black` | `0.4` | 0 to 1 | Faded print: this tone becomes black. |
| `faded_white` | `0.93` | 0.01 to 1 | Faded print: this tone becomes white. |
| `black` | `0.12` | 0 to 1 | Other print: this tone becomes black. |
| `white` | `0.93` | 0.01 to 1 | Other print: this tone becomes white. |
| `darken` | `0.75` | 0.1 to 5 | Other print: gamma; below 1 makes the middle tones darker. |

## [edge_shadow]

Painting over the shadow of the paper's edge.

Stage `edge_shadow`: what it does is described in `src/receiptscan/stages/edge_shadow.py`.

| Setting | Default | Allowed | Meaning |
|---|---|---|---|
| `shadow_below` | `0.8` | 0 to 1 | The shadow is darker than this (0-1). |
| `min_length` | `0.35` | 0.05 to 1 | It is at least this part of the page long. |
| `max_width_mm` | `1.7` | 0.1 to 20 | And at most this wide. |
| `border` | `0.05` | 0 to 0.5 | And within this part of the page from its border. |

## [logo_back]

Leaving out backs with nothing but logos. Red is the only colour it knows.

Stage `logo_back`: what it does is described in `src/receiptscan/stages/logo_back.py`.

| Setting | Default | Allowed | Meaning |
|---|---|---|---|
| `max_words` | `5` | 0 or more | At most this many different clear words: those in the logos. |
| `front_words` | `10` | 0 or more | The other side has at least this many clear words. |
| `red_percent` | `5` | 0 to 100 | At least this part of the page is red. |
| `other_percent` | `0.3` | 0 to 100 | At most this part of the page has other print. |
| `word_confidence` | `60` | 0 to 100 | A clear word has at least this confidence. |
| `ignore_border` | `0.04` | 0 to 0.4 | This part of the page along each edge is not looked at. |

## [order]

Putting the front first.

Stage `order`: what it does is described in `src/receiptscan/stages/order.py`.

| Setting | Default | Allowed | Meaning |
|---|---|---|---|
| `amounts_more` | `2` | 1 or more | The second side goes first if it has this many amounts more. |
| `digits_min` | `12` | 1 or more | With equal amounts it goes first if it has at least this many digits, |
| `digits_factor` | `4` | 1 or more | and this many times as many as the first side. |

## [orientation]

Turning pages the right way up. Scores are tesseract's average confidence, 0-100.

Stage `orientation`: what it does is described in `src/receiptscan/stages/orientation.py`.

| Setting | Default | Allowed | Meaning |
|---|---|---|---|
| `min_words` | `6` | 1 or more | With fewer words than this a position scores 0. |
| `turn_score` | `45` | 0 to 100 | A turned page must score at least this. |
| `turn_margin` | `10` | 0 to 100 | And this much more than the page as it was. |
| `turn_words` | `5` | 1 or more | Or it must show at least this many clear words, |
| `turn_factor` | `2` | 1 or more | this many times as many as the page as it was, and score higher. |
| `sideways_below` | `60` | 0 to 100 | Try the two sideways positions if the best score is below this, |
| `sideways_share` | `0.25` | 0 to 1 | or if less than this part of the words is clear in both upright positions (0-1). |
| `sideways_score` | `60` | 0 to 100 | A sideways position must score at least this. |
| `sideways_words` | `5` | 0 or more | And show at least this many clear words. |
| `word_confidence` | `60` | 0 to 100 | A clear word has at least this confidence. |

## [pale_print]

Drawing very pale print again.

Stage `pale_print`: what it does is described in `src/receiptscan/stages/pale_print.py`.

| Setting | Default | Allowed | Meaning |
|---|---|---|---|
| `pale_from` | `0.5` | 0 to 1 | Strokes from this tone on (0-1) are pale. |
| `palest` | `0.86` | 0 to 1 | A mark that is nowhere darker than this (0-1) is not print. |
| `faded_page` | `0.4` | 0 to 1 | A page is drawn again only if at least this part of its print is pale, 0-1. |
| `share` | `0.2` | 0 to 1 | This part of the print nearby must be pale, 0-1. |
| `area_mm` | `8.0` | 0.5 to 100 | How big an area is judged. |
| `clean_paper` | `0.7` | 0 to 1 | Paper darker than this part (0-1) of the tone of clean paper is stained or tinted. |
| `smallest_mm2` | `0.25` | 0 to 100 | Smaller marks are specks. |
| `longest_mm` | `8.0` | 1 or more | Longer marks are creases or shadows, if they are not level lines. |
| `specks` | `0.25` | 0 to 1 | Where specks make up more than this part of all marks (0-1), the paper is not clean. |
| `blur_mm` | `0.06` | 0 to 1 | Blur that closes gaps in the strokes. |
| `thicken_mm` | `0.127` | 0 to 1 | Strokes grow by this on every side. |
| `white` | `0.93` | 0.01 to 1 | This tone becomes white. |

## [paper]

Finding the paper, lining up both sides.

Stage `paper`: what it does is described in `src/receiptscan/stages/paper.py`.

| Setting | Default | Allowed | Meaning |
|---|---|---|---|
| `background` | `0.745` | 0 to 1 | Tone of the scan where there is no paper, 0-1. |
| `contrast` | `0.03` | 0.005 to 0.5 | Paper differs from the background by at least this much. |
| `sensor_offset_mm` | `4.83` | -100 to 100 | The first side is read this much later than the second (negative: earlier). |
| `shadow_side_mm` | `2.0` | 0 to 20 | Width of the shadow along the long edges of the paper. |
| `shadow_end_mm` | `1.7` | 0 to 20 | Width of the shadow at the upper and lower edge. |
| `hole_spacing_mm` | `80` | 0 to 300 | Punched holes this far apart become white (ISO 838: 80, North America: 108). 0 = leave them. |
| `hole_shadow_mm` | `2.7` | 0 to 20 | Width of the shadow in a hole. |
| `end_visible` | `false` | true or false | A complete scan shows some background below the paper; if there is none, its end is missing. |

## [shine_through]

Removing print that shines through from the other side.

Stage `shine_through`: what it does is described in `src/receiptscan/stages/shine_through.py`.

| Setting | Default | Allowed | Meaning |
|---|---|---|---|
| `blur_mm` | `0.21` | 0 to 2 | How much the light spreads in the paper. |
| `default_strength` | `0.18` | 0 to 0.9 | Used if the other side has too little solid print to measure it. |
| `max_strength` | `0.45` | 0 to 0.9 | More than this is not shine-through. |
| `measure_area_mm2` | `11.5` | 0 or more | Solid print needed on the other side to measure the strength. |

## [straighten]

Making the lines of text level.

Stage `straighten`: what it does is described in `src/receiptscan/stages/straighten.py`.

| Setting | Default | Allowed | Meaning |
|---|---|---|---|
| `max_degrees` | `25.0` | 0 to 45 | Largest angle to look for, both ways. |
| `min_degrees` | `0.3` | 0 to 45 | Pages that are straighter than this are left alone. |
| `print_below` | `0.7` | 0 to 1 | What is darker than this (0-1) counts as print. |
| `disagree_degrees` | `5.0` | 0 to 90 | If the angles of the two sides of a sheet differ by more than this, the side with clearer lines counts for both. |

## [tone]

Making the paper white.

Stage `tone`: what it does is described in `src/receiptscan/stages/tone.py`.

| Setting | Default | Allowed | Meaning |
|---|---|---|---|
| `reach_mm` | `3.0` | 0.5 to 20 | How far away bare paper is looked for. |
| `darkest_paper` | `0.5` | 0 to 1 | A lightest tone nearby below this (0-1) is print, not paper. |
| `darkest_tint` | `0.35` | 0 to 1 | The same for the weakest colour of a pale tint, for example blue on yellow paper. |
| `tint_from` | `0.12` | 0 to 1 | A colour weaker than the strongest one by this (0-1) is not trusted on tinted paper. |
| `crease_mm` | `1.5` | 0 to 20 | Pale marks wider than this are creases or stains, not print. 0 = leave them. |
| `crease_tone` | `0.72` | 0 to 1 | Marks darker than this (0-1) are print, whatever their width. |
| `stain_colour` | `0.4` | 0 to 1 | Marks whose colours differ by more than this (0-1) are coloured print, not stains. |
| `keep_below` | `0.66` | 0 to 1 | Tones darker than this (0-1) are not changed. |
| `white_from` | `0.86` | 0.01 to 1 | Tones from here on (0-1) become white. |

## [trim]

Cutting away the white around the print.

Stage `trim`: what it does is described in `src/receiptscan/stages/trim.py`.

| Setting | Default | Allowed | Meaning |
|---|---|---|---|
| `margin_mm` | `1.7` | 0 to 50 | White margin around the finished page. |
| `print_below` | `0.85` | 0 to 1 | What is darker than this (0-1) in any colour counts as print. |
| `min_size_mm` | `12.7` | 1 or more | Never cut a page smaller than this; leave it whole instead. |

## [vanished]

Bringing back print that has nearly vanished.

Stage `vanished`: what it does is described in `src/receiptscan/stages/vanished.py`.

| Setting | Default | Allowed | Meaning |
|---|---|---|---|
| `ink_mm2` | `5.0` | 0 or more | A side with less print than this is looked at. |
| `ink_below` | `0.55` | 0 to 1 | Print is darker than this (0-1). |
| `stroke_mm` | `1.2` | 0.2 to 10 | Marks wider than this are folds or shadows, not strokes. |
| `blur_mm` | `0.125` | 0 to 1 | Blur against the grain of the paper. |
| `faintest` | `0.015` | 0.001 to 1 | Print must be darker than the paper by at least this much (0-1). |
| `words` | `4` | 1 or more | So many words must be readable afterwards, or the side stays as it was. Empty sides: up to 2. |
| `word_confidence` | `60` | 0 to 100 | A readable word has at least this confidence. |

## [ai]

Reading with an AI service. The images are sent to it.

Reader `ai`: how it works is described in `src/receiptscan/text/readers/ai.py`.

| Setting | Default | Allowed | Meaning |
|---|---|---|---|
| `url` | `""` | text | Address of a service with OpenAI's chat protocol, up to /v1. https, or http on this computer. |
| `key_file` | `""` | path | File that holds the key of the service and nothing else. "" = no key. |
| `lines_model` | `""` | text | Model that copies the text. It must see images and know positions, as Qwen's do. |
| `lines_effort` | `""` | text | How much it thinks first, for example none or low. "" = the service decides. |
| `details_model` | `""` | text | Model that finds shop, date and amounts, best another one. "" = text only. |
| `details_effort` | `""` | text | The same as lines_effort, for this model. |
| `lines_question` | `""` | path | File with another question for the text. "" = the one of the program. |
| `details_question` | `""` | path | File with another question for the details. "" = the one of the program. |
| `timeout` | `60` | 5 to 900 | Seconds for an answer, all attempts together. |
| `attempts` | `3` | 1 to 10 | How often a busy service is asked. |
| `jpeg_quality` | `90` | 50 to 100 | Quality of the images that are sent. |

## [tesseract]

Reading with tesseract, on this computer.

Reader `tesseract`: how it works is described in `src/receiptscan/text/readers/tesseract.py`.

| Setting | Default | Allowed | Meaning |
|---|---|---|---|
| `min_confidence` | `30` | 0 to 100 | Words that tesseract is less sure of are left out. |
