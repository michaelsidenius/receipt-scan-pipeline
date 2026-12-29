# Text, shop, date and amounts

Without further settings the PDF files are images. With a *reader* they can be searched, text can be copied out of them,
and a program such as Paperless-ngx finds text in them that is there already. The best reader also finds shop, date,
items, total and tax.

| Reader | Finds | Needs | The images |
|---|---|---|---|
| `tesseract` | text | tesseract and your language, as for turning pages | stay on the computer |
| `ai` | text, and the details as data | vision models of a service, or of a server of your own | go to that service |

Both are off by default. The text is added after the page was shown, so nobody waits for it. If the reader cannot do it,
the next one in the list is asked; if none can, the PDF is delivered without text.

## Tesseract

```toml
[processing]
languages = "dan+eng"

[text]
readers = ["tesseract"]
```

## An AI service

Any service or program with OpenAI's chat protocol will do, for example a rented one, or `llama.cpp`, `vLLM` or Ollama on a
computer of your own. The program asks two questions at the same time, best to two different models:

1. `lines_model` copies all text and says where on the page it stands. The model must see images and know positions: a
   grid from 0 to 1000 across and down the image, as Qwen's models use.
2. `details_model` finds shop, date, items, total and tax. It never sees the answer to the first question.

```toml
[text]
readers = ["ai", "tesseract"]              # tesseract steps in when the service does not answer

[ai]
url = "https://inference.example/v1"
key_file = "/etc/receiptscan/ai-key"       # "" for a server without a key
lines_model = "Qwen/Qwen4-35B-A3B"
lines_effort = "none"
details_model = "zai-org/GLM-5.3-Flash"
details_effort = "low"
```

The key is in a file of its own, never in the configuration. The user who scans must be able to read it, others not:

```bash
sudo install -m 640 -g scanner /dev/null /etc/receiptscan/ai-key
sudoedit /etc/receiptscan/ai-key                    # the key and nothing else
sudo -u saned receiptscan doctor                    # asks the service for its models, which costs nothing
```

**Privacy.** The images go to the service with everything on them: shops, times, habits, and usually the last digits of a
card. Choose one whose terms you accept, or a server of your own. The key is sent to the address in `url` and nowhere
else, only over https (http is allowed on the computer itself), and never appears in messages or the log. Neither does
anything that stands on a receipt, unless you want it [in the names of the files](#names-that-say-what-it-is). If `mend.model` is set, pages that may have been damaged by the cleaning are sent to
the same service a second time ([why](stages.md#afterwards-did-the-cleaning-do-harm)).

## What you get

- The PDF with invisible text in the right places. The image in it does not change.
- `receipt_<id>.text.json` in `folders.archive`, if `text.save_data` is on:

```json
{
 "reader": "ai",
 "details": {"merchant": "NORDLYS BOGHANDEL", "date": "2026-12-24", "time": "12:34", "currency": "DKK",
             "items": [{"text": "Roman", "amount": "189.95"}], "total": "273.45", "vat": "54.69"},
 "doubts": [{"detail": "date", "reason": "not in the text"}],
 "pages": [{"text": "NORDLYS BOGHANDEL\n...", "spans": [["NORDLYS BOGHANDEL", [0.1, 0.06, 0.7, 0.09]]]}]
}
```

Amounts are texts, so that no program rounds them. The numbers of a span are left, top, right and bottom as parts of the
page. Only the most useful fields are shown here.

### Names that say what it is

```toml
[pdf]
name = "{date}-{merchant}"                    # 2026-12-24-Nordlys Boghandel.pdf
no_date = "undated"                           # undated-Nordlys Boghandel.pdf, also if the date is doubtful
no_merchant = "receipt"                       # 2026-12-24-receipt.pdf
name_if_unknown = "receipt_{id}"              # neither is known: named after the time of the scan
merchants = ["Nordlys Boghandel", "Bakery"]   # one name for NORDLYS BOGHANDEL, Nordlys Boghandel Odense, ...
```

The date is the one on the receipt. Of short dates such as 24/05/17 the first number is the day, but on receipts
in the money of countries that write the year first, such as Hungary or Sweden, it is the year.

Two receipts of one shop and day become `name.pdf` and `name_2.pdf`. Names in capitals are written like `Nordlys Boghandel`, short ones such as IKEA stay, and characters that are not allowed in file names on
some system are left out. The PDF still opens at once, under the name of its scan; the new one is known a few seconds later.

Whatever a file is called, the title inside the PDF is the id of its scan, so the untouched scan and the data can always be
found. That is also how files from before get such names, without reading anything again:

```bash
receiptscan rename --dry-run -- /srv/paperless/consume/*.pdf > names.txt   # old -> new; without --dry-run it is done
```

The names also appear in the log, and there they tell who can read it where you shopped and when.

## Refunds and tips

- **A refund** has negative amounts. A card slip for goods that were taken back often shows only the word for it, alone on
  a line or in front of the total, where "purchase" stands otherwise: `text.refund_words`.
- **A tip** that the receipt adds after the items (`text.tip_words`) is in the total, but it is not missed among the items,
  and there is no tax on it.

## Doubts

A model that cannot read a number often writes one that looks right. So nothing it says is believed because it says so:

| Reason | Meaning |
|---|---|
| `missing` | the model says that it is not there, or cannot be read |
| `not in the text` | the other model read something else. Not reported for a total that several items make |
| `items and total do not add up` | an item was missed or misread. Items without tax, as on invoices, are fine if they make the total together with the tax |
| `does not fit a tax rate` | the tax is close to that of a rate in `text.tax_rates`, but not right |
| `in the future`, `too old` | the date cannot be right |

If the total or the date is doubtful, a message on the desktop asks to look at the receipt (`text.message`).

What this cannot find: a digit that is so damaged that both models see the same wrong one. That happened with faded print
that the scanner's driver had already broken up, and it looks wrong to a person, too.

## Receipts that are files already

```bash
receiptscan read photo.jpg                                   # shows the data
receiptscan read --output ~/searchable -- ~/old-scans/*.pdf   # searchable copies, and the data as JSON
```

Images and PDF files with one image per page are read; the pages must be the right way up. The files themselves are never
changed. For scans in the archive use `receiptscan reprocess`, which goes back to the untouched scan.

## How good is it?

Measured in December 2026 on 33 scans of 16 receipts, new and faded, whose values were read by eye. *Amounts*: how many of
all printed prices, totals and taxes are in the text.

| Reader | Amounts | Total | Date | Time per receipt |
|---|---|---|---|---|
| `tesseract` | 89 of 97 | 31 of 33 | 23 of 33 | below 1 second |
| `ai`, models as above | 97 of 97 | 33 of 33 | 29 of 33 | 4-18 seconds |

The four dates that are missing are those of one receipt on which the date has faded away; they were reported as missing,
not guessed. In 47 scans made with a driver that loses pale print, a few dates and totals were wrong without a doubt.
At the prices of a rented service a receipt cost about 0.002 EUR, tax included.

**Which models suit your receipts?** Write down what stands on some of them and compare:

```bash
receiptscan --set ai.details_model=one read --output one -- *.pdf
receiptscan --set ai.details_model=another read --output another -- *.pdf
python3 tools/score_readings.py truth.json one another        # from the source; --help shows the form of truth.json
```

It also lists the errors that nobody would have noticed, which matter most. The answers of a model vary a little from one
run to the next, so do not decide on one receipt. The questions can be changed too: `ai.lines_question` and
`ai.details_question` name files to use instead of those in `src/receiptscan/text/prompts/`.
