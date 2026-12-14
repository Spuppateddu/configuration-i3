#!/usr/bin/env bash
# `focus_dir.sh <left|right|up|down>`: i3's own focus walks floating windows in
# list order, blind to where they sit. This picks the nearest one on screen.

# Never leaves the focused monitor: nothing that way means focus stays put (a
# wall). Switching monitor is only done with the output focus keys.
#
# In the layer desktop ($mod+y, layers.py) only the windows of the focused
# window's layer — the active one — are candidates: the others take no clicks,
# so they must take no keyboard focus either. A window's layer is its mark
# layer<N>_<con_id>; one with no mark yet counts as the active layer. A pinned
# (sticky) window is in every layer: layers.py keeps its mark on the active
# layer, and it is a candidate from any layer.

set -u

dir="${1:-}"
[[ "$dir" =~ ^(left|right|up|down)$ ]] || { echo "usage: $0 left|right|up|down" >&2; exit 2; }

SCRIPTS="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
LAYER_FILE=${I3RC_LAYER_FILE:-$HOME/.i3rc/85-layer-mode.local}
layers=false
[ -e "$LAYER_FILE" ] && layers=true

# Two centres are level on an axis when closer than this percent of the smaller
# window there (at least LEVEL_PX). Level on both: a pile.
#
# No loops: every press goes strictly forward in one fixed order — centre on the
# forward axis, then con id — so a run of presses one way always ends at a wall.
# A pile is walked in that order too: by position when its windows sit a few
# pixels apart, by con id when they sit exactly on top of each other. Stepping
# a near-pile by con id alone went back and forth between its windows forever
# and never reached the ones past it.
LEVEL_PCT=${I3RC_FOCUS_LEVEL_PCT:-10}
LEVEL_PX=${I3RC_FOCUS_LEVEL_PX:-20}

# How much a step sideways costs against a step forward. Windows sharing a row
# (for left/right) or a column (for up/down) pay nothing sideways.
SIDE_WEIGHT=${I3RC_FOCUS_SIDE_WEIGHT:-2}

JQ_DESC='def desc: recurse(.nodes[]?, .floating_nodes[]?);'

# Reads the tree on stdin, prints "native", or the con id to focus, or nothing.
JQ_PICK="$JQ_DESC"'
def win: desc | select(.window != null and (.nodes | length) == 0);
# Tiled path from a con down to the focused one: each parent layout, the index
# of the child taken and how many children it has.
def steps: if .focused then [] else . as $p
  | (.nodes | to_entries[] | select([.value | desc | select(.focused)] | length > 0)) as $e
  | [{ layout: $p.layout, i: $e.key, n: ($p.nodes | length) }] + ($e.value | steps) end;
# i3 focus moves inside the workspace only when some parent on the path, laid
# out along $dir, has a child that way. Otherwise it would cross monitors.
def room: (if $dir == "left" or $dir == "right" then ["splith", "tabbed"]
           else ["splitv", "stacked"] end) as $lay
  | any(steps[]; (.layout as $l | $lay | index($l))
                 and (if $dir == "left" or $dir == "up" then .i > 0 else .i < .n - 1 end));
# The layer digit from the layer<N>_<con_id> mark, "" when there is none. Only
# the mark with this con'"'"'s own id counts, as in layers.py layer_of(): a window
# can keep a stale layer<N>_<old id> mark (its con id changed), and reading
# that one put it in the wrong layer, so h/l found nothing to focus.
def layer: (.id | tostring) as $id
  | [(.marks // [])[] | select(test("^layer[1-9]_" + $id + "$"))] | (first // "") | .[5:6];
def mid: { x: (.rect.x + .rect.width / 2), y: (.rect.y + .rect.height / 2) };
# Forward axis and side axis for the direction, and the sign of "forward".
def axes: if $dir == "left" or $dir == "right" then ["x", "y", "width", "height"]
          else ["y", "x", "height", "width"] end;
def sign: if $dir == "left" or $dir == "up" then -1 else 1 end;

[desc | select(.type == "workspace")] as $wss
| ([$wss[] | select([desc | select(.focused)] | length > 0)] | first) as $ws
| (if $ws == null then null else [$ws | win | select(.focused)] | first end) as $cur
| if $ws == null then empty
  elif $cur == null or ($cur.floating | test("_on$") | not) then
    if ($ws | room) then "native" else empty end
  else
    axes as [$f, $s, $fl, $sl]
    | ($cur | mid) as $c
    | ($cur | layer) as $cl
    | [ $ws | win | select(.id != $cur.id)
        | select(($layers | not) or .sticky
                 or (layer as $l | $l == $cl or $l == "" or $cl == ""))
        | select(.window_properties.class != "i3rc-layer-void")
        # Hidden by $mod+x in the layer desktop (layers.py): not there to focus.
        | select([(.marks // [])[] | select(startswith("layerhide_"))] | length == 0)
        | (mid) as $m
        | ((($m[$f] - $c[$f]) * sign)) as $fwd
        | (($m[$s] - $c[$s]) | fabs) as $side
        # Rows overlap on the side axis: no sideways cost.
        | (if .rect[$s] < $cur.rect[$s] + $cur.rect[$sl]
              and $cur.rect[$s] < .rect[$s] + .rect[$sl] then 0 else $side end) as $cost
        | ([$lvl, ([.rect[$fl], $cur.rect[$fl]] | min) * $pct / 100] | max) as $lf
        | ([$lvl, ([.rect[$sl], $cur.rect[$sl]] | min) * $pct / 100] | max) as $ls
        # Ahead means in the same row, or else inside the 45 degree cone.
        | if $fwd > $lf and ($cost == 0 or $fwd >= $side)
          then { id, m: $m, rect, score: [1, $fwd + $sw * $cost, 0] }
          elif ($fwd | fabs) <= $lf and $side <= $ls
               and ($fwd > 0 or ($fwd == 0 and ((.id - $cur.id) * sign) > 0))
          # Same pile: the next one that way, before anything farther off. Only
          # forward (or, exactly level, a con id further that way): never back.
          then { id, m: $m, rect, score: [0, $fwd, ((.id - $cur.id) | fabs)] }
          else empty end ] as $cands
    | ($cands | min_by(.score)) as $best
    | if $best == null then empty
      # Landing on a pile: enter it at its first window that way (position,
      # then con id), so the next presses walk all of it.
      else [ $cands[] | select(((.m.x - $best.m.x) | fabs)
                    <= ([$lvl, ([.rect.width, $best.rect.width] | min) * $pct / 100] | max)
                and ((.m.y - $best.m.y) | fabs)
                    <= ([$lvl, ([.rect.height, $best.rect.height] | min) * $pct / 100] | max)) ]
           | min_by([.m[$f] * sign, .id * sign]) | .id
      end
  end'

pick="$(i3-msg -t get_tree | jq -r --arg dir "$dir" --argjson layers "$layers" \
    --argjson lvl "$LEVEL_PX" --argjson pct "$LEVEL_PCT" --argjson sw "$SIDE_WEIGHT" "$JQ_PICK")"

case "$pick" in
    native) i3-msg -q "focus $dir" ;;
    "")     exit 0 ;;
    *)      i3-msg -q "[con_id=$pick] focus" ;;
esac
"$SCRIPTS/warp_pointer.sh"
