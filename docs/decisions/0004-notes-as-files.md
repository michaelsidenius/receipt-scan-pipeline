# 4. Notes to the desktop are files

**Situation.** The button is handled by a system service. It cannot open windows or show messages in somebody's session.

**Choice.** The scanning part writes small files into a folder; a systemd unit of the user watches it and starts the
desktop part, which shows them, deletes them, and ends.

**Because** nothing runs while nothing is scanned, no rights to the desktop have to be given to a service, and several
users or none at all can be served. The unit looks for existing files (`PathExistsGlob`), not for changes, so that no
note is missed while another is being shown.

**Cost.** Notes that nobody reads stay until the next scan, which deletes those older than 10 minutes.
