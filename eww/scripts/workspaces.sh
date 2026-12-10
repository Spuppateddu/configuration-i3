#!/usr/bin/env bash
# Emits i3 workspaces grouped by output as JSON, on every workspace/output event.
# Shape: {"HDMI-1":[{num,name,label,cmd,focused,visible,urgent},...], "eDP-1":[...]}
#
# In the layer desktop ($mod+y) the same tiles show layers instead: those with a
# window, plus the active one, from the file layers.py writes. layers.py sends a
# tick after each change, so ticks are an event here too (they are rare).

REPO="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)"
source "$REPO/scripts/emit_lib.sh" || exit 1   # resubscribe_loop
source "$REPO/scripts/runtime_lib.sh" || exit 1  # i3rc_runtime_dir

LAYER_FILE=${I3RC_LAYER_FILE:-$HOME/.i3rc/85-layer-mode.local}
LAYER_BAR_FILE="$(i3rc_runtime_dir)/i3rc-layers-bar.json"

# `cmd` is the button's whole onclick line — eww runs it through `sh -c`, so it
# is escaped twice here: i3str for i3's parser, @sh for the shell.
#
# num == -1 means no numeric prefix, and `workspace number -1` is a silent
# no-op, so those switch by name; `number` otherwise, since it survives renames.
# off-N is a workspace b-blank turned off (best-linux-environment): it holds N's windows, unseen.
# A tile per layer. `focused` only on the monitor that has the focus, so the
# other monitor's active layer reads like a visible, unfocused workspace.
# A click focuses that monitor first: layers.py acts on the focused one.
emit_layers() {
    jq -c --argjson ws "$(i3-msg -t get_workspaces 2>/dev/null || echo '[]')" '
        ([$ws[] | select(.focused) | .output][0]) as $fo
        | to_entries
        | map(.key as $o | .value.active as $a
              | {key: $o,
                 value: (.value.layers
                         | map({num: ., name: tostring, label: tostring,
                                cmd: ("i3-msg -q focus output " + ($o | @sh)
                                      + "; i3-msg -q -t send_tick "
                                      + ("layers view \(.)" | @sh)),
                                focused: (. == $a and $o == $fo),
                                visible: (. == $a), urgent: false}))})
        | from_entries' "$LAYER_BAR_FILE" 2>/dev/null || echo '{}'
}

emit() {
    if [ -e "$LAYER_FILE" ] && [ -r "$LAYER_BAR_FILE" ]; then
        emit_layers
        return
    fi
    i3-msg -t get_workspaces 2>/dev/null | jq -c '
        def i3str: "\"" + (gsub("\\\\"; "\\\\") | gsub("\""; "\\\"")) + "\"";
        map(select(.name | startswith("off-") | not))
        | group_by(.output)
        | map({key: .[0].output,
               value: map({num, name,
                           label: (.name | sub("^[0-9]+: *"; "")),
                           cmd: ("i3-msg " + ((if .num >= 0
                                               then "workspace number \(.num)"
                                               else "workspace " + (.name | i3str)
                                               end) | @sh) + " >/dev/null"),
                           focused, visible, urgent})})
        | from_entries' 2>/dev/null || echo '{}'
}

events() { i3-msg -t subscribe -m '["workspace","output","tick"]'; }

# Reconnects on its own — an i3 restart drops the subscription, and eww never
# respawns a deflisten that exited. See scripts/emit_lib.sh.
resubscribe_loop "" emit events
