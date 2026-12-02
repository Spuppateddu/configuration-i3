#!/usr/bin/env bash
# GPU load as JSON (deflisten): {"has":true,"pct":38,"tip":"…"}, every 2s.
# `gpu.sh --detect` prints the source (nvidia, amd or none) and exits — screen.sh
# uses it to budget the segment's width only on machines that draw it.
#
# NVIDIA: nvidia-smi, the proprietary driver's own tool, in its loop mode (one
# process, not a fork every tick). AMD: amdgpu's sysfs files. Intel has no
# unprivileged load counter (intel_gpu_top needs root), so it gets no segment.

REPO="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)"
source "$REPO/scripts/emit_lib.sh" || exit 1   # json_escape

INTERVAL=2

# First amdgpu card that reports a load. Sets AMD_DEV.
amd_dev() {
    local f
    for f in /sys/class/drm/card*/device/gpu_busy_percent; do
        [ -r "$f" ] || continue
        AMD_DEV=${f%/gpu_busy_percent}
        return 0
    done
    return 1
}

detect() {
    if command -v nvidia-smi >/dev/null 2>&1 && nvidia-smi -L >/dev/null 2>&1; then
        echo nvidia
    elif amd_dev; then
        echo amd
    else
        echo none
    fi
}

# emit PCT TIP
emit() {
    local tip
    json_escape tip "$2"
    printf '{"has":true,"pct":%s,"tip":"%s"}\n' "$1" "$tip"
}

nvidia_loop() {
    local name util used total temp
    # -i 0: the first GPU only, so a two-card machine still emits one line a tick.
    # Re-run when it exits (driver reload): eww never respawns a dead deflisten.
    while true; do
        nvidia-smi -i 0 --format=csv,noheader,nounits -l "$INTERVAL" \
            --query-gpu=name,utilization.gpu,memory.used,memory.total,temperature.gpu 2>/dev/null |
        while IFS=, read -r name util used total temp; do
            util=${util// /}
            case "$util" in ''|*[!0-9]*) continue ;; esac
            emit "$util" "${name# }: ${util}% load, VRAM ${used// /}/${total// /} MiB, ${temp// /}°C"
        done
        sleep 5
    done
}

amd_loop() {
    local pct used total temp t tip
    while true; do
        pct=$(cat "$AMD_DEV/gpu_busy_percent" 2>/dev/null)
        case "$pct" in ''|*[!0-9]*) sleep "$INTERVAL"; continue ;; esac
        tip="GPU: ${pct}% load"
        used=$(cat "$AMD_DEV/mem_info_vram_used" 2>/dev/null)
        total=$(cat "$AMD_DEV/mem_info_vram_total" 2>/dev/null)
        [ -n "$used" ] && [ -n "$total" ] \
            && tip="$tip, VRAM $(( used / 1048576 ))/$(( total / 1048576 )) MiB"
        for t in "$AMD_DEV"/hwmon/hwmon*/temp1_input; do
            [ -r "$t" ] && temp=$(cat "$t") && tip="$tip, $(( temp / 1000 ))°C"
            break
        done
        emit "$pct" "$tip"
        sleep "$INTERVAL"
    done
}

SRC=$(detect)
if [ "$1" = --detect ]; then
    echo "$SRC"
    exit 0
fi

case "$SRC" in
    nvidia) nvidia_loop ;;
    amd)    amd_dev; amd_loop ;;
    *)      # Hidden for good. Stay alive: eww reads an exited listener as an error.
            printf '{"has":false,"pct":0,"tip":""}\n'
            exec sleep infinity ;;
esac
