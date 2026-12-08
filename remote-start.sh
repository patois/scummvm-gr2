#!/bin/bash
set -euo pipefail
HERE=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
usage() { echo 'Usage: remote-start.sh [IP [PORT]] [--host IP] [--port PORT] [--stop] [--yes|-y] [--prefix /media/internal/apps/scummvm] [--user gr2] [--identity KEY] [--known-hosts FILE]'; echo 'Default device: 10.55.0.1:22. Prompts before connecting; --yes skips confirmation.'; }
case "${1:-}" in --help|-h) usage; exit 0 ;; esac
. "$HERE/host/common.sh"
parse_args "$@"
[ -z "$DATA" ] && [ -z "$BUNDLE" ] || { echo '--data-dir and --bundle apply to installation only.' >&2; exit 2; }
OPTIONS=
if [ "$STOP" = 1 ]; then
    OPTIONS=--stop
    confirm_remote 'Stop ScummVM and restore the previous instrument services?'
else
    confirm_remote 'Start ScummVM and stop the instrument services for this session? Save your work and exit other applications using display, audio or panel through their launchers first.'
fi
configure_transport
remote_root "bash $PREFIX/start-gr2.sh $OPTIONS"
