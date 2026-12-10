#!/bin/bash
# Fixed package repository date; APT still verifies Debian signatures and hashes.
set -euo pipefail
: "${DEBIAN_SNAPSHOT:?A Debian snapshot timestamp is required}"
[[ "$DEBIAN_SNAPSHOT" =~ ^[0-9]{8}T[0-9]{6}Z$ ]] || { echo 'Invalid snapshot timestamp.' >&2; exit 2; }
if [ -e /home/gr2/ursengine ] || [ -e /usr/local/libexec/gr2-boot-hook.py ]; then
 echo 'Configure only the isolated builder.' >&2; exit 1
fi
[ "$(uname -s):$(uname -m)" = Linux:aarch64 ] || { echo 'Use a Debian 12 ARM64 builder.' >&2; exit 1; }
. /etc/os-release
[ "$ID:$VERSION_ID" = debian:12 ] || { echo 'Use a dedicated Debian 12 builder.' >&2; exit 1; }
rm -f /etc/apt/sources.list.d/debian.sources
cat > /etc/apt/sources.list <<EOF
deb [check-valid-until=no] http://snapshot.debian.org/archive/debian/$DEBIAN_SNAPSHOT/ bookworm main
deb [check-valid-until=no] http://snapshot.debian.org/archive/debian/$DEBIAN_SNAPSHOT/ bookworm-updates main
deb [check-valid-until=no] http://snapshot.debian.org/archive/debian-security/$DEBIAN_SNAPSHOT/ bookworm-security main
deb-src [check-valid-until=no] http://snapshot.debian.org/archive/debian/$DEBIAN_SNAPSHOT/ bookworm main
deb-src [check-valid-until=no] http://snapshot.debian.org/archive/debian/$DEBIAN_SNAPSHOT/ bookworm-updates main
deb-src [check-valid-until=no] http://snapshot.debian.org/archive/debian-security/$DEBIAN_SNAPSHOT/ bookworm-security main
EOF
mkdir -p /usr/local/share
printf '%s\n' "$DEBIAN_SNAPSHOT" > /usr/local/share/port-build-snapshot.txt
