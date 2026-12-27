# 7. Reading text with two models that check each other

**Situation.** The PDF files were images. tesseract reads new receipts well, but loses every tenth amount and every third
date on faded ones, and cannot say which number is the total. Vision models read nearly everything, but they seldom say
"I cannot read this": they write a number that looks right.

**Choice.**

- One model copies the text with its positions, another one finds the details, and neither sees the answer of the other.
  What both read, or what the arithmetic of the receipt confirms, counts as certain. The rest is a *doubt* that a person
  is asked to look at.
- The models only copy. Dates are asked for as printed, and this program works out what they mean; sums and tax rates are
  calculated here, too.
- The models get the image with the scanner's own tones, tesseract the cleaned one.
- Any service with the usual chat protocol can be used, or a server on the computer itself. No service is built in, and
  nothing is sent anywhere unless `text.readers` says so.
- It is part of this project, as the package `receiptscan.text`, and not a project of its own.

**Because**

- on 33 scans the text had all 97 amounts (tesseract: 89), and the details all 33 totals. The best model for the text was
  poorer at the details, and the best one for the details was useless at positions, so one model for both would have
  been worse as well as unchecked.
- asked for a finished date, models sometimes took the first number of "21 10 26" for the year. Asked for what is printed,
  they cannot.
- cleaning makes print clear for tesseract, but takes away what is left of very faded strokes, which the models can use.
- settings, command line, messages, packaging and tests are the same as for the rest. A second project would have had to
  copy them. The package knows nothing about scanners, so it can still be taken out.

**Cost.** The images leave the computer if a rented service is chosen. A receipt takes 4-18 seconds more, after it was
shown. Answers vary a little from run to run. If both models misread a damaged digit in the same way, nobody notices.

**Tried and left out.** Letting a text-only model find the details in the text of the first one: no better, and the
second reading of the image is lost, which is the check. Larger models: no better on receipts. One question for both text
and details: answers got longer, slower and were cut off more often.
