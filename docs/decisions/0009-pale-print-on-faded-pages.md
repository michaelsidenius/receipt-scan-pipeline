# 9. Very pale print is drawn again on faded pages only

**Situation.** Old thermal paper fades unevenly. Some words are hardly darker than the paper, and the stage `tone`, which
makes creases, stains and grain white, took such words along. The text was found all the same, since it is read from the
untouched image, but nobody could read it in the PDF.

**Choice.** `tone` stays as strict as it was. A stage of its own, `pale_print`, first decides whether the page as a whole is
faded, and if so draws the pale letters again from a copy of the page before it became white. How dark they are is measured
in every place.

**Because** the tones of pale print and of creases, stains and print shining through are the same. Ways without a decision
about the page were tried first, and all of them made something worse: keeping more tones near faded print brought grain and
creases back on most of 149 pages; with limits for the size of the marks, their density and the paper still 53 pages
changed. What tells the pages apart is how much of their print is pale: 61-81 % on the six faded ones, at most 30 % on all
others with more than a few words.

**Result.** Six pages changed, 143 stayed the same to the last pixel. On the six, tesseract found 80 % of the words that were
read from the untouched images, instead of 69 %.

**Cost.** Single pale words on a page that is good otherwise are not improved. On a faded page, creases that look like letters
become darker with the print. The limit was set by six pages, so a new kind of paper may need another
(`pale_print.faded_page`); the log line of every page shows its value as `pale_percent`.
