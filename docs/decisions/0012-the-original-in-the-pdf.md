# 12. The untouched page is a hidden layer in the PDF, or a PDF of its own

**Situation.** The cleaned page is best for reading and for archives. But somebody may want to see the paper itself: a shop that is
asked to keep a guarantee, or a person who wonders whether a mark is print or a stain. The untouched scans are in the archive
folder, askew, sometimes upside down, on the background of the scanner, and not where the PDF is.

**Choice.** Two things that can be used apart from each other:

- `pdf.original_layer`: the page with the tones of the scanner lies over the cleaned one as a layer that is hidden at first.
- `receiptscan original`: makes a PDF from the archive that shows nothing but the paper, whole and in full quality.

**Other ways that were tried** on real receipts, with the size of the PDF without an original as 1:

| Way | Size | Why not |
|---|---|---|
| layer, JPEG quality 85 | 2.5 | chosen |
| more pages at the end | 2.5 | twice as many pages in every viewer and on every printout |
| untouched files as attachments | 9 | few programs show attachments, and the pages in them are askew |

**Because** the layer costs nobody anything who does not ask for it: poppler (Okular, Evince), pdf.js (Firefox), PDFium (Chrome),
MuPDF and Ghostscript all show the cleaned page at first. Okular, Evince, Firefox and Adobe Reader have a list of layers to turn
it on. Chrome and many programs on phones have none. So the PDF for a shop has no layer: it must work on any device at once.

Over, not under: the cleaned page stays an ordinary page to every program that knows nothing of layers, and one switch is enough.
`Side.original` is kept apart from `natural`, because `vanished` replaces that one with a drawing.

**Cost.** Files are two to three times as big, so the layer is off by default. It has the size of the cleaned page, where paper
without print around it is trimmed away; the PDF for a shop has all of the paper. A conversion to PDF/A, as document archives do for
a copy of their own, loses the layer: keep the file that was delivered. Sides that are left out of the PDF are in neither of the
two, only in the archive folder.
