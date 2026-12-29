# Changelog

## [0.11.0] - 2026-12-29

- **More receipts that look blank are brought back.** If both sides are nearly empty, the stage `vanished` now looks at both and
  takes the one that looks like a front. Before, it took the one with the stronger marks, which was often a pale advertisement on the
  back. It also needs fewer readable words: `vanished.words` is 4 instead of 10, and `vanished.blur_mm` 0.125 instead of 0.09.
- **Short dates with the year first are understood** where people write them so: on a receipt in Hungarian forint, "24/05/17" is the
  17th of May 2024. The same goes for Swedish, Chinese, Japanese, Korean, Mongolian and Taiwanese money.

## [0.10.0] - 2026-12-29

- **The untouched page can be in the PDF, too**, as a layer that is hidden until somebody turns it on in the viewer:
  `pdf.original_layer = true`, with `pdf.original_quality` and `pdf.original_title`. Off by default, because files become two to
  three times as big.
- **New command `receiptscan original`**: a PDF of the paper as it is, whole and in full quality, for example for a guarantee
  claim. It is made from the archive and needs only the finished PDF, whatever that is called now, or the id of the scan.
- `receiptscan read` accepts PDF files that have layers over the page.

## [0.9.0] - 2026-12-28

- **Receipts that have faded until they look blank are brought back.** The new stage `vanished` looks at sides that would be left
  out as empty, and draws marks that are only a little darker than the paper as black print. It does so only if words can be
  read afterwards, so empty paper stays empty. Before, such a receipt came as a white page, or only its back was kept.
  Profiles of your own get it by adding `"vanished"` after `"tone"` to `processing.stages`.

## [0.8.0] - 2026-12-28

- **Opening the cover cancels a scan**, for example when the paper goes in askew. No PDF is made of the piece that was read,
  nothing is sent to an AI service, and a message says so. The untouched pages go to the archive. `capture.cancel_codes = []`
  gives the behaviour of before.
- A back that repeats its telephone number many times is no longer taken for the front.
- If no shop was found, but one of `pdf.merchants` stands alone on a line, as at the end of some card slips, the file is
  named after it.

## [0.7.3] - 2026-12-28

- A card slip that has the word for a refund and the amount on one line ("RETUR DKK 400,00") counts as a refund, too.

## [0.7.2] - 2026-12-28

- Paper with a lot of grain, such as recycled paper, could make a picture too big for the memory that was set aside for it. The
  receipt then came without text, and an untouched scan would have been missing in the archive. Such pictures are now
  written in another way.
- A mistake while mending a page no longer costs the text.
- Letters that a shop prints right at the edge of the paper are no longer cut in half. The strip that is taken away with the
  shadow is narrower there, if the paper is lighter than the background of the scanner. Other pages stay as they were.
- A receipt that was fed on its side could be turned by 25 degrees, and was then not turned upright.

## [0.7.1] - 2026-12-28

- Amounts in currencies without cents, such as the Icelandic króna: "6.640" is six thousand, not 6.64.
- Amounts printed without decimals are found in the text with a separator between the thousands, too ("ISK 1.960").
- A receipt with a single item did not report a total that the other model had read differently, because the item "made"
  the total. One item is only the same number twice, so it no longer counts as a proof.

## [0.7.0] - 2026-12-28

- PDF files can be named after what stands on the receipt: `pdf.name = "{date}-{merchant}"` gives
  `2026-12-24-Nordlys Boghandel.pdf`. There are texts for what is not known (`pdf.no_date`, `pdf.no_merchant`,
  `pdf.name_if_unknown`) and a list for one spelling per shop (`pdf.merchants`). The default stays `receipt_{id}`.
- New command `receiptscan rename` gives PDF files of earlier scans such names; `--dry-run` only shows them.
- `reprocess` always names its files after the scan, so that the results of two versions can be compared.
- A back with slanted advertisements was turned until they were level. Both sides of a sheet are now turned by the same
  angle if they disagree (`straighten.disagree_degrees`).
- Refunds have negative amounts also if only the word for it says so, as on card slips (`text.refund_words`).
- A tip is no longer reported as "items and total do not add up" (`text.tip_words`).

## [0.6.1] - 2026-12-28

- A date printed right after a colon, as in "Date:31-12-2025", is found in the text. Such receipts were reported with
  "date: not in the text" although the date had been read correctly.

## [0.6.0] - 2026-12-27

- Receipts that are faded for the most part: print so pale that it was taken for paper is drawn again, as dark as the rest
  (new stage `pale_print`, in the profile `canon-p208ii`). Other pages stay exactly as they were.

## [0.5.0] - 2026-12-27

- Sounds for a person who looks at the scanner and not at the screen: a short ping when the paper has been read and the next
  receipt can be fed, a long, low pooong when something needs a look (`desktop.player`, off by default). They are computed;
  files of your own can be used instead (`desktop.good_sound`, `desktop.trouble_sound`).

## [0.4.2] - 2026-12-27

After a pile of 55 receipts and invoices:

- A sheet that was fed on its side is turned upright also if it holds a table: scraps of its lines were read with some
  confidence, so the sideways positions were not tried (`orientation.sideways_share`).
- An empty back is left out although a crease, a tear or the shadow of the paper's edge is seen on it
  (`blank.line_length_mm`, `blank.line_width_mm`).
- "The cover is open" is a message of its own (`capture.cover_codes`), and "No paper" is only said if the scanner
  reports that (`capture.empty_codes`). Before, every unknown answer of the scanner was called "No paper".

## [0.4.1] - 2026-12-27

- `receiptscan reprocess` works again when installed from the package. Since 0.3.0 it ended with "BrokenProcessPool".

## [0.4.0] - 2026-12-27

- Finished pages can be compared with the untouched scan: print that the cleaning took away is put back, and a page that
  got grain is replaced by a gentler version. Arithmetic does most of it; a vision model decides about grain. Off by
  default, see [docs/stages.md](docs/stages.md#afterwards-did-the-cleaning-do-harm) (`[mend]`).

## [0.3.0] - 2026-12-27

After the first invoices of A4 size:

- Fields with a pale colour, as invoices have behind their table, become clean and white. Before, the grain of the colour
  was taken for faded print and made dark (`tone.darkest_tint`, `tone.tint_from`).
- Print on a grey bar stays readable: the bar is no longer made black in places (`clarify.bar_mm`).
- Punched holes become white, so an empty back with holes is left out (`paper.hole_spacing_mm`).
- A message says so if the scanner stopped before the paper ended, as it can with paper that went in askew
  (`paper.end_visible`, on for the Canon P-208II).
- Items without tax that make the total together with the tax are no longer doubtful.

## [0.2.0] - 2026-12-27

- PDF files can be made searchable, by tesseract or by an AI service of your choice, which also finds shop, date, items,
  total and tax. Off by default. See [docs/text.md](docs/text.md).
- Details that nothing confirms are marked as doubtful, and a message asks to look at the receipt if it is the total or
  the date.
- `receiptscan read` does the same for photos and for PDF files made of images.
- `receiptscan reprocess` adds text, too.
- The page is shown before the PDF is delivered, so reading the text delays nobody.
- `tools/score_readings.py` compares readers and models with what really stands on the receipts.
- Mended: a job could be done twice if a new scan got the name of one that was finished in the same second.
- New dependency: pikepdf (img2pdf brings it along on Debian and Ubuntu).

## [0.1.1] - 2026-12-26

After the first receipts scanned with the button:

- Yellowish stains are no longer taken for faded print and made black (`tone.stain_colour`).
- Very faded pages that were fed upside down are turned: the number of clear words now counts too
  (`orientation.turn_words`). Of 139 saved sides, 12 would have stayed upside down before, 1 does now.

## [0.1.0] - 2026-12-26

First version: scanning with retries and jam detection, job folders that survive a crash or a full disk, archive of the
untouched scans, eleven stages of image processing, PDF files, messages and a viewer on the desktop in English and Danish,
profiles for the Canon P-208II, a Debian package.
