#!/bin/bash
set -euo pipefail
if [ -e /home/gr2/ursengine ] || [ -e /usr/local/libexec/gr2-boot-hook.py ]; then
 echo 'Install build dependencies only in the separate builder.' >&2; exit 1
fi
[ "$(uname -s):$(uname -m)" = Linux:aarch64 ] || { echo 'Use Linux ARM64.' >&2; exit 1; }
export DEBIAN_FRONTEND=noninteractive
if ! grep -Rq '^deb-src ' /etc/apt/sources.list /etc/apt/sources.list.d; then
cat > /etc/apt/sources.list.d/scummvm-gr2-source.list <<'EOF'
deb-src https://deb.debian.org/debian bookworm main
deb-src https://deb.debian.org/debian bookworm-updates main
deb-src https://security.debian.org/debian-security bookworm-security main
EOF
fi
apt-get update -qq
apt-get install -y --no-install-recommends scummvm scummvm-data python3 libsdl2-2.0-0 build-essential dpkg-dev pkg-config ca-certificates
apt-get build-dep -y --no-install-recommends scummvm
