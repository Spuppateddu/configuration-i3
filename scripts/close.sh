#!/usr/bin/env bash
# $mod+q: close the focused window. i3's `kill` asks the window to close
# (WM_DELETE_WINDOW), and eww ignores that: the bar's calendar popup stayed up.
# So on the popup this closes it through eww; on any other window it is `kill`,
# exactly as before.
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
exec i3-msg -q kill
