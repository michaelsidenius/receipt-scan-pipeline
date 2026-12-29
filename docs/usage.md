# Usage

## Set-up

### 1. Who scans

The scan button is usually handled by a system service, `scanbd`, which runs as the user `saned`. Finished files and
messages are for you. The package therefore creates two folders for members of the group `scanner`:

| Folder | Contents |
|---|---|
| `/var/spool/receiptscan` | scans on their way; `failed/` holds those that could not be processed |
| `/var/lib/receiptscan` | notes for the desktop, the newest PDF, the request for a fine scan |

`saned` is a member already. Add yourself, then log out and in: `sudo adduser "$USER" scanner`

Without logging out, or if you do not want the group, give yourself access to the folder for notes only:

```bash
sudo setfacl -m "u:$USER:rwx" -m "d:u:$USER:rwX" /var/lib/receiptscan        # package acl
```

### 2. Configuration

```bash
sudo cp /usr/share/doc/receiptscan/examples/config.toml /etc/receiptscan/config.toml
sudoedit /etc/receiptscan/config.toml
sudo install -d -g scanner -m 2775 /srv/scans/raw         # the folders you wrote there
receiptscan config check
sudo -u saned receiptscan doctor                          # as the user who scans
```

The file has no secrets and must be readable for `saned` and for you. The key of an AI service, if you use one, has a file
of its own ([text.md](text.md)).

### 3. Try it without the button

`scanbd` holds the scanner, so stop it first:

```bash
sudo systemctl stop scanbd
sudo -u saned receiptscan --verbose scan --wait
sudo systemctl start scanbd
```

### 4. The button

```bash
sudo apt install scanbd
sudo install -m 755 /usr/share/doc/receiptscan/examples/scan-button.sh /etc/scanbd/scripts/receiptscan.sh
```

Then, in `/etc/scanbd`:

- put the action from `/usr/share/doc/receiptscan/examples/scanbd-action.conf` into `scanbd.conf`
- `dll.conf`: the driver of your scanner must be there, and `net` must not, or scanbd will talk to itself

`sudo systemctl enable scanbd && sudo systemctl restart scanbd`, and press the button.

### 5. Messages and preview

Every finished scan opens in your PDF viewer, and problems are shown as a message. For each user who wants that:

```bash
systemctl --user daemon-reload
systemctl --user enable --now receiptscan-desktop.path
```

- Another viewer: `desktop.viewer`, for example `["okular", "--unique", "{file}"]` to reuse one window. `[]` = none.
- Sounds: `desktop.player`, for example `["pw-play", "{file}"]`, or `paplay` or `aplay` on systems without PipeWire. A short ping means
  that the paper has been read and the next receipt can be fed. A long, low pooong means that something needs a look: a jam, no
  paper, an open cover, a cancelled scan, a receipt that was cut off, or a total or date that could not be read for certain; the message says
  what it is. Sounds of your own: `desktop.good_sound` and `desktop.trouble_sound`.
- Another language: `desktop.language`. By default that of the desktop, if there is a translation.
- Another folder for the notes than `/var/lib/receiptscan`: see the top of `receiptscan-desktop.path`.

## Scanning

- **Fine scan.** `receiptscan fine`, then scan within 15 minutes. That one scan is made at 600 dpi and takes a minute or
  two. Only worth it for faded print.
- **Too long.** A receipt that is longer than the scanner can read is cut off and jams. A message asks to fold it in the
  middle, print outward, and feed the fold first. The half that is upside down is turned by itself.
- **Cancel a scan by opening the cover**, for example when the paper goes in askew. No PDF is made, and a message says so. What
  the scanner had read is in the archive, if there is one. So wait for the ping before you open the cover; if you opened it
  too early, `receiptscan reprocess` makes the PDF. `capture.cancel_codes = []` uses whatever came instead.
- **Files are never overwritten.** If a name is taken, the new file is called `name_2.pdf`.
- **Names.** By default a file is named after the time of the scan. If the text is read, it can say what it is instead:
  [text.md](text.md#names-that-say-what-it-is).

## Text and amounts

Searchable text, and shop, date and amounts as data, need a few more settings: [text.md](text.md).

- **"Look at the receipt"** means that the total or the date could not be read with certainty. Only this one message
  comes, and nothing has to be done: the PDF is delivered.
- `receiptscan read` does the same for receipts that are files already, such as photos.

## Untouched scans

With `folders.archive` set, every scan is also kept as it came from the scanner. After an update, or with other settings,
all of them can be processed again:

```bash
receiptscan --set trim.margin_mm=3 reprocess --output ~/compare 20261224_183000
python3 tools/compare_results.py ~/before ~/compare      # from the source: what can be read in each
```

`reprocess` never writes to `folders.output`; look at the result first. The archive is not cleaned up by the program.

## Seeing the paper itself

The PDF shows the cleaned page. There are two ways to see what the receipt really looks like.

**In the PDF.** With this in the configuration, every new PDF has the untouched page as a hidden layer, exactly over the cleaned
one:

```toml
[pdf]
original_layer = true
original_title = "Original scan"      # what the viewer calls it
```

| Viewer | Where to turn it on |
|---|---|
| Okular, Evince, Adobe Reader | side panel, *Layers* |
| Firefox | sidebar, *Layers* |

Chrome and many programs on phones show the cleaned page and cannot turn layers on. Files become two to three times as big. PDF
files made before get the layer when their scans are processed again (see above).

**As a PDF of its own**, for example to show a receipt in a shop. It needs the archive:

```bash
receiptscan original --output ~/Desktop ~/receipts/2026-12-24-Bakery.pdf      # or the id of the scan
```

This one has no layers, so every program shows it, and the whole paper is there with its edges, in the best quality that the archive
has. The PDF may have been renamed in the meantime: its title says which scan it belongs to.

## When something goes wrong

`journalctl -t receiptscan` shows every scan: how often the scanner refused, what each stage found, where the PDF went.
`receiptscan --verbose` adds times and details.

| What you see | What to do |
|---|---|
| "The cover is open" | The scan program ended with code 8 (`capture.cover_codes`). Press the cover of the scanner down until it clicks |
| "The scanner refuses to scan" | Cut its power (USB cable) for 5 seconds. Another program may hold it: `systemctl status scanbd` |
| Nothing happens at the button | `journalctl -u scanbd`. Is the script executable, and `receiptscan config check` content? |
| "The scan could not be finished" | The reason is in the log, for example a full disk. The scan is tried again with the next one or with `sudo -u saned receiptscan process`, three times in all, then moved to `failed/`. To try again: move it back to the folder above |
| A page is missing | The log says why it was left out: `left out: empty` or `only logos`. See `blank` and `logo_back` in [stages.md](stages.md) |
| Bad text recognition, pages upside down | Is your language in `processing.languages`, and its package installed? `receiptscan doctor` |
| No text in the PDF | `receiptscan doctor` tries every reader in `text.readers`; the log says why one failed |
| No messages on the desktop | `systemctl --user status receiptscan-desktop.path`; can you write to `/var/lib/receiptscan`? |

## Remove

`systemctl --user disable --now receiptscan-desktop.path`, put the old script back in `/etc/scanbd`, then
`sudo apt purge receiptscan`. Scans in `/var/spool/receiptscan` and your own folders stay.
