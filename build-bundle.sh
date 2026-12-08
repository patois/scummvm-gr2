#!/bin/bash
# Run only in a dedicated Debian 12 ARM64 builder. Never on the GR-2.
set -euo pipefail
HERE=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
if [ "${1:-}" = --help ]; then
    echo 'Usage: sudo bash build-bundle.sh /absolute/output/scummvm-gr2.tar.gz [--install-build-deps]'
    exit 0
fi
[ "$#" -ge 1 ] && [ "$#" -le 2 ] || { echo 'See --help.' >&2; exit 2; }
OUTPUT=$1
[[ "$OUTPUT" = /*.tar.gz ]] || { echo 'Use an absolute .tar.gz output path.' >&2; exit 2; }
[ "$(uname -m)" = aarch64 ] || { echo 'Use an ARM64 builder.' >&2; exit 1; }
[ ! -e /home/gr2/ursengine ] && ! pgrep -x ursengine >/dev/null || { echo 'Do not run the builder on the instrument.' >&2; exit 1; }
. /etc/os-release
[ "$ID" = debian ] && [ "$VERSION_ID" = 12 ] || { echo 'Baseline builder requires Debian 12.' >&2; exit 1; }
if [ "${2:-}" = --install-build-deps ]; then
    [ "$(id -u)" = 0 ] || { echo 'Installing builder packages requires root.' >&2; exit 1; }
    cat > /etc/apt/sources.list.d/scummvm-gr2-source.list <<'EOF'
deb-src https://deb.debian.org/debian bookworm main
deb-src https://deb.debian.org/debian bookworm-updates main
deb-src https://security.debian.org/debian-security bookworm-security main
EOF
    apt-get update
    apt-get install -y --no-install-recommends scummvm scummvm-data python3 libsdl2-2.0-0 build-essential dpkg-dev pkg-config ca-certificates
    apt-get build-dep -y --no-install-recommends scummvm
elif [ "$#" = 2 ]; then echo 'Unknown builder option.' >&2; exit 2; fi
[ -x /usr/games/scummvm ] || { echo "Install builder packages first." >&2; exit 1; }
SOURCE_VERSION=$(dpkg-query -W '-f=${source:Version}' scummvm)
SOURCE_CACHE="/var/cache/scummvm-gr2/source-$SOURCE_VERSION"
mkdir -p "$SOURCE_CACHE"
if [ ! -f "$SOURCE_CACHE/source-dir" ]; then
    (cd "$SOURCE_CACHE" && apt-get source --only-source "scummvm=$SOURCE_VERSION")
    find "$SOURCE_CACHE" -mindepth 1 -maxdepth 1 -type d -name 'scummvm-*' > "$SOURCE_CACHE/source-dir"
fi
SCUMMVM_SOURCE=$(cat "$SOURCE_CACHE/source-dir")
[ -f "$SCUMMVM_SOURCE/debian/rules" ] || { echo 'Missing Debian ScummVM source.' >&2; exit 1; }
JOBS=${SCUMMVM_GR2_BUILD_JOBS:-2}
[[ "$JOBS" =~ ^[1-9][0-9]*$ ]] || { echo 'Invalid SCUMMVM_GR2_BUILD_JOBS.' >&2; exit 2; }
python3 - "$SCUMMVM_SOURCE/debian/rules" <<'PY'
from pathlib import Path
import sys
path=Path(sys.argv[1]); text=path.read_text()
if '--enable-vkeybd' not in text:
    if text.count('--enable-release') != 1: sys.exit('Unrecognized Debian configure rules; refusing an unreviewed build.')
    path.write_text(text.replace('--enable-release', '--enable-vkeybd --enable-release'))
PY
WORK=$(mktemp -d)
trap 'rm -rf -- "$WORK"' EXIT
STAGED="$WORK/install"
echo "Building Debian ScummVM $SOURCE_VERSION with virtual keyboard ($JOBS jobs)..."
(
    cd "$SCUMMVM_SOURCE"
    export DEB_BUILD_MAINT_OPTIONS=hardening=+all
    eval "$(dpkg-buildflags --export=sh)"
    debian/rules override_dh_auto_configure
    grep -Eq '^ENABLE_VKEYBD[[:space:]]*:?=[[:space:]]*1' config.mk || { echo 'Virtual keyboard was not enabled.' >&2; exit 1; }
    debian/rules execute_before_dh_auto_build
    make -j"$JOBS"
    make install DESTDIR="$STAGED"
)
PAYLOAD="$WORK/payload"
mkdir -p "$PAYLOAD/bin" "$PAYLOAD/lib" "$PAYLOAD/share"
install -m 755 "$STAGED/usr/games/scummvm" "$PAYLOAD/bin/scummvm"
strip --strip-unneeded "$PAYLOAD/bin/scummvm"
cp -aL "$STAGED/usr/share/scummvm" "$PAYLOAD/share/scummvm"
for pack in vkeybd_default vkeybd_small; do
    install -m 644 "$SCUMMVM_SOURCE/backends/vkeybd/packs/$pack.zip" "$PAYLOAD/share/scummvm/"
done
for helper in "$HERE"/target/*; do
    [ -f "$helper" ] || continue
    install -m 755 "$helper" "$PAYLOAD/"
done
install -m 755 "$HERE/tools/bundle.py" "$PAYLOAD/bundle.py"
install -m 644 "$HERE/config/scummvm.ini" "$PAYLOAD/default-scummvm.ini"
install -m 644 "$HERE/config/input.json" "$PAYLOAD/default-input.json"
install -m 644 "$HERE/hardware/gr2_hardware.py" "$PAYLOAD/gr2_hardware.py"
install -m 644 "$HERE/hardware/gr2-cm4-profile.json" "$PAYLOAD/gr2-cm4-profile.json"
python3 "$HERE/tools/collect-libs.py" "$PAYLOAD"
python3 - "$PAYLOAD" "$SOURCE_VERSION" <<'PY'
import json,subprocess,sys
from pathlib import Path
root=Path(sys.argv[1])
packages=subprocess.check_output(['dpkg-query','-W','-f=${Package}\t${Version}\n','scummvm','scummvm-data','libsdl2-2.0-0','libc6'],text=True)
(root/'build-info.json').write_text(json.dumps({'baseline':'Debian 12 ARM64','packages':packages,'os_release':Path('/etc/os-release').read_text(),
    'scummvm_source_version':sys.argv[2], 'virtual_keyboard':True,
    'build_configuration':'Debian packaging configure rules + --enable-vkeybd'},indent=2)+'\n')
PY
LD_LIBRARY_PATH="$PAYLOAD/lib" python3 "$PAYLOAD/runtime-check.py" "$PAYLOAD"
python3 "$HERE/tools/bundle.py" seal "$PAYLOAD"
mkdir -p -- "$(dirname -- "$OUTPUT")"
tar -C "$WORK" -czf "$OUTPUT" payload
sha256sum "$OUTPUT" > "$OUTPUT.sha256"
echo "Built $OUTPUT; keep its .sha256 sidecar."
