#!/bin/bash
# Install an already-built runtime; never installs target packages or boot hooks.
set -euo pipefail
SOURCE=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd -P)
PREFIX=/media/internal/apps/scummvm
DATA=
while [ "$#" -gt 0 ]; do
    case "$1" in
        --prefix|--data-dir)
            [ "$#" -ge 2 ] || exit 2
            if [ "$1" = --prefix ]; then PREFIX=$2; else DATA=$2; fi
            shift 2 ;;
        *) echo 'Usage: install.sh [--prefix /media/internal/apps/scummvm] [--data-dir /persistent/scummvm]' >&2; exit 2 ;;
    esac
done
[ "$(id -u)" = 0 ] || { echo 'Run as root.' >&2; exit 1; }
validate_directory() {
    local directory=$1
    [[ "$directory" =~ ^/[a-zA-Z0-9_./-]+$ ]] && [[ "/$directory/" != *'/../'* ]] && [[ "/$directory/" != *'/./'* ]] && [[ "$directory" != *'//'* ]] || { echo 'Use absolute paths without spaces or dot components.' >&2; exit 2; }
    case "$directory" in /|/opt|/usr|/etc|/var|/home|/root|/mnt|/media|/media/internal|/media/internal/apps) echo 'Choose a dedicated ScummVM directory.' >&2; exit 2 ;; esac
}
for directory in "$PREFIX" "${DATA:-$PREFIX/userdata}"; do
    validate_directory "$directory"
done
check_internal_storage() {
    local directory=$1 role=$2 mount_source mount_type mount_options
    case "$directory" in /media/internal/*)
        [ "$(findmnt -rn -o TARGET -T /media/internal)" = /media/internal ] || {
            echo 'Internal storage is not mounted; refusing to install into the root overlay.' >&2; exit 1;
        }
        read -r mount_source mount_type mount_options <<< "$(findmnt -rn -o SOURCE,FSTYPE,OPTIONS -T /media/internal)"
        [[ "$mount_source" = /dev/* ]] && [[ ",$mount_options," = *,rw,* ]] &&
            [[ "$mount_type" != tmpfs && "$mount_type" != ramfs && "$mount_type" != overlay ]] || {
            echo 'Internal storage must be a writable disk mount.' >&2; exit 1;
        }
        if [ "$role" = runtime ] && [[ ",$mount_options," = *,noexec,* ]]; then
            echo 'Internal storage must allow execution of the runtime.' >&2; exit 1
        fi
        python3 - "$directory" <<'PY'
from pathlib import Path
import sys
if not Path(sys.argv[1]).resolve().is_relative_to(Path('/media/internal').resolve()):
    sys.exit('Installation path resolves outside internal storage.')
PY
        ;;
    esac
}
check_internal_storage "$PREFIX" runtime
if [ -e "$PREFIX" ] && [ ! -f "$PREFIX/.scummvm-gr2" ]; then
    echo 'Existing directory is not a ScummVM GR-2 installation.' >&2; exit 1
fi
if systemctl is-active --quiet scummvm-gr2.service; then echo 'Stop ScummVM before updating.' >&2; exit 1; fi
OWNER_UID=$(id -u gr2) || { echo 'The gr2 account must exist before installation.' >&2; exit 1; }
OWNER_GID=$(id -g gr2) || { echo 'Cannot determine the primary group for gr2.' >&2; exit 1; }
[ "$OWNER_UID" != 0 ] || { echo 'The gr2 account must not be root.' >&2; exit 1; }
ID=$(python3 "$SOURCE/bundle.py" verify "$SOURCE")
LD_LIBRARY_PATH="$SOURCE/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}" python3 "$SOURCE/runtime-check.py" "$SOURCE"
if [ -f "$PREFIX/data-dir" ]; then
    SAVED_DATA=$(cat "$PREFIX/data-dir")
    [ -z "$DATA" ] || [ "$DATA" = "$SAVED_DATA" ] || { echo 'Existing data path differs; migrate data explicitly before changing it.' >&2; exit 1; }
    DATA=$SAVED_DATA
fi
DATA=${DATA:-$PREFIX/userdata}
validate_directory "$DATA"
check_internal_storage "$DATA" data
mkdir -p "$PREFIX/releases" "$DATA/config" "$DATA/saves" "$DATA/games" "$DATA/cache" "$DATA/logs"
if [ ! -d "$PREFIX/releases/$ID" ]; then
    WORK=$(mktemp -d "$PREFIX/releases/.install.XXXXXXXX")
    trap 'rm -rf -- "$WORK"' EXIT
    cp -a "$SOURCE/." "$WORK/"
    mv "$WORK" "$PREFIX/releases/$ID"
    trap - EXIT
fi
ln -sfn "releases/$ID" "$PREFIX/.current-next"
mv -Tf "$PREFIX/.current-next" "$PREFIX/current"
for helper in launch-scummvm.sh start-gr2.sh restore-gr2.sh; do install -m 755 "$SOURCE/$helper" "$PREFIX/$helper"; done
if [ ! -e "$DATA/config/scummvm.ini" ]; then install -m 644 "$SOURCE/default-scummvm.ini" "$DATA/config/scummvm.ini"; fi
if [ -f "$SOURCE/default-input.json" ] && [ ! -e "$DATA/config/input.json" ]; then
    install -m 644 "$SOURCE/default-input.json" "$DATA/config/input.json"
fi
printf '%s\n' "$DATA" > "$PREFIX/data-dir"
touch "$PREFIX/.scummvm-gr2"
# Keep the installed tree accessible to gr2, including existing releases and
# userdata on reinstall. Do not follow game/data symlinks into other trees.
chown -hR -P -- "$OWNER_UID:$OWNER_GID" "$PREFIX"
case "$DATA" in
    "$PREFIX"|"$PREFIX"/*) ;;
    *) chown -hR -P -- "$OWNER_UID:$OWNER_GID" "$DATA" ;;
esac
echo "Installed to $PREFIX. Data: $DATA"
echo 'Installed files and directories are owned by gr2 and its primary group.'
echo 'Keep games, saves and configuration under the data directory; files in /tmp or the root overlay are volatile.'
