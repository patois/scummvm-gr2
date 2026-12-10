#!/bin/bash
set -euo pipefail
HERE=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd -P)
OUTPUT=${GR2_OUTPUT:-"$HERE/dist"}/scummvm-gr2.tar.gz
BUILD_ROOT=${GR2_BUILD_ROOT:-"$HERE/build"}
mkdir -p "$BUILD_ROOT" "$(dirname -- "$OUTPUT")"
export GR2_BUILD_ROOT="$BUILD_ROOT"
exec bash "$HERE/build-bundle.sh" "$OUTPUT" "$@"
