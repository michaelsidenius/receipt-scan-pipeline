"""Turns scans of receipts into straight, clean PDF files.

The parts, in the order a receipt passes them:

``capture``   reads the paper by running a scan program
``job``       keeps a scan and everything known about it in one folder until it is delivered
``pipeline``  sends every sheet through the stages in ``stages``
``pdf``       puts the finished pages into one file
``delivery``  hands that file over to a folder that other programs watch
``desktop``   shows the result and any message to the person at the scanner, with a sound if wanted

``settings`` holds every value that can be changed. ``cli`` is the command line.
"""

__version__ = "0.11.0"
