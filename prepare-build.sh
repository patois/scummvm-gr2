#!/bin/bash
# Prepare a dedicated Debian 12 ARM64 build machine, never the instrument.
set -euo pipefail
HERE=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd -P)
if [ "${1:-}" = --help ] || [ "${1:-}" = -h ]; then
 echo 'Usage: sudo bash prepare-build.sh'
 echo 'On a dedicated Debian 12 ARM64 builder only: pin APT to the recorded snapshot and install build dependencies.'
 echo 'DEBIAN_SNAPSHOT overrides the default 20261201T000000Z snapshot explicitly.'
 exit 0
fi
[ "$#" = 0 ] || { echo 'See --help.' >&2; exit 2; }
[ "$(id -u)" = 0 ] || { echo 'Run with sudo on the separate build machine.' >&2; exit 1; }
export DEBIAN_SNAPSHOT=${DEBIAN_SNAPSHOT:-20261201T000000Z}
bash "$HERE/tools/configure-build-apt.sh"
bash "$HERE/tools/install-build-deps.sh"
mkdir -p /usr/local/share
dpkg-query -W > /usr/local/share/port-build-packages.txt
echo 'Build dependencies installed. Run download.sh/build.sh as your normal user.'
