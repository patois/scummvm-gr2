#!/bin/bash
set -euo pipefail
ROOT=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd -P)
[ "$(id -u)" = 0 ] || { echo 'Run as root.' >&2; exit 1; }
case "$#:${1:-}" in
    0:|1:--stop) ;;
    *) echo 'Usage: start-gr2.sh [--stop]' >&2; exit 2 ;;
esac
exec 9>/run/lock/scummvm-gr2-start.lock
flock -n 9 || { echo 'Another ScummVM transition is in progress.' >&2; exit 1; }
if [ "${1:-}" = --stop ]; then
    state=$(systemctl show -p LoadState --value scummvm-gr2.service 2>/dev/null || true)
    if [ "$state" = loaded ]; then systemctl stop scummvm-gr2.service; fi
    echo 'ScummVM stopped; recorded vendor services restored.'
    exit 0
fi
grep -q 'Compute Module 4' /proc/device-tree/model || { echo 'Baseline profile requires the tested GR-2 CM4.' >&2; exit 1; }
"$ROOT/launch-scummvm.sh" --check
if systemctl is-active --quiet scummvm-gr2.service; then systemctl stop scummvm-gr2.service; fi
rs_active=0
splash_active=0
systemctl is-active --quiet rs.service && rs_active=1
systemctl is-active --quiet splashscreen.service && splash_active=1
if pgrep -x ursengine >/dev/null; then rs_active=1; fi
validated=0
restore_on_failure() {
    if [ "$validated" = 0 ]; then
        systemctl stop scummvm-gr2.service 2>/dev/null || true
        "$ROOT/restore-gr2.sh" "$rs_active" "$splash_active" || true
    fi
}
trap restore_on_failure EXIT
systemctl stop rs.service
if [ "$splash_active" = 1 ]; then systemctl stop splashscreen.service; fi
if pgrep -x ursengine >/dev/null; then pkill -TERM -x ursengine; fi
for (( attempt=0; attempt<10; attempt++ )); do
    if ! pgrep -x ursengine >/dev/null; then break; fi
    sleep 1
done
if pgrep -x ursengine >/dev/null; then echo 'Vendor engine did not exit; restoring its services.' >&2; exit 1; fi
DATA=$(cat "$ROOT/data-dir")
systemd-run --unit=scummvm-gr2 --collect \
    --property=StandardInput=tty --property=TTYPath=/dev/tty1 \
    --property=KillSignal=SIGTERM \
    --property="StandardOutput=append:$DATA/logs/session.log" \
    --property="StandardError=append:$DATA/logs/session.log" \
    --property="ExecStopPost=$ROOT/restore-gr2.sh $rs_active $splash_active" \
    "$ROOT/launch-scummvm.sh"
sleep 3
if ! systemctl is-active --quiet scummvm-gr2.service; then tail -40 "$DATA/logs/session.log"; exit 1; fi
validated=1
echo 'ScummVM service is active; SSH can disconnect. Confirm the screen and audio on the device.'
echo "Log: $DATA/logs/session.log"
