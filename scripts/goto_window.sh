#!/usr/bin/env bash
# Go to a window wherever it is, and focus it: its workspace, its layer in the layer
# desktop, its monitor. Back in sight first when $mod+x or $mod+z (b-blank) hides it.
#   goto_window.sh <X window id>
# The tmux repo's agent_alert.sh calls it when you click an agent's notification.
# exit 1 = i3 has no such window.
set -u

HERE="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
LAYER_FILE=${I3RC_LAYER_FILE:-$HOME/.i3rc/85-layer-mode.local}
BLANK=${I3RC_BLANK:-$HOME/.local/bin/b-blank}

win=${1:-}
[[ $win =~ ^[0-9]+$ ]] || { printf 'usage: %s <X window id>\n' "${0##*/}" >&2; exit 2; }

# con id, workspace name, and the key of its $mod+z cover ("-": not covered).
find_window() {
    i3-msg -t get_tree | jq -r --argjson w "$win" '
        [.. | objects | select(.type? == "workspace") | .name as $ws
            | recurse(.nodes[]?, .floating_nodes[]?) | select(.window == $w)
            | [.id, ((.marks // []) | map(select(startswith("_b-cover-")))[0] // "-" | ltrimstr("_b-cover-")), $ws]
        ][0] // empty | @tsv'
}

# The cover with key $1, a window of its own in the place of the hidden one.
find_cover() {
    i3-msg -t get_tree | jq -r --arg i "b-blank-cover-$1" \
        '[.. | objects | select(.window_properties?.instance? == $i) | .id][0] // empty'
}

is_focused() {
    i3-msg -t get_tree | jq -e --argjson c "$1" 'any(.. | objects; .id? == $c and .focused? == true)' >/dev/null
}

go() { # con_id
    if [ -e "$LAYER_FILE" ]; then
        # Only layers.py may change the layer: a plain focus on another layer is undone.
        i3-msg -q -t send_tick "layers goto $1"
        for _ in $(seq 50); do is_focused "$1" && return 0; sleep 0.02; done
    fi
    # Also when the layer daemon does not answer.
    i3-msg -q "[con_id=$1] focus"
}

IFS=$'\t' read -r con cover ws < <(find_window)
[ -n "${con:-}" ] || exit 1

if [ "$cover" != - ] && [ -x "$BLANK" ]; then
    # $mod+z on the cover brings the window back in its place.
    cover_con=$(find_cover "$cover")
    if [ -n "$cover_con" ]; then go "$cover_con"; "$BLANK" window; fi
elif [[ $ws == off-* ]] && [ ! -e "$LAYER_FILE" ] && [ -x "$BLANK" ]; then
    # $mod+x on a workspace that is off turns it on again.
    go "$con"
    "$BLANK"
fi
go "$con"
"$HERE/warp_pointer.sh"
