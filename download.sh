#!/bin/bash
# Download ScummVM source without compiling or deploying it.
set -euo pipefail
HERE=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd -P)
BUILD_ROOT=${GR2_BUILD_ROOT:-"$HERE/build"}
mkdir -p "$BUILD_ROOT"
if [ "$#" -gt 0 ]; then
 exec python3 "$HERE/tools/select-upstream.py" "$BUILD_ROOT" "$@"
fi
cd "$BUILD_ROOT"
exec apt-get source --download-only "scummvm=${SCUMMVM_GR2_SOURCE_VERSION:-2.7.0+dfsg-1}"
