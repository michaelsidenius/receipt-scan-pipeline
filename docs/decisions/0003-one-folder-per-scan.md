# 3. One folder per scan

**Situation.** Paper is scanned once and may be thrown away. The disk can be full, the output folder on a server that is
switched off, or two receipts can follow within seconds.

**Choice.** Every scan has its own folder with the images and a description that is written last. It is deleted only when
the PDF has been delivered.

**Because** the state is visible (`ls` shows it), survives everything but a broken disk, and needs no database and no
service that is always running. A lock on the folder keeps two processes apart and disappears with its owner.

**Cost.** Some disk writing, about 50 MB per receipt for a few seconds.
