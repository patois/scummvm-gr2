#!/bin/bash
# Reuse the installed runtime; no build machine rebuild or target package installation.
set -euo pipefail
HERE=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
usage() { echo 'Usage: remote-update-input.sh [IP [PORT]] [--host IP] [--port PORT] [--yes|-y] [--prefix /media/internal/apps/scummvm] [--user gr2] [--identity KEY] [--known-hosts FILE]'; echo 'Default device: 10.55.0.1:22. Prompts before connecting; --yes skips confirmation.'; }
case "${1:-}" in --help|-h) usage; exit 0 ;; esac
. "$HERE/host/common.sh"
parse_args "$@"
[ -z "$DATA" ] && [ -z "$BUNDLE" ] && [ "$STOP" = 0 ] || { usage >&2; exit 2; }
confirm_remote 'Update the installed input and volume support? ScummVM must already be stopped.'
WORK=$(mktemp -d "${TMPDIR:-/tmp}/scummvm-input.XXXXXXXX")
REMOTE_STAGE="/tmp/$(basename "$WORK")"
REMOTE_CREATED=0
cleanup() {
    if [ "$REMOTE_CREATED" = 1 ]; then remote_ssh "rm -rf -- $REMOTE_STAGE" >/dev/null 2>&1 || true; fi
    rm -rf -- "$WORK"
}
trap cleanup EXIT
configure_transport
COPYFILE_DISABLE=1 tar --no-xattrs -C "$HERE" -czf "$WORK/input.tar.gz" target config \
    hardware/gr2_hardware.py hardware/gr2-cm4-profile.json tools/bundle.py
remote_ssh "mkdir $REMOTE_STAGE"
REMOTE_CREATED=1
remote_copy "$WORK/input.tar.gz" "$REMOTE_STAGE/input.tar.gz"
remote_ssh "tar -xzf $REMOTE_STAGE/input.tar.gz -C $REMOTE_STAGE"
remote_root "bash $REMOTE_STAGE/target/update-input.sh --prefix $PREFIX"
echo "Start with: bash remote-start.sh $HOST $PORT --prefix $PREFIX"
