#!/usr/bin/env bash
# One-command start/stop for the PiPER capture stack.
#
# Starts, in order:
#   1. the operator-side capture service (piper_web.py) on the Orin,
#   2. an SSH tunnel to 127.0.0.1 (the Studio only talks to loopback),
#   3. the Studio console with JCHENG_CAPTURE_URL/TOKEN wired and
#      ARMPI_DEVICE defaulting to agilex.piper-x.
#
# The Studio stays an HTTP client: no DDS, no camera, no CAN. The capture
# service is the only owner of the arm and the cameras. Starting a session is
# not motion; pressing "连接设备"/"开始采集" is, and stays a per-session
# operator decision.
#
# Usage:
#   tools/studio/start_capture.sh                 # real stack
#   tools/studio/start_capture.sh --dry-run       # service without hardware
#   tools/studio/start_capture.sh --open          # also open the browser
#   tools/studio/start_capture.sh --status
#   tools/studio/start_capture.sh --stop          # graceful: finalize + convert
#   tools/studio/start_capture.sh --stop --no-convert
#   tools/studio/start_capture.sh --restart-studio   # replace a stale Studio on :8000
#   tools/studio/start_capture.sh -- --demo       # args after -- go to start_studio.sh
#
# Configuration (environment):
#   ORIN_HOST       required: user@host (legacy user@host:port accepted)
#   ORIN_SSH_PORT   default 22
#   ORIN_SSH_KEY    optional identity file (no default; no IdentitiesOnly unless set)
#   ORIN_SCRIPTS    required for start: absolute recorder scripts directory on the Orin
#   ORIN_WEB        custom recorder launcher (optional)
#   ORIN_PYTHON     recorder interpreter (optional; recorder default applies)
#   CAPTURE_REMOTE_PORT / CAPTURE_LOCAL_PORT / STUDIO_PORT
#   CAPTURE_TOKEN_FILE  default ~/.config/jcheng/capture-token (0600)
#   CAPTURE_STATE_DIR   default ~/.local/state/jcheng-capture
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
STATE_DIR="${CAPTURE_STATE_DIR:-$HOME/.local/state/jcheng-capture}"
TOKEN_FILE="${CAPTURE_TOKEN_FILE:-$HOME/.config/jcheng/capture-token}"
ORIN_HOST="${ORIN_HOST:-}"
ORIN_SSH_PORT="${ORIN_SSH_PORT:-22}"
ORIN_SSH_KEY="${ORIN_SSH_KEY:-}"
ORIN_SCRIPTS="${ORIN_SCRIPTS:-}"
ORIN_WEB="${ORIN_WEB:-}"
ORIN_PYTHON="${ORIN_PYTHON:-}"
REMOTE_PORT="${CAPTURE_REMOTE_PORT:-8081}"
LOCAL_PORT="${CAPTURE_LOCAL_PORT:-8081}"
STUDIO_PORT="${STUDIO_PORT:-8000}"

ACTION=start
DRY=0
NO_STUDIO=0
OPEN=0
RESTART_STUDIO=0
CONVERT_ON_STOP=1
STUDIO_ARGS=()

usage() {
    sed -n '2,/^set -euo/p' "${BASH_SOURCE[0]}" | sed -e '$d' -e 's/^# \{0,1\}//'
}

while [[ $# -gt 0 ]]; do
    case "$1" in
        --stop) ACTION=stop ;;
        --status) ACTION=status ;;
        --dry-run) DRY=1 ;;
        --no-studio) NO_STUDIO=1 ;;
        --restart-studio) RESTART_STUDIO=1 ;;
        --no-convert) CONVERT_ON_STOP=0 ;;
        --open) OPEN=1 ;;
        -h|--help) usage; exit 0 ;;
        --) shift; STUDIO_ARGS=("$@"); break ;;
        *) echo "unknown argument: $1" >&2; usage >&2; exit 2 ;;
    esac
    shift
done

# Accept the legacy user@host:port form; ssh itself does not take the port in
# the hostname (2026-11-30 session finding).
if [[ -z "$ORIN_HOST" ]]; then
    printf 'FAIL: set ORIN_HOST=user@host (or user@host:port) for the Orin recorder\n' >&2
    exit 2
fi
if [[ "$ORIN_HOST" == *:* ]]; then
    ORIN_SSH_PORT="${ORIN_HOST##*:}"
    ORIN_HOST="${ORIN_HOST%:*}"
fi
SSH_OPTS=(-o BatchMode=yes -o ConnectTimeout=8 -o StrictHostKeyChecking=accept-new -p "$ORIN_SSH_PORT")
if [[ -n "$ORIN_SSH_KEY" ]]; then
    [[ -r "$ORIN_SSH_KEY" ]] || { printf 'FAIL: ORIN_SSH_KEY is not readable: %s\n' "$ORIN_SSH_KEY" >&2; exit 2; }
    SSH_OPTS+=(-i "$ORIN_SSH_KEY" -o IdentitiesOnly=yes)
fi

fail() { printf 'FAIL: %s\n' "$*" >&2; exit 1; }

remote() { ssh "${SSH_OPTS[@]}" "$ORIN_HOST" "$@"; }

ensure_token() {
    mkdir -p "$(dirname "$TOKEN_FILE")"
    if [[ ! -s "$TOKEN_FILE" ]]; then
        ( umask 077; python3 -c 'import secrets; print(secrets.token_hex(16))' > "$TOKEN_FILE" )
        chmod 600 "$TOKEN_FILE"
        echo "generated capture token: $TOKEN_FILE (0600)"
    fi
    TOKEN="$(cat "$TOKEN_FILE")"
    [[ -n "$TOKEN" ]] || fail "empty token file: $TOKEN_FILE"
}

remote_status_code() {
    remote "curl -s -o /dev/null -w '%{http_code}' -m 3 http://127.0.0.1:$REMOTE_PORT/api/status" 2>/dev/null || true
}

local_status_code() {
    curl -s -o /dev/null -w '%{http_code}' -m 2 \
        -H "X-Piper-Token: $TOKEN" "http://127.0.0.1:$LOCAL_PORT/api/status" 2>/dev/null || true
}

start_remote() {
    local code dry_arg="" launcher launch_cmd
    code="$(remote_status_code)"
    if [[ "$code" == "200" || "$code" == "401" ]]; then
        echo "capture service already listening on $ORIN_HOST:$REMOTE_PORT (http $code)"
        return 0
    fi
    if [[ -z "$ORIN_WEB" && -z "$ORIN_SCRIPTS" ]]; then
        fail "set ORIN_SCRIPTS to the absolute recorder scripts directory on $ORIN_HOST"
    fi
    if remote "ss -ltn 2>/dev/null | grep -q ':$REMOTE_PORT '"; then
        fail "port $REMOTE_PORT on $ORIN_HOST is already in use by another service; set CAPTURE_REMOTE_PORT (8080 is the llama-server)"
    fi
    [[ "$DRY" == "1" ]] && dry_arg="--dry-run"
    if [[ -n "$ORIN_WEB" ]]; then
        printf -v launcher '%q' "$ORIN_WEB"
    else
        local trace_dir
        trace_dir="$(tar -C "$REPO_ROOT/tools/studio" -cf - piper_capture_trace.py piper_capture_trace_start.sh |
            remote 'umask 077; d=$(mktemp -d /tmp/studio-capture.XXXXXXXX) && tar -xf - -C "$d" && printf "%s" "$d"')" \
            || fail "could not stage the capture trace recorder"
        [[ "$trace_dir" =~ ^/tmp/studio-capture\.[A-Za-z0-9]+$ ]] || fail "unexpected remote recorder directory"
        printf -v launcher 'bash %q %q' "$trace_dir/piper_capture_trace_start.sh" "$ORIN_SCRIPTS"
    fi
    [[ "$TOKEN" =~ ^[A-Za-z0-9_-]+$ ]] || fail "capture token contains unsupported characters"
    # The token travels over ssh stdin into a 0600 remote file; the tmux
    # command line carries only a launcher script path, never the token.
    printf '%s' "$TOKEN" | remote "umask 077; cat > /tmp/piper-web.token" \
        || fail "could not stage the capture token on $ORIN_HOST"
    launch_cmd="$launcher $REMOTE_PORT $dry_arg"
    {
        printf '#!/bin/bash\n'
        printf 'PIPER_WEB_TOKEN=$(cat /tmp/piper-web.token) || exit 1\n'
        printf 'export PIPER_WEB_TOKEN\n'
        printf 'rm -f /tmp/piper-web.token\n'
        printf 'exec bash -c '
        printf '%q' "$launch_cmd"
        printf '\n'
    } | remote "umask 077; cat > /tmp/piper-capture-launch.sh && chmod 700 /tmp/piper-capture-launch.sh" \
        || fail "could not stage the capture launcher on $ORIN_HOST"
    remote "tmux kill-session -t piper-capture 2>/dev/null || true; tmux new-session -d -s piper-capture 'bash /tmp/piper-capture-launch.sh > /tmp/piper_web.log 2>&1'" \
        || fail "could not start the capture service in tmux on $ORIN_HOST"
    echo "starting capture service on $ORIN_HOST:$REMOTE_PORT (log /tmp/piper_web.log)"
    for _ in $(seq 1 30); do
        code="$(remote_status_code)"
        if [[ "$code" == "200" || "$code" == "401" ]]; then
            echo "capture service ready (http $code)"
            return 0
        fi
        sleep 1
    done
    remote "tail -20 /tmp/piper_web.log" >&2 || true
    fail "capture service did not start"
}

start_tunnel() {
    local pid code
    if [[ -f "$STATE_DIR/tunnel.pid" ]] && kill -0 "$(cat "$STATE_DIR/tunnel.pid")" 2>/dev/null; then
        echo "tunnel already running (pid $(cat "$STATE_DIR/tunnel.pid"))"
    else
        if ss -ltn 2>/dev/null | grep -q ":$LOCAL_PORT "; then
            fail "local port $LOCAL_PORT is already in use"
        fi
        nohup ssh "${SSH_OPTS[@]}" -N -o ExitOnForwardFailure=yes \
            -L "127.0.0.1:$LOCAL_PORT:127.0.0.1:$REMOTE_PORT" "$ORIN_HOST" \
            > "$STATE_DIR/tunnel.log" 2>&1 &
        echo $! > "$STATE_DIR/tunnel.pid"
        echo "tunnel 127.0.0.1:$LOCAL_PORT -> $ORIN_HOST:$REMOTE_PORT (pid $(cat "$STATE_DIR/tunnel.pid"))"
    fi
    for _ in $(seq 1 20); do
        code="$(local_status_code)"
        if [[ "$code" == "200" ]]; then
            return 0
        fi
        if [[ "$code" == "401" ]]; then
            fail "capture service rejected the token in $TOKEN_FILE; another session may own it"
        fi
        sleep 1
    done
    fail "tunnel did not become usable; see $STATE_DIR/tunnel.log"
}

start_studio() {
    if ss -ltn 2>/dev/null | grep -q ":$STUDIO_PORT "; then
        local code pid cwd cmd
        code="$(curl -s -o /dev/null -w '%{http_code}' -m 2 \
            "http://127.0.0.1:$STUDIO_PORT/api/capture/status" 2>/dev/null || true)"
        if [[ "$RESTART_STUDIO" == "1" ]]; then
            pid="$(ss -ltnp 2>/dev/null | grep ":$STUDIO_PORT " | grep -oP 'pid=\K[0-9]+' | head -1)"
            [[ -n "$pid" ]] || fail "cannot find the process on :$STUDIO_PORT; stop it manually"
            cwd="$(readlink "/proc/$pid/cwd" 2>/dev/null || true)"
            cmd="$(tr '\0' ' ' < "/proc/$pid/cmdline" 2>/dev/null || true)"
            if [[ "$cwd" != "$REPO_ROOT/backend" || ( "$cmd" != *"app.main:create_app"* && "$cmd" != *"app.router:create_router_app"* ) ]]; then
                fail "port $STUDIO_PORT is held by pid $pid, which is not this Studio; refusing to restart"
            fi
            kill "$pid" 2>/dev/null || true
            for _ in $(seq 1 8); do kill -0 "$pid" 2>/dev/null || break; sleep 1; done
            kill -9 "$pid" 2>/dev/null || true
            echo "stopped Studio pid $pid"
        elif [[ "$code" == "200" || "$code" == "502" ]]; then
            echo "Studio already listening on :$STUDIO_PORT and capture-configured (reusing)"
            return 0
        else
            fail "Studio on :$STUDIO_PORT is not capture-configured (http ${code:-none}); restart it with --restart-studio or set STUDIO_PORT=8020"
        fi
    fi
    JCHENG_CAPTURE_URL="http://127.0.0.1:$LOCAL_PORT" \
    JCHENG_CAPTURE_TOKEN="$TOKEN" \
    ARMPI_DEVICE="${ARMPI_DEVICE:-agilex.piper-x}" \
    ARMPI_STUDIO_STATE_DIR="$STATE_DIR/studio" \
    PORT="$STUDIO_PORT" \
        "$REPO_ROOT/tools/studio/start_studio.sh" "${STUDIO_ARGS[@]}" --router \
        | tee "$STATE_DIR/studio.start.log"
    echo "Studio started; log $STATE_DIR/studio/console.log"
}

start_all() {
    ensure_token
    mkdir -p "$STATE_DIR"
    start_remote
    start_tunnel
    if [[ "$NO_STUDIO" == "1" ]]; then
        echo "capture service + tunnel up; Studio not started (--no-studio)"
    else
        start_studio
    fi
    local url="http://127.0.0.1:$STUDIO_PORT/#/capture-workbench"
    cat <<EOF

PiPER capture surface: $url
Token file:            $TOKEN_FILE (0600)
Stop (finalize + convert): $REPO_ROOT/tools/studio/start_capture.sh --stop
EOF
    if [[ "$OPEN" == "1" && "$NO_STUDIO" == "0" ]]; then
        command -v xdg-open >/dev/null 2>&1 && xdg-open "$url" >/dev/null 2>&1 || true
    fi
}

stop_all() {
    ensure_token
    local code pid
    code="$(local_status_code)"
    if [[ "$code" == "200" ]]; then
        curl -s -m 5 -X POST -H "X-Piper-Token: $TOKEN" \
            "http://127.0.0.1:$LOCAL_PORT/api/quit?convert=$CONVERT_ON_STOP" >/dev/null || true
        echo "remote quit requested (convert=$CONVERT_ON_STOP); it finalizes in the background"
    else
        echo "capture service not reachable on 127.0.0.1:$LOCAL_PORT (http ${code:-none}); remote quit skipped"
    fi
    if [[ -f "$STATE_DIR/studio/console.pid" ]]; then
        pid="$(cat "$STATE_DIR/studio/console.pid")"
        if kill -0 "$pid" 2>/dev/null; then
            kill "$pid" 2>/dev/null || true
            for _ in $(seq 1 5); do kill -0 "$pid" 2>/dev/null || break; sleep 1; done
            kill -9 "$pid" 2>/dev/null || true
        fi
        rm -f "$STATE_DIR/studio/console.pid"
    fi
    if [[ -f "$STATE_DIR/tunnel.pid" ]]; then
        pid="$(cat "$STATE_DIR/tunnel.pid")"
        kill "$pid" 2>/dev/null || true
        rm -f "$STATE_DIR/tunnel.pid"
    fi
    echo "stopped (Studio, tunnel). The operator service exits after finalizing."
}

status_all() {
    ensure_token
    local code tunnel="none" studio="down"
    [[ -f "$STATE_DIR/tunnel.pid" ]] && tunnel="$(cat "$STATE_DIR/tunnel.pid")"
    code="$(local_status_code)"
    if [[ "$code" == "200" ]]; then
        echo "capture: $ORIN_HOST:$REMOTE_PORT via 127.0.0.1:$LOCAL_PORT"
        curl -s -H "X-Piper-Token: $TOKEN" "http://127.0.0.1:$LOCAL_PORT/api/status" \
            | python3 -m json.tool 2>/dev/null | sed -n '1,30p' || true
    else
        echo "capture: not reachable (http ${code:-none})"
    fi
    echo "tunnel pid: $tunnel"
    if curl -sf -m 2 "http://127.0.0.1:$STUDIO_PORT/api/health" >/dev/null 2>&1; then
        studio="http://127.0.0.1:$STUDIO_PORT"
    fi
    echo "studio: $studio"
}

case "$ACTION" in
    start) start_all ;;
    stop) stop_all ;;
    status) status_all ;;
esac
