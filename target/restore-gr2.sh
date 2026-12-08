#!/bin/sh
# Only restore services recorded by this session; no boot-time changes.
set -u
failed=0
if [ "${2:-0}" = 1 ]; then systemctl start splashscreen.service || failed=1; fi
if [ "${1:-0}" = 1 ]; then systemctl start rs.service || failed=1; fi
exit "$failed"
