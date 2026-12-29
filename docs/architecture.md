# Architecture

## The parts

```mermaid
flowchart LR
    button([Scan button]) --> scanbd[scanbd<br>or any other trigger]
    scanbd --> cli

    subgraph program[receiptscan]
        cli[cli<br>commands] --> workflow
        workflow[workflow<br>the order of things] --> capture
        workflow --> job
        workflow --> pipeline
        workflow --> text[text/*<br>who reads, checks,<br>text in the PDF]
        cli --> files[files<br>receipts that are files]
        cli --> renaming[renaming<br>PDF files of earlier scans]
        renaming --> naming
        renaming --> text
        workflow --> naming[naming<br>what a file is called]
        files --> text
        workflow --> mend[mend<br>did the cleaning<br>do harm?]
        mend --> text
        workflow --> pdf
        workflow --> originals[originals<br>the untouched page<br>as a layer or a PDF]
        cli --> originals
        originals --> archive
        originals --> pipeline
        originals --> pdf
        workflow --> delivery
        workflow --> archive[archive<br>untouched scans]
        cli --> archive
        workflow --> events
        pipeline --> stages[stages/*<br>one file each]
        pipeline --> ocr
        text --> ocr
        settings[settings<br>profiles/*] -.-> workflow
    end

    capture --> scanimage[scan program<br>such as scanimage]
    scanimage --> scanner[(Scanner)]
    text -.-> service[AI service<br>only if chosen]
    job --> spool[(work folder)]
    delivery --> output[(output folder)]
    archive --> scans[(archive folder)]
    events --> notes[(notes)]
    notes --> desktop[desktop<br>messages/*]
    desktop --> screen([Viewer, messages, sounds])
```

| Module | Its one job | Knows nothing about |
|---|---|---|
| `settings` | every value that can be changed: meaning, limits, sources | what the values are used for |
| `capture` | run the scan program, try again, tell a jam from an empty feeder, notice a cancelled scan | images |
| `job` | one folder per scan; complete or not, one process each, attempts | what is done with it |
| `pipeline`, `stages/` | images in, better images out | files, folders, scanners, desktop |
| `ocr` | words and where they are, through tesseract | receipts |
| `text/` | what stands on the pages, what is doubtful, and the text in the PDF | scanners, folders, desktop |
| `mend` | finds harm that the stages did to a page, and mends it | which stage it was |
| `files` | receipts from images and PDF files | how they are read |
| `pdf` | pages into one file, and more content over them | where it goes |
| `originals` | the page as the scanner saw it: a layer in the PDF, or a PDF of its own | what the stages do |
| `naming` | the name of a finished file, safe whatever the receipt says | where the file goes |
| `renaming` | gives PDF files that were delivered before the names wanted now | images |
| `archive` | keeps untouched scans and finds them again | what is made of them |
| `delivery` | a file appears whole or not at all, and never replaces another by accident | its contents |
| `events` | short notes from the scanning part to the desktop part | how they are shown |
| `desktop`, `messages/` | viewer and one message at a time, in the language of the user; which event has which sound | scanning |
| `sounds` | computes a ping and a pooong | when they are played |
| `workflow` | the order of all this, and what happens when a step fails | details of any step |
| `cli` | commands, options, log, exit codes | |

The scanner's driver is not part of this program. The link between the two is a command and the files it writes, so either
can be replaced ([decision 1](decisions/0001-driver-and-processing-apart.md)).

## One receipt

```mermaid
sequenceDiagram
    actor You
    participant B as scan button (scanbd)
    participant S as receiptscan scan
    participant P as same program, in the background
    participant D as desktop part

    You->>B: press
    B->>S: start
    S->>S: new job folder
    loop while the scanner answers "invalid argument", up to 15 times
        S->>S: run the scan program
    end
    S->>S: write scan.json: the job is complete
    S->>D: note: the next receipt can be fed (ping)
    S->>P: hand over
    S-->>B: done, the next receipt can be scanned
    P->>P: claim the job (lock)
    P->>P: copy to the archive
    P->>P: stages, one sheet after the other
    P->>P: make the PDF, with the untouched pages as a hidden layer if wanted
    P->>D: PDF to look at, and a note
    opt a reader is chosen
        P->>P: read the text, check it
        P->>P: mend pages that lost print or got grain
        P->>P: put the text into the PDF
    end
    P->>P: PDF into the output folder, named after date and shop if wanted
    P->>D: note, if total or date is doubtful
    P->>P: delete the job folder, then look for others that wait
    D->>You: open the PDF, show a message or play a sound, as soon as a note comes
```

## The life of a job

```mermaid
stateDiagram-v2
    [*] --> Scanning: folder made
    Scanning --> [*]: nothing scanned
    Scanning --> Waiting: scan.json written
    Scanning --> Failed: interrupted, found an hour later
    Waiting --> Processing: lock taken
    Processing --> [*]: PDF delivered, folder deleted
    Processing --> Waiting: error or crash, fewer than 3 attempts
    Processing --> Failed: third error
    Failed --> Waiting: moved back by hand
```

A job that waits is taken up by the next scan or by `receiptscan process`. The lock belongs to the process, so it is gone
when the process is. If the computer stops between delivery and deletion, the PDF is made twice under two names: better
than not at all.

## The images

```mermaid
flowchart LR
    pages[page files] --> sheets[sheets with two sides]
    sheets --> paper --> shine_through --> tone --> vanished --> blank --> clarify --> pale_print --> straighten --> trim --> orientation --> order --> logo_back
    logo_back --> kept[pages of the PDF]
```

The order matters. Shine-through can only be measured while both sides lie exactly over each other, so before anything is
turned. Empty sides are dropped early, which saves time. Print is made clear before it is read. What each stage does is
in [stages.md](stages.md).

After the first stage bare paper has one fixed tone (`PAPER_LEVEL`), so all later stages can use the same limits for every
scanner. Sizes in settings are millimetres on paper.

Every side has images that are turned and cut together (`Side.reshape`): `image`, which the stages clean, and
`natural`, which keeps the tones of the scanner. The PDF shows the first; models for reading get the second. Between `tone`
and the first stage that moves the page there is a third, `evened`: the page as it was before nearly white became white,
for `vanished` and `pale_print`. On a page that looked blank, `vanished` replaces `natural`, too, because a model cannot read
there either. `original` is what `natural` was before that: nothing replaces it, and people see it who ask for the paper itself
([decision 12](decisions/0012-the-original-in-the-pdf.md)).

## The text

```mermaid
flowchart LR
    pages[pages] --> recognise
    subgraph text[receiptscan.text]
        recognise[recognise<br>first reader that can] --> readers
        readers --> tess[readers/tesseract]
        readers --> ai[readers/ai]
        ai --> service[service<br>https, key, attempts]
        ai --> answers[answers<br>JSON into data]
        answers --> values[values<br>dates, amounts]
        recognise --> checks[checks<br>doubts]
        checks --> values
        checks --> layout
        layer --> layout
        layer[layer<br>text into the PDF]
        layout[layout<br>pieces into lines]
    end
    recognise --> layer
    tess --> ocr
    service -.-> models[(two vision models)]
```

| Module in `text/` | Its one job |
|---|---|
| `model` | what is passed around: pages, pieces of text with their places, details, doubts |
| `recognise` | the first reader in the list that succeeds, then the checks |
| `readers/` | one file per way to read; found by name, as the stages are |
| `service` | one question to an AI service: key, time limit, further attempts |
| `answers` | what a model wrote into data, also if it was cut off or repeats itself |
| `values` | dates, times and amounts as shops print them |
| `checks` | which details a person should look at |
| `layout` | pieces of text into lines |
| `layer` | invisible text over the pages of a PDF |

How to use it is in [text.md](text.md), why it is done this way in [decision 7](decisions/0007-reading-text.md).

## What it relies on

numpy, SciPy and Pillow for images, img2pdf for the PDF, pikepdf for the text and the layer in it, tesseract for text; all from the
distribution. AI services are asked with Python's own `urllib`. Notes to the
desktop are files, not D-Bus, because the button's service runs outside the desktop session
([decision 4](decisions/0004-notes-as-files.md)).

## Security

- There is no network connection and no secret unless the reader `ai` is chosen. Then the images go to the address in
  `ai.url` and nowhere else: https only (http on the computer itself), redirections are not followed, and the key, which is
  in a file of its own, is never shown, not even if the service repeats it in an error.
- The answers of a model are data like any other: length and kind are checked, control characters are removed, and nothing
  in them can become a command, a file name or a part of the PDF other than text.
- The log says how much was read and what is doubtful, but nothing that stands on a receipt.
- Programs are started with a list of arguments, never through a shell. File names, texts and device names are data.
- Everything read from a folder that others can write to is checked: page names in `scan.json` cannot lead out of the
  folder, damaged notes are dropped.
- Scans can be private: the folders of the package are closed to everybody outside the group `scanner`.
- The installed program does not load Python modules from the current folder or a home folder (`python3 -I`).
