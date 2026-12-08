#!/bin/bash
# Create a new manifested release from the installed runtime and current input code.
set -euo pipefail
SOURCE=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd -P)
[ "$#" = 2 ] && [ "$1" = --prefix ] || { echo 'Usage: update-input.sh --prefix /media/internal/apps/scummvm' >&2; exit 2; }
PREFIX=$2
[[ "$PREFIX" =~ ^/[a-zA-Z0-9_./-]+$ ]] && [[ "/$PREFIX/" != *'/../'* ]] && [[ "/$PREFIX/" != *'/./'* ]] && [[ "$PREFIX" != *'//'* ]] || exit 2
[ "$(id -u)" = 0 ] || { echo 'Run as root.' >&2; exit 1; }
[ -f "$PREFIX/.scummvm-gr2" ] && [ -x "$PREFIX/current/bin/scummvm" ] || { echo 'Install a runtime first.' >&2; exit 1; }
if systemctl is-active --quiet scummvm-gr2.service; then
    echo 'Save your game and stop ScummVM before updating input support.' >&2; exit 1
fi
python3 "$SOURCE/tools/bundle.py" verify "$PREFIX/current"
WORK=$(mktemp -d "$PREFIX/releases/.input.XXXXXXXX")
trap 'rm -rf -- "$WORK"' EXIT
# Share unchanged immutable runtime files on the same filesystem. Copying the
# entire runtime twice can exhaust the instrument's RAM-backed root overlay.
# Every file replaced below is unlinked first, preserving the original release.
cp -al "$PREFIX/current/." "$WORK/"
# Prevent imported Python caches from becoming part of the sealed release.
find "$WORK" -type d -name __pycache__ -prune -exec rm -rf -- {} +
for helper in "$SOURCE"/target/*; do
    [ -f "$helper" ] || continue
    rm -f "$WORK/$(basename "$helper")"
    install -m 755 "$helper" "$WORK/"
done
rm -f "$WORK/gr2_hardware.py" "$WORK/gr2-cm4-profile.json" "$WORK/default-input.json" "$WORK/bundle.py" \
    "$WORK/manifest.json" "$WORK/bundle-id"
install -m 644 "$SOURCE/hardware/gr2_hardware.py" "$WORK/gr2_hardware.py"
install -m 644 "$SOURCE/hardware/gr2-cm4-profile.json" "$WORK/gr2-cm4-profile.json"
install -m 644 "$SOURCE/config/input.json" "$WORK/default-input.json"
install -m 755 "$SOURCE/tools/bundle.py" "$WORK/bundle.py"
python3 "$WORK/bundle.py" seal "$WORK"
ID=$(python3 "$WORK/bundle.py" verify "$WORK")
if [ ! -d "$PREFIX/releases/$ID" ]; then mv "$WORK" "$PREFIX/releases/$ID"; fi
# The installer finds the already prepared release and does not copy it again.
bash "$PREFIX/releases/$ID/install.sh" --prefix "$PREFIX"
