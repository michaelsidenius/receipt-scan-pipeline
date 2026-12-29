# receipt-scan-pipeline

Put a receipt into the scanner, press its button, and find a clean PDF a few seconds later: straight, trimmed, the right
way up, the front first, and readable even if the print has faded. For Linux.

![A scan and the page made from it](docs/example.png)

*A drawn receipt: as the scanner delivers it, and as it ends up in the PDF.*

What happens to each receipt ([details](docs/stages.md)):

- the paper is found, and both sides are lined up
- print that shines through from the other side is removed
- grey paper, creases and stains become white
- faded print becomes dark, also when only part of the receipt has faded
- a receipt that has faded until it looks blank is brought back, if words can still be found in it
- the page is straightened (up to 25°), trimmed, and turned the right way up
- the side with the amounts comes first; empty backs and backs with only logos are left out
- if you want: the text becomes searchable, and shop, date, items and total are found, by tesseract on your computer or by
  two vision models that check each other ([how](docs/text.md))
- if you want: finished pages are compared with the untouched scan, and what the cleaning damaged is mended
- if you want: the untouched page is in the PDF, too, as a layer that can be turned on

Scanning takes a few seconds and the rest happens in the background, so the next receipt can follow at once. Nothing is
lost if the disk is full or the computer is switched off: a scan is kept until its PDF is delivered.

**Status:** used daily with a Canon imageFORMULA P-208II on Ubuntu 24.04. Any scanner that a command such as
`scanimage` can read should work; it needs a [profile](docs/extending.md#another-scanner) with a few numbers.

## Install

Ubuntu 22.04 or later, or Debian 12 or later:

```bash
git clone https://github.com/michaelsidenius/receipt-scan-pipeline.git
cd receipt-scan-pipeline
scripts/package.sh                       # prints the path of a .deb
sudo apt install /path/to/receiptscan_*_all.deb
sudo apt install tesseract-ocr-dan       # text recognition for your language
```

For the Canon P-208II, install [canon-p208ii-sane](https://github.com/michaelsidenius/canon-p208ii-sane) too: with SANE's
own driver, pale print is lost before this program sees it.

Then follow [docs/usage.md](docs/usage.md): choose a profile and folders, connect the scan button, turn on messages on the
desktop.

## Use

```bash
receiptscan scan               # what the button does
receiptscan fine               # the next receipt is scanned at 600 dpi, for very faded ones
receiptscan process            # finish scans that were interrupted
receiptscan reprocess --output ~/again      # make PDFs again from the untouched scans, with today's settings
receiptscan original --output ~/shop receipt.pdf   # a PDF of the paper as it is, for a guarantee claim
receiptscan rename --dry-run ~/receipts/*.pdf   # names with date and shop for PDF files made before (see docs/text.md)
receiptscan read photo.jpg     # what stands on receipts that are files already (needs a reader, see docs/text.md)
receiptscan doctor             # is everything there?
receiptscan config show        # every setting in use
```

One setting can be changed for one run: `receiptscan --set trim.margin_mm=5 scan`.

## Documentation

- [Usage](docs/usage.md): set-up, the button, the desktop, what to do when something goes wrong
- [Configuration](docs/configuration.md): every setting
- [Stages](docs/stages.md): what is done to the image, and which settings to try
- [Text](docs/text.md): searchable PDF files, amounts and dates, AI services and privacy
- [Extending](docs/extending.md): another scanner, another stage, another reader, another language
- [Architecture](docs/architecture.md): the parts and how they work together
- [Decisions](docs/decisions/README.md): why it is built this way
- [Contributing](CONTRIBUTING.md) and [changes](CHANGELOG.md)

## Licence

[Apache License 2.0](LICENSE). The font for the invisible text is from the Tesseract project ([NOTICE](NOTICE)).
