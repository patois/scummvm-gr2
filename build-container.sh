#!/bin/bash
# Reproducible, off-instrument Linux ARM64 build. No target access.
set -euo pipefail
HERE=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd -P)
PROJECT=scummvm-gr2
DOCKER=${DOCKER:-docker}
IMAGE=${GR2_BUILDER_IMAGE:-"$PROJECT:builder"}
MODE=build
ARGS=()
MOUNTS=(-v "$HERE/build:/build" -v "$HERE/dist:/dist")
INPUT_COUNT=0
while [ "$#" -gt 0 ]; do
 case "$1" in
  --help|-h)
   echo "Usage: bash build-container.sh [--build-env-only|--check-environment] [application build options]"
   echo "Image: $PROJECT:builder. Inputs are mounted read-only; outputs go to build/ and dist/."
   echo "See BUILDING.md for source selection, upstream updates and redistribution."
   exit 0 ;;
  --build-env-only) MODE=image; shift; continue ;;
  --check-environment) MODE=check; shift; continue ;;
  --source-archive|--resources-archive|--sdl-source-archive|--core-source-archive|--source|--output)
   [ "$#" -ge 2 ] || { echo "Missing argument for $1" >&2; exit 2; }
   OPTION=$1; INPUT=$2; shift 2 ;;
  --source-archive=*|--resources-archive=*|--sdl-source-archive=*|--core-source-archive=*|--source=*|--output=*)
   OPTION=${1%%=*}; INPUT=${1#*=}; shift ;;
  *) ARGS+=("$1"); shift; continue ;;
 esac
 if [ "$OPTION" = --source ]; then
  [ -d "$INPUT" ] || { echo "Source directory not found: $INPUT" >&2; exit 2; }
  INPUT_PATH=$(CDPATH= cd -- "$INPUT" && pwd -P)
  DEST="/inputs/$INPUT_COUNT/source"
  MOUNTS+=(-v "$INPUT_PATH:$DEST:ro")
 elif [ "$OPTION" = --output ]; then
  mkdir -p "$(dirname -- "$INPUT")"
  INPUT_DIR=$(CDPATH= cd -- "$(dirname -- "$INPUT")" && pwd -P)
  DEST="/outputs/$INPUT_COUNT/$(basename -- "$INPUT")"
  MOUNTS+=(-v "$INPUT_DIR:/outputs/$INPUT_COUNT")
 else
  [ -f "$INPUT" ] || { echo "Input archive not found: $INPUT" >&2; exit 2; }
  INPUT_DIR=$(CDPATH= cd -- "$(dirname -- "$INPUT")" && pwd -P)
  INPUT_NAME=$(basename -- "$INPUT")
  DEST="/inputs/$INPUT_COUNT/$INPUT_NAME"
  MOUNTS+=(-v "$INPUT_DIR/$INPUT_NAME:$DEST:ro")
 fi
 ARGS+=("$OPTION" "$DEST")
 INPUT_COUNT=$((INPUT_COUNT+1))
done
command -v "$DOCKER" >/dev/null || { echo 'Install Docker with Linux ARM64 support, or use the native build instructions.' >&2; exit 1; }
mkdir -p "$HERE/build" "$HERE/dist"
"$DOCKER" build --platform linux/arm64 --build-arg "DEBIAN_SNAPSHOT=${DEBIAN_SNAPSHOT:-20261201T000000Z}" -t "$IMAGE" "$HERE"
if [ "$MODE" = image ]; then echo "Built $IMAGE"; exit 0; fi
RUN=(run --rm --platform linux/arm64 --user "$(id -u):$(id -g)"
 -e GR2_BUILD_ROOT=/build -e GR2_OUTPUT=/dist -e GR2_BUILD_ENV=1
 -e GR2_BUILD_JOBS="${GR2_BUILD_JOBS:-2}" -e HOME=/tmp -e PYTHONDONTWRITEBYTECODE=1)
if [ "$MODE" = check ]; then
 exec "$DOCKER" "${RUN[@]}" --entrypoint /bin/bash "$IMAGE" -c \
  'set -e; test "$(uname -m)" = aarch64; . /etc/os-release; test "$ID:$VERSION_ID" = debian:12; python3 --version; cat /usr/local/share/port-build-packages.txt'
fi
if [ "${#ARGS[@]}" -gt 0 ]; then
 exec "$DOCKER" "${RUN[@]}" "${MOUNTS[@]}" "$IMAGE" "${ARGS[@]}"
fi
exec "$DOCKER" "${RUN[@]}" "${MOUNTS[@]}" "$IMAGE"
