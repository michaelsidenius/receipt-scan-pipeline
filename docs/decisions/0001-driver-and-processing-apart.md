# 1. Driver and processing are two projects

**Situation.** Good receipts need a better light calibration in the scanner's driver and a lot of image processing.

**Choice.** The driver is a project of its own ([canon-p208ii-sane](https://github.com/michaelsidenius/canon-p208ii-sane)).
This program starts a command and reads the files it writes.

**Because** the two have nothing in common: C inside SANE under the GPL and for one model, against image processing that is
useful with any scanner. Each can be tested, installed and replaced without the other.

**Cost.** Two packages to install, and one number to keep in step: the tone of the background (`paper.background`).
