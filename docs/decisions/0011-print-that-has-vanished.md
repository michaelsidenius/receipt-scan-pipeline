# 11. A page that looks blank is drawn again if words can be read there

**Situation.** Some thermal paper fades until nobody sees any print. The scanner still does: the letters are 2-6 % darker than the
paper. `tone` made such pages white, `blank` then left the front out as empty, and the PDF showed a white page or only the
back with its advertisements. `pale_print` does not help, because it compares with the print of the page that is still black.

**Choice.** A stage `vanished` between `tone` and `blank`. It looks only at sides that have next to no print, takes everything
darker than the paper around it and narrower than a stroke, and draws it black. The result counts only if tesseract reads at least ten
clear words in it (`vanished.words`), and if it looks more like a front than a side that has print.

**Because** at this strength nothing in the tones tells print from the grain of the paper: on 140 empty backs, the marks were as
strong as those of the vanished receipts. What tells them apart is whether they are letters. On backs that were really empty,
tesseract found at most 6 clear words; on the vanished fronts 14 to 29.

The comparison with the other side is needed because some backs have small print in pale grey, which can be read well. They were
left out before, and are still.

**Result.** Of 68 scans, the three vanished receipts changed, all others stayed the same to the last pixel. Two of the three
could be read nearly completely, the third in part.

**Cost.** Up to two seconds for a sheet with an empty side. On a page that is brought back, grain and folds are seen, too: a
receipt that can be read with some dirt is better than a clean white page. A vanished receipt with fewer than ten readable words stays
white.
