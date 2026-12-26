#!/bin/sh
# Usage: sh examples/linux-output/null-test.sh target/linux-output
# Run only a private server with a null sink. Never load the system startup script.
set -eu
player=${1:?expected the compiled linux_output.main program}
dir=$(mktemp -d)
pid=
cleanup() {
    if [ -n "$pid" ]; then
        kill "$pid" 2>/dev/null || true
        wait "$pid" || true
    fi
    rm -rf -- "$dir"
}
trap cleanup EXIT
trap 'exit 1' HUP INT TERM
export HOME="$dir" XDG_RUNTIME_DIR="$dir" XDG_CONFIG_HOME="$dir"
export PULSE_RUNTIME_PATH="$dir" PULSE_STATE_PATH="$dir" PULSE_COOKIE="$dir/cookie"
export PULSE_SERVER="unix:$dir/native" PULSE_SINK=baudio_null
export DBUS_SESSION_BUS_ADDRESS="unix:path=$dir/no-bus"
pulseaudio -n --daemonize=no --use-pid-file=no --exit-idle-time=-1 \
    --realtime=no --high-priority=no --log-target=stderr --log-level=error \
    --load="module-null-sink sink_name=baudio_null format=float32le rate=48000 channels=2" \
    --load="module-native-protocol-unix socket=$dir/native auth-anonymous=1" &
pid=$!
attempts=0
while [ ! -S "$dir/native" ]; do
    kill -0 "$pid"
    attempts=$((attempts + 1))
    if [ "$attempts" -gt 100 ]; then echo "PulseAudio startup timed out" >&2; exit 1; fi
    sleep 0.05
done
"$player" "$dir/native"
