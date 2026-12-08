#!/bin/bash
set -euo pipefail
HERE=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
usage() { echo 'Usage: remote-install.sh [IP [PORT]] --bundle FILE.tar.gz [--host IP] [--port PORT] [--yes|-y] [--prefix /media/internal/apps/scummvm] [--data-dir /persistent/scummvm] [--user gr2] [--identity KEY] [--known-hosts FILE]'; echo 'Default device: 10.55.0.1:22. Prompts before connecting; --yes skips confirmation.'; }
case "${1:-}" in --help|-h) usage; exit 0 ;; esac
. "$HERE/host/common.sh"
parse_args "$@"
[ -n "$BUNDLE" ] && [ "$STOP" = 0 ] || { usage >&2; exit 2; }
confirm_remote "Install/update ScummVM using bundle: $BUNDLE? ScummVM must already be stopped."
WORK=$(mktemp -d "${TMPDIR:-/tmp}/scummvm-gr2.XXXXXXXX")
REMOTE_STAGE="/tmp/$(basename "$WORK")"
REMOTE_CREATED=0
cleanup() {
    if [ "$REMOTE_CREATED" = 1 ]; then remote_ssh "rm -rf -- $REMOTE_STAGE" >/dev/null 2>&1 || true; fi
    rm -rf -- "$WORK"
}
trap cleanup EXIT
python3 "$HERE/tools/bundle.py" extract "$BUNDLE" "$WORK/extracted"
echo 'Refreshing installer, input and volume support from this checkout...'
python3 "$HERE/tools/bundle.py" refresh "$WORK/extracted/payload" "$HERE"
configure_transport
COPYFILE_DISABLE=1 tar --no-xattrs -C "$WORK/extracted" -czf "$WORK/validated.tar.gz" payload
remote_ssh "mkdir $REMOTE_STAGE"
REMOTE_CREATED=1
remote_copy "$WORK/validated.tar.gz" "$REMOTE_STAGE/runtime.tar.gz"
remote_ssh "tar -xzf $REMOTE_STAGE/runtime.tar.gz -C $REMOTE_STAGE"
OPTIONS="--prefix $PREFIX"
if [ -n "$DATA" ]; then OPTIONS+=" --data-dir $DATA"; fi
remote_root "bash $REMOTE_STAGE/payload/install.sh $OPTIONS"
echo "Start with: ./remote-start.sh $HOST $PORT --prefix $PREFIX"
