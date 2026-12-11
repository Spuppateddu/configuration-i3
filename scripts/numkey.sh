#!/usr/bin/env bash
# The number keys, and the other keys the layer desktop takes over, go through
# here. In i3 the first `bindsym` of a key wins, so a .local file written by
# desktop_mode.sh cannot rebind $mod+1: config's own line always beats it. So
# config binds the keys to this script, which looks at the mode each time:
#
#   layer desktop on  (~/.i3rc/85-layer-mode.local exists) → a tick for layers.py
#   otherwise                                              → exactly what the key did before
#
#   numkey.sh view <n>      $mod+<n>          workspace n   | layer n
#   numkey.sh send <n>      $mod+Shift+<n>    float.sh send | window to layer n
#   numkey.sh next|prev     $mod+Control+→/←  workspace     | layer
#   numkey.sh output-focus  $mod+o            focus the other monitor
#   numkey.sh output-send   $mod+Shift+o      window to the other monitor
#   numkey.sh pin           $mod+Shift+a      sticky toggle | pin to every layer
#
# Workspace 10 ($mod+0) has no layer: in the layer desktop it does nothing.
set -u

HERE="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
LAYER_FILE=${I3RC_LAYER_FILE:-$HOME/.i3rc/85-layer-mode.local}

usage() {
    printf 'usage: %s view|send <n> | next | prev | output-focus | output-send | pin\n' "${0##*/}" >&2
    exit 2
}

tick() { i3-msg -q -t send_tick "layers $*"; }

verb=${1:-}
arg=${2:-}
case $verb in
    view|send) [[ $arg =~ ^[0-9]+$ ]] || usage ;;
    next|prev|output-focus|output-send|pin) [ -z "$arg" ] || usage ;;
    *) usage ;;
esac

if [ -e "$LAYER_FILE" ]; then
    case $verb in
        view|send) [ "$arg" -ge 1 ] && [ "$arg" -le 9 ] && tick "$verb" "$arg" ;;
        next|prev) tick "$verb" ;;
        output-focus) i3-msg -q focus output next; "$HERE/warp_pointer.sh" ;;
        output-send) tick send-output ;;
        pin)         tick pin ;;
    esac
    exit 0
fi

case $verb in
    view)         i3-msg -q "workspace $arg"; "$HERE/warp_pointer.sh" ;;
    send)         exec "$HERE/float.sh" send "$arg" ;;
    next|prev)    i3-msg -q "workspace $verb"; "$HERE/warp_pointer.sh" ;;
    output-focus) i3-msg -q focus output next; "$HERE/warp_pointer.sh" ;;
    output-send)  i3-msg -q move container to output next; exec "$HERE/float.sh" fit ;;
    # i3's own pin: a floating window shown on every workspace of its monitor.
    pin)          i3-msg -q sticky toggle ;;
esac
