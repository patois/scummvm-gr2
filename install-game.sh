#!/bin/bash
# Validate/unpack on the host; transfer only into an existing games directory.
set -euo pipefail
HERE=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
usage() {
    cat <<'USAGE'
Usage: install-game.sh ARCHIVE [--name SUBDIR] [--host IP] [--port PORT]
                       [--yes|-y]
                       [--prefix /media/internal/apps/scummvm] [--user gr2]
                       [--identity KEY] [--known-hosts FILE]

Defaults: host 10.55.0.1, port 22. Supports ZIP and tar (.gz/.bz2/.xz) archives.
Suggests and uses an archive-derived subdirectory; override it with --name.
Reads the installed data-dir to find games/. Never creates games/ or overwrites
an existing game. Unpacks locally; requires local temporary space for game data.
Prompts before connecting; --yes skips confirmation.
USAGE
}
case "${1:-}" in --help|-h) usage; exit 0 ;; '') usage >&2; exit 2 ;; esac
ARCHIVE=$1; shift
HOST_ARG=10.55.0.1
PORT_ARG=22
NAME=
TRANSPORT_ARGS=()
while [ "$#" -gt 0 ]; do
    case "$1" in --yes|-y) TRANSPORT_ARGS+=("$1"); shift; continue ;; esac
    [ "$#" -ge 2 ] || { echo "Missing argument: $1" >&2; exit 2; }
    case "$1" in
        --host) HOST_ARG=$2 ;;
        --port) PORT_ARG=$2 ;;
        --name) NAME=$2 ;;
        --prefix|--user|--identity|--known-hosts) TRANSPORT_ARGS+=("$1" "$2") ;;
        *) echo "Unknown option: $1" >&2; exit 2 ;;
    esac
    shift 2
done
. "$HERE/host/common.sh"
parse_args "$HOST_ARG" "$PORT_ARG" ${TRANSPORT_ARGS[@]+"${TRANSPORT_ARGS[@]}"}
[ -f "$ARCHIVE" ] || { echo "Archive not found: $ARCHIVE" >&2; exit 2; }
SUGGESTED=$(python3 "$HERE/tools/game_archive.py" suggest "$ARCHIVE")
NAME=${NAME:-$SUGGESTED}
[[ "$NAME" =~ ^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,99}$ ]] || { echo 'Invalid game subdirectory name.' >&2; exit 2; }
echo "Suggested subdirectory: $SUGGESTED (override with --name SUBDIR)"
echo "Using: $NAME"
confirm_remote "Install game archive: $ARCHIVE into the installed games/$NAME directory?"
WORK=$(mktemp -d "${TMPDIR:-/tmp}/scummvm-game.XXXXXXXX")
REMOTE_STAGE=
REMOTE_CREATED=0
cleanup() {
    if [ "$REMOTE_CREATED" = 1 ]; then remote_ssh "rm -rf -- $REMOTE_STAGE" >/dev/null 2>&1 || true; fi
    rm -rf -- "$WORK"
}
trap cleanup EXIT
# Quote the inline checker for the remote POSIX shell without uploading files.
CHECK_COMMAND=$(python3 - "$HERE/tools/game_archive.py" "$PREFIX" "$NAME" <<'PY'
from pathlib import Path
import shlex
import sys
print(shlex.join(['python3', '-c', Path(sys.argv[1]).read_text(), 'check', *sys.argv[2:]]))
PY
)
configure_transport
CHECK_RESULT=$(remote_ssh "$CHECK_COMMAND")
CHECK_RESULT=${CHECK_RESULT//$'\r'/}
GAMES=
while IFS= read -r line; do
    case "$line" in
        SCUMMVM_GAMES=*) GAMES=${line#SCUMMVM_GAMES=} ;;
        *) printf '%s\n' "$line" ;;
    esac
done <<< "$CHECK_RESULT"
[[ "$GAMES" =~ ^/[a-zA-Z0-9_./-]+/games$ ]] &&
    [[ "/$GAMES/" != *'/../'* ]] && [[ "/$GAMES/" != *'/./'* ]] &&
    [[ "$GAMES" != *'//'* ]] || { echo 'Invalid games path from device.' >&2; exit 1; }
# Keep the transfer on the data disk rather than the instrument's RAM-backed /tmp.
REMOTE_STAGE="$GAMES/.$(basename "$WORK")"
echo 'Validating and unpacking archive locally...'
python3 "$HERE/tools/game_archive.py" prepare "$ARCHIVE" "$WORK/game.tar.gz"
remote_ssh "umask 077; mkdir $REMOTE_STAGE"
REMOTE_CREATED=1
remote_copy "$HERE/tools/game_archive.py" "$REMOTE_STAGE/game_archive.py"
remote_copy "$WORK/game.tar.gz" "$REMOTE_STAGE/game.tar.gz"
remote_ssh "python3 $REMOTE_STAGE/game_archive.py install $PREFIX $NAME $REMOTE_STAGE/game.tar.gz"
