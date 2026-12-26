# 2. Python with numpy instead of a shell script with ImageMagick

**Situation.** The first version was a shell script of 700 lines around ImageMagick. It worked, but took 10-20 seconds per
receipt, and every new idea made it harder to change.

**Choice.** A Python package. Images are numpy arrays; every step is a function in its own file.

**Because** steps can use what others have found (where the paper is, what the other side shows), they can be tested one by
one, and nothing is written to disk and read again in between. The same work takes about 3 seconds.

**Cost.** A few packages of the distribution. No packages from elsewhere, so nothing has to be updated by hand.
