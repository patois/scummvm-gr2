# Shared host transport. All remote shell paths are restricted before use.
parse_args() {
    HOST=10.55.0.1
    PORT=22
    # Preserve the original positional host/port syntax as well as named options.
    if [ "$#" -gt 0 ] && [[ "$1" != -* ]]; then
        HOST=$1; shift
        if [ "$#" -gt 0 ] && [[ "$1" != -* ]]; then PORT=$1; shift; fi
    fi
    PREFIX=/media/internal/apps/scummvm
    DATA=
    BUNDLE=
    STOP=0
    YES=0
    SSH_USER=${SCUMMVM_GR2_USER:-gr2}
    export SCUMMVM_GR2_PASSWORD=${SCUMMVM_GR2_PASSWORD:-gr-2}
    IDENTITY=
    KNOWN_HOSTS=${SCUMMVM_GR2_KNOWN_HOSTS:-${XDG_CACHE_HOME:-$HOME/.cache}/scummvm-gr2/known_hosts}
    while [ "$#" -gt 0 ]; do
        case "$1" in
            --host|--port|--prefix|--data-dir|--bundle|--user|--identity|--known-hosts)
                [ "$#" -ge 2 ] || { echo "Missing argument: $1" >&2; exit 2; }
                case "$1" in
                    --host) HOST=$2 ;; --port) PORT=$2 ;;
                    --prefix) PREFIX=$2 ;; --data-dir) DATA=$2 ;; --bundle) BUNDLE=$2 ;;
                    --user) SSH_USER=$2 ;; --identity) IDENTITY=$2 ;; --known-hosts) KNOWN_HOSTS=$2 ;;
                esac
                shift 2 ;;
            --stop) STOP=1; shift ;;
            --yes|-y) YES=1; shift ;;
            *) echo "Unknown option: $1" >&2; exit 2 ;;
        esac
    done
    [[ "$HOST" =~ ^[a-zA-Z0-9:][a-zA-Z0-9.:%_-]*$ ]] || { echo 'Invalid host.' >&2; exit 2; }
    [[ "$PORT" =~ ^[0-9]{1,5}$ ]] && (( 10#$PORT >= 1 && 10#$PORT <= 65535 )) || { echo 'Invalid SSH port.' >&2; exit 2; }
    PORT=$((10#$PORT))
    [[ "$SSH_USER" =~ ^[a-z_][a-z0-9_-]*$ ]] || { echo 'Invalid SSH user.' >&2; exit 2; }
    for directory in "$PREFIX" "${DATA:-$PREFIX/userdata}"; do
        [[ "$directory" =~ ^/[a-zA-Z0-9_./-]+$ ]] && [[ "/$directory/" != *'/../'* ]] && [[ "/$directory/" != *'/./'* ]] && [[ "$directory" != *'//'* ]] || { echo 'Use absolute remote paths without spaces or dot components.' >&2; exit 2; }
        case "$directory" in /|/opt|/usr|/etc|/var|/home|/root|/mnt|/media|/media/internal|/media/internal/apps) echo 'Use a dedicated ScummVM path.' >&2; exit 2 ;; esac
    done
}
confirm_remote() {
    [ "$YES" = 0 ] || return 0
    printf '%s\n' "$1" "Device: $SSH_USER@$HOST:$PORT" "ScummVM installation: $PREFIX" >&2
    if [ -n "$DATA" ]; then printf 'Data directory: %s\n' "$DATA" >&2; fi
    printf 'Proceed? [y/N] ' >&2
    local answer
    if ! IFS= read -r answer; then answer=; fi
    case "$answer" in
        y|Y|yes|YES|Yes) return 0 ;;
        *) echo 'Cancelled. Use --yes to skip confirmation.' >&2; exit 1 ;;
    esac
}
configure_transport() {
    for dependency in ssh scp expect tar python3; do command -v "$dependency" >/dev/null || { echo "Missing host dependency: $dependency" >&2; exit 1; }; done
    mkdir -p -- "$(dirname -- "$KNOWN_HOSTS")"
    SSH_OPTIONS=(-o ConnectTimeout=10 -o StrictHostKeyChecking=accept-new -o "UserKnownHostsFile=$KNOWN_HOSTS" -o ServerAliveInterval=20 -o ServerAliveCountMax=3)
    if [ -n "$IDENTITY" ]; then SSH_OPTIONS+=(-i "$IDENTITY" -o BatchMode=yes)
    else SSH_OPTIONS+=(-o PreferredAuthentications=password -o PubkeyAuthentication=no -o NumberOfPasswordPrompts=1); fi
    DEST="$SSH_USER@$HOST"
    SCP_HOST=$HOST
    if [[ "$HOST" == *:* ]]; then SCP_HOST="[$HOST]"; fi
}
remote_ssh() { expect "$HERE/host/ssh-auth.exp" ssh "${SSH_OPTIONS[@]}" -p "$PORT" "$DEST" "$@"; }
remote_copy() { expect "$HERE/host/ssh-auth.exp" scp -q "${SSH_OPTIONS[@]}" -P "$PORT" "$1" "$SSH_USER@$SCP_HOST:$2"; }
remote_root() {
    if [ "$SSH_USER" = root ]; then remote_ssh "$1"
    else
        local quoted_command
        printf -v quoted_command '%q' "$1"
        expect "$HERE/host/ssh-auth.exp" ssh "${SSH_OPTIONS[@]}" -tt -p "$PORT" "$DEST" "sudo -p '[scummvm-gr2-sudo] ' -- bash -c $quoted_command"
    fi
}
