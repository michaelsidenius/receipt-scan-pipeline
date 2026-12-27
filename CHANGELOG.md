# Changelog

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
