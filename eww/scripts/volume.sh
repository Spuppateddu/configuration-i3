#!/usr/bin/env bash
# Default sink volume as JSON (deflisten); "scroll up|down" adjusts the level.

REPO="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)"
source "$REPO/scripts/emit_lib.sh" || exit 1   # resubscribe_loop

# EasyEffects' own sink sits between every app and the sound card, so its
# volume multiplies with the one the bar shows. Nothing should ever move it,
# but something did (33%, about -29dB): the bar at the top and still quiet.
# It is pinned at 100% here, on every sink event, so the bar is the only level.
# Its own change sends one more event, which finds it at 100% and stops.
pin_easyeffects() {
    local line
    line=$(pactl get-sink-volume easyeffects_sink 2>/dev/null) || return 0
    [ -n "$line" ] || return 0
    if printf '%s\n' "$line" | grep -o '[0-9]*%' | grep -qv '^100%$'; then
        pactl set-sink-volume easyeffects_sink 100%
    fi
}

# One `wpctl` line carries both fields: "Volume: 0.30 [MUTED]". wpctl, not
# pactl — it reads back the same sink the setters below write. `10#`: "05".
emit() {
    local line vol int frac lvl=0 mut=false
    pin_easyeffects
    line=$(wpctl get-volume @DEFAULT_AUDIO_SINK@ 2>/dev/null)
    case "$line" in *"[MUTED]"*) mut=true ;; esac
    vol=${line#*Volume: }
    vol=${vol%% *}
    case "$vol" in
        [0-9]*.[0-9]*)
            int=${vol%%.*}
            frac=${vol#*.}00
            lvl=$(( 10#$int * 100 + 10#${frac:0:2} ))
            ;;
    esac
    printf '{"level":%s,"muted":%s}\n' "$lvl" "$mut"
}

# `-l 1.0` is the same cap XF86AudioRaiseVolume (`config`) and the slider
# (`eww.yuck`) use — pactl has no
# ceiling at all and would walk the sink arbitrarily far into software boost.
if [ "$1" = "scroll" ]; then
    if [ "$2" = "up" ]; then
        wpctl set-volume -l 1.0 @DEFAULT_AUDIO_SINK@ 3%+
    else
        wpctl set-volume @DEFAULT_AUDIO_SINK@ 3%-
    fi
    exit 0
fi

# The trailing `#` is load-bearing: pactl also emits `on sink-input #N`, one per
# stream, so a plain "on sink" match re-ran emit for every browser tab.
events() { pactl subscribe | grep --line-buffered -E "on sink #"; }

# Reconnects on its own — a PipeWire/Pulse restart ends `pactl subscribe`, and
# eww never respawns a deflisten that exited. See scripts/emit_lib.sh.
resubscribe_loop "" emit events
