#!/usr/bin/env bash
# $mod+q: close the focused window. i3's `kill` asks the window to close
# (WM_DELETE_WINDOW), and eww ignores that: the bar's calendar popup stayed up.
# So on the popup this closes it through eww; on any other window it is `kill`,
# exactly as before, except in the layer desktop (below).
set -u

title="$(i3-msg -t get_tree | jq -r 'first(.. | objects | select(.focused? == true))
    | .window_properties.title // ""')"

if [ "$title" = "Eww - calendar" ]; then
    source "$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)/eww_lib.sh" || exit 1
    # Its id is cal-<output> (eww.yuck), one per bar: close every open one.
    "$EWW" --config "$CFG" active-windows 2>/dev/null \
        | awk -F': ' '$2 == "calendar" { print $1 }' \
        | while read -r id; do "$EWW" --config "$CFG" close "$id"; done
    exit 0
fi
# The layer desktop ($mod+y): the focused window is meant to be on the active
# layer, but layers.py pulls it back only after i3 has moved it (a window
# closed, an app grabbing the focus), so for a moment it can sit on another
# layer. A $mod+q in that moment closed a window you could not even click. So
# here only a window of its monitor's active layer is closed, or a pinned one
# (in every layer), or one with no layer yet (just opened: it joins the active
# one). Never a hidden one ($mod+x), never layers.py's invisible focus holder.
LAYER_FILE=${I3RC_LAYER_FILE:-$HOME/.i3rc/85-layer-mode.local}
if [ -e "$LAYER_FILE" ]; then
    source "$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)/runtime_lib.sh" || exit 1
    dir="$(i3rc_runtime_dir)"
    # Active layer per output: layers.py's state, or the bar file it writes
    # after every change (the state file only exists once a layer changed).
    act="$(jq -c '.active // {}' "$dir/i3rc-layers.json" 2>/dev/null \
        || jq -c 'map_values(.active)' "$dir/i3rc-layers-bar.json" 2>/dev/null \
        || echo '{}')"
    ok="$(i3-msg -t get_tree | jq -r --argjson act "$act" '
        first(.nodes[] | select(.type == "output") | .name as $out
              | .. | objects | select(.focused? == true)
              | { out: $out, c: . }) // empty
        | .c as $c
        | ([ ($c.marks // [])[] | select(test("^layer[1-9]_[0-9]+$"))
             | select(endswith("_\($c.id)")) | .[5:6] | tonumber ] | first) as $lay
        | if $c.window == null then "no"
          elif ($c.window_properties.class // "") == "i3rc-layer-void" then "no"
          elif any(($c.marks // [])[]; . == "layerhide_\($c.id)") then "no"
          elif $c.sticky or $lay == null then "yes"
          elif $lay == ($act[.out] // 1) then "yes"
          else "no" end')"
    [ "$ok" = "yes" ] || exit 0
fi
exec i3-msg -q kill
