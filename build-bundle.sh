#!/bin/bash
# Run only in a dedicated Debian 12 ARM64 builder. Never on the GR-2.
set -euo pipefail
HERE=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
if [ "${1:-}" = --help ]; then
    echo 'Usage: bash build-bundle.sh /absolute/output/scummvm-gr2.tar.gz [--install-build-deps]'
    echo '       [--version UPSTREAM_VERSION | --ref GIT_REF | --source-archive TAR]'
    echo '       [--source-url URL] [--source-sha256 HASH] [--debian-version VERSION]'
    exit 0
fi
[ "$#" -ge 1 ] || { echo 'See --help.' >&2; exit 2; }
OUTPUT=$1; shift
[[ "$OUTPUT" = /*.tar.gz ]] || { echo 'Use an absolute .tar.gz output path.' >&2; exit 2; }
INSTALL_DEPS=0
SOURCE_VERSION=${SCUMMVM_GR2_SOURCE_VERSION:-2.7.0+dfsg-1}
SOURCE_ARGS=()
while [ "$#" -gt 0 ]; do
 case "$1" in
  --install-build-deps) INSTALL_DEPS=1; shift ;;
  --debian-version) [ "$#" -ge 2 ] || exit 2; SOURCE_VERSION=$2; shift 2 ;;
  --version|--ref|--source-archive|--source-url|--source-sha256)
   [ "$#" -ge 2 ] || exit 2; SOURCE_ARGS+=("$1" "$2"); shift 2 ;;
  *) echo "Unknown builder option: $1" >&2; exit 2 ;;
 esac
done
[[ "$SOURCE_VERSION" =~ ^[0-9][a-zA-Z0-9.+:~_-]*$ ]] || { echo 'Invalid Debian source version.' >&2; exit 2; }
[ "$(uname -m)" = aarch64 ] || { echo 'Use an ARM64 builder.' >&2; exit 1; }
[ ! -e /home/gr2/ursengine ] && ! pgrep -x ursengine >/dev/null || { echo 'Do not run the builder on the instrument.' >&2; exit 1; }
. /etc/os-release
[ "$ID" = debian ] && [ "$VERSION_ID" = 12 ] || { echo 'Baseline builder requires Debian 12.' >&2; exit 1; }
if [ "$INSTALL_DEPS" = 1 ]; then bash "$HERE/tools/install-build-deps.sh"; fi
SOURCE_CACHE="${GR2_BUILD_ROOT:-/var/cache/scummvm-gr2}/source-$SOURCE_VERSION"
mkdir -p "$SOURCE_CACHE"
if [ "${#SOURCE_ARGS[@]}" -gt 0 ]; then
    SCUMMVM_SOURCE=$(python3 "$HERE/tools/select-upstream.py" "$SOURCE_CACHE" "${SOURCE_ARGS[@]}")
    SOURCE_VERSION=selected-source
else
    if [ ! -f "$SOURCE_CACHE/source-dir" ]; then
        (cd "$SOURCE_CACHE" && apt-get source --only-source "scummvm=$SOURCE_VERSION")
        find "$SOURCE_CACHE" -mindepth 1 -maxdepth 1 -type d -name 'scummvm-*' > "$SOURCE_CACHE/source-dir"
    fi
    SCUMMVM_SOURCE=$(cat "$SOURCE_CACHE/source-dir")
fi
[ -f "$SCUMMVM_SOURCE/configure" ] || { echo 'Missing ScummVM configure script.' >&2; exit 1; }
JOBS=${SCUMMVM_GR2_BUILD_JOBS:-${GR2_BUILD_JOBS:-2}}
[[ "$JOBS" =~ ^[1-9][0-9]*$ ]] || { echo 'Invalid SCUMMVM_GR2_BUILD_JOBS.' >&2; exit 2; }
if [ -f "$SCUMMVM_SOURCE/debian/rules" ]; then
python3 - "$SCUMMVM_SOURCE/debian/rules" <<'PY'
from pathlib import Path
import sys
path=Path(sys.argv[1]); text=path.read_text()
if '--enable-vkeybd' not in text:
    if text.count('--enable-release') != 1: sys.exit('Unrecognized Debian configure rules; refusing an unreviewed build.')
    path.write_text(text.replace('--enable-release', '--enable-vkeybd --enable-release'))
PY
fi
WORK=$(mktemp -d)
trap 'rm -rf -- "$WORK"' EXIT
STAGED="$WORK/install"
echo "Building Debian ScummVM $SOURCE_VERSION with virtual keyboard ($JOBS jobs)..."
(
    cd "$SCUMMVM_SOURCE"
    export DEB_BUILD_MAINT_OPTIONS=hardening=+all
    eval "$(dpkg-buildflags --export=sh)"
    if [ -f debian/rules ]; then
        debian/rules override_dh_auto_configure
    else
        SDL_CONFIG=sdl2-config ./configure --prefix=/usr --enable-vkeybd --enable-release
    fi
    grep -Eq '^ENABLE_VKEYBD[[:space:]]*:?=[[:space:]]*1' config.mk || { echo 'Virtual keyboard was not enabled.' >&2; exit 1; }
    if [ -f debian/rules ]; then debian/rules execute_before_dh_auto_build; fi
    make -j"$JOBS"
    make install DESTDIR="$STAGED"
)
PAYLOAD="$WORK/payload"
mkdir -p "$PAYLOAD/bin" "$PAYLOAD/lib" "$PAYLOAD/share"
EXECUTABLE="$STAGED/usr/games/scummvm"
[ -f "$EXECUTABLE" ] || EXECUTABLE="$STAGED/usr/bin/scummvm"
install -m 755 "$EXECUTABLE" "$PAYLOAD/bin/scummvm"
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
if [ -f "$SOURCE_CACHE/selection.json" ]; then
    cp "$SOURCE_CACHE/selection.json" "$PAYLOAD/selection.json"
fi
if [ -f /usr/local/share/port-build-packages.txt ]; then
    cp /usr/local/share/port-build-packages.txt "$PAYLOAD/build-packages.txt"
fi
python3 "$HERE/tools/bundle.py" seal "$PAYLOAD"
mkdir -p -- "$(dirname -- "$OUTPUT")"
tar -C "$WORK" -czf "$OUTPUT" payload
sha256sum "$OUTPUT" > "$OUTPUT.sha256"
echo "Built $OUTPUT; keep its .sha256 sidecar."
