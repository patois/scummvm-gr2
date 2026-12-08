#!/bin/sh
set -eu
ROOT=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd -P)
RUNTIME="$ROOT/current"
[ -x "$RUNTIME/bin/scummvm" ] || { echo 'Install a runtime first.' >&2; exit 1; }
export LD_LIBRARY_PATH="$RUNTIME/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
DATA=$(cat "$ROOT/data-dir")
[ -d "$DATA/saves" ] && [ -f "$DATA/config/scummvm.ini" ] || { echo 'Configured data storage is not mounted or initialized.' >&2; exit 1; }
if [ "${1:-}" = --check ]; then exec python3 "$RUNTIME/runtime-check.py" "$RUNTIME"; fi
export SDL_VIDEODRIVER="${SCUMMVM_GR2_VIDEO_DRIVER:-kmsdrm}"
export SDL_AUDIODRIVER="${SCUMMVM_GR2_AUDIO_DRIVER:-alsa}"
export SDL_RENDER_DRIVER="${SDL_RENDER_DRIVER:-software}"
export SDL_VIDEO_DOUBLE_BUFFER="${SDL_VIDEO_DOUBLE_BUFFER:-1}"
export SDL_RENDER_VSYNC="${SDL_RENDER_VSYNC:-1}"
export SDL_TOUCH_MOUSE_EVENTS=1
export SDL_MOUSE_TOUCH_EVENTS=0
export LP_NUM_THREADS="${LP_NUM_THREADS:-1}"
export ALSA_CARD="${ALSA_CARD:-audioinjectorpi}"
export XDG_CONFIG_HOME="$DATA/config"
export XDG_CACHE_HOME="$DATA/cache"
export XDG_DATA_HOME="$DATA"
cd "$DATA/games"
set -- "$RUNTIME/bin/scummvm" --config="$DATA/config/scummvm.ini" \
    --savepath="$DATA/saves" --extrapath="$RUNTIME/share/scummvm" \
    --fullscreen --joystick=0 --output-rate=48000 --output-channels=2 "$@"
if [ -f "$RUNTIME/input-session.py" ]; then
    exec python3 "$RUNTIME/input-session.py" --config "$DATA/config/input.json" -- "$@"
fi
exec "$@"
