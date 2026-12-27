#!/bin/bash
# package.sh - make a Debian package.
#
# Usage: scripts/package.sh [folder for the package]     default: $BUILD_DIR, or ~/.cache/receipt-scan-pipeline/dist
#
# The program goes to /usr/share/receiptscan, away from the Python modules of the system.
set -euo pipefail
root=$(cd -- "$(dirname -- "$0")/.." && pwd)
dist=${1:-${BUILD_DIR:-$HOME/.cache/receipt-scan-pipeline/dist}}
mkdir -p -- "$dist"
work=$(mktemp -d -- "$dist/work.XXXXXX")
trap 'rm -rf -- "$work"' EXIT
chmod 755 -- "$work"
tree="$work/root"
doc="$tree/usr/share/doc/receiptscan"
version=$(sed -n 's/^__version__ = "\(.*\)"$/\1/p' "$root/src/receiptscan/__init__.py")
[ -n "$version" ] || { echo "no version in __init__.py" >&2; exit 1; }

install -d -- "$tree"/{DEBIAN,etc/receiptscan,usr/bin,usr/lib/systemd/user,usr/lib/tmpfiles.d,usr/share/receiptscan} \
    "$doc/examples"
(cd -- "$root/src" && find receiptscan -type f ! -path '*/__pycache__/*' -print0 |
    tar --null --create --no-recursion --files-from=- ) | tar --extract --directory="$tree/usr/share/receiptscan"
find "$tree/usr/share/receiptscan" -type d -exec chmod 755 -- {} +
find "$tree/usr/share/receiptscan" -type f -exec chmod 644 -- {} +
install -m 755 -- "$root/packaging/receiptscan" "$tree/usr/bin/receiptscan"
install -m 644 -- "$root"/packaging/systemd/* "$tree/usr/lib/systemd/user/"
install -m 644 -- "$root/packaging/tmpfiles.conf" "$tree/usr/lib/tmpfiles.d/receiptscan.conf"
install -m 644 -- "$root"/packaging/examples/* "$doc/examples/"
install -m 644 -- "$root/README.md" "$root"/docs/*.md "$doc/"
cat -- "$root/NOTICE" "$root/LICENSE" > "$doc/copyright"
chmod 644 -- "$doc/copyright"
gzip -9n < "$root/CHANGELOG.md" > "$doc/changelog.gz"
chmod 644 -- "$doc/changelog.gz"

size=$(du -sk --exclude=DEBIAN -- "$tree" | cut -f1)
cat > "$tree/DEBIAN/control" <<CONTROL
Package: receiptscan
Version: $version
Architecture: all
Maintainer: Michael Sidenius <2191937+michaelsidenius@users.noreply.github.com>
Installed-Size: $size
Depends: python3 (>= 3.10), python3-numpy, python3-pil, python3-scipy, python3-img2pdf, python3-pikepdf, python3-tomli | python3 (>= 3.11), tesseract-ocr, sane-utils
Recommends: canon-p208ii-sane, scanbd, libnotify-bin, libglib2.0-bin
Section: graphics
Priority: optional
Homepage: https://github.com/michaelsidenius/receipt-scan-pipeline
Description: turns scanned receipts into clean PDF files
 Scans at the press of a button, then straightens and trims the pages, removes
 print shining through from the other side, makes faded print readable, turns
 pages the right way up, leaves out empty backs, and puts one PDF per receipt
 into a folder, for example for Paperless-ngx. If wanted, the text is made
 searchable and shop, date and amounts are found, by tesseract or by vision
 models of an AI service of your choice.
CONTROL
cat > "$tree/DEBIAN/postinst" <<'SCRIPT'
#!/bin/sh
set -e
if [ "$1" = configure ]; then
    python3 -I -m compileall -q /usr/share/receiptscan || true
    if command -v systemd-tmpfiles >/dev/null; then
        systemd-tmpfiles --create receiptscan.conf || true
    fi
fi
SCRIPT
cat > "$tree/DEBIAN/prerm" <<'SCRIPT'
#!/bin/sh
set -e
find /usr/share/receiptscan -type d -name __pycache__ -prune -exec rm -rf -- {} +
SCRIPT
chmod 755 -- "$tree/DEBIAN/postinst" "$tree/DEBIAN/prerm"
(cd -- "$tree" && find usr -type f -exec md5sum -- {} + > DEBIAN/md5sums)

package="$dist/receiptscan_${version}_all.deb"
dpkg-deb --root-owner-group --build "$tree" "$package" >/dev/null
echo "package: $package"
