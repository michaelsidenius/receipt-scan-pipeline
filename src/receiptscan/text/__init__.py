"""Reading what is printed on a receipt: its text, and shop, date and amounts as data.

========== ==================================================================
model      what is passed around: pages, spans of text, details, doubts
readers/   one file per way to read a page (a local program, an AI service)
service    asking an AI service, with retries
answers    what comes back from a model, also if it is damaged
values     dates and amounts as they are printed
layout     pieces of text into lines
checks     which details can be trusted
layer      invisible text over the pages of a PDF
recognise  the order of all this
========== ==================================================================

Nothing in here knows about scanners, folders or the desktop.
"""
