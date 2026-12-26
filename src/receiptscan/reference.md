# Configuration

This page is made by `receiptscan config reference`; do not edit it by hand.

Settings are read from `/etc/receiptscan/config.toml`, or from the file named by `--config` or by the environment
variable `RECEIPTSCAN_CONFIG`. A file needs only the settings that differ:

```toml
profile = "canon-p208ii"        # receiptscan config profiles lists them

[folders]
output = "/srv/paperless/consume"
archive = "/srv/scans/raw"

[processing]
languages = "dan+eng"
```

Later sources win: the defaults below, the scanner profile, the configuration file, and
`--set section.name=value` on the command line. `receiptscan config check` finds mistakes, and
`receiptscan config show` prints every value in use.

Tones are numbers from 0 (black) to 1 (white). Lengths are in millimetres on the paper, so they are right for
every resolution.
