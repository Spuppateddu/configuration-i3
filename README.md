# .i3rc

My i3 window manager setup: Gruvbox Dark palette, eww top bar (per-monitor
workspaces, waiting updates, volume, calendar popup, system tray), rofi launcher, solid
Gruvbox-dark background, picom compositing, dunst notifications, and
mpd + ncmpcpp for offline music.

**Windows float by default** — i3 runs here as a normal desktop, not a tiling
WM. `$mod+Control+space` switches the whole desktop to plain tiling and back,
and `$mod+y` to the layer desktop and back.
See [Floating desktop](#floating-desktop) and [Layer desktop](#layer-desktop) below.

Floating, the default — windows overlap, each with its own title bar:

![i3 floating: an alacritty window over Firefox, under the eww bar](./pictures/i3_floating.png)

Tiling, one `$mod+Control+space` away — every window takes a share of the screen:

![i3 tiling: fastfetch, the temperature logger and Firefox sharing the screen](./pictures/i3_tiling.png)

- **Install on a new machine:** run `./setup.sh` (idempotent — also builds eww from source; the font — Cascadia Code NF, the only one this repo names — and the cursor theme come from *best-linux-environment*). Full breakdown in [INSTALL.md](./INSTALL.md).
- **Main i3 config:** [config](./config)
- **Top bar:** [eww/](./eww/) — `eww.yuck` (layout/widgets), `eww.scss` (style), `scripts/` (data sources)
- **Launcher themes:** [rofi/](./rofi/)
- **Compositor:** [picom/picom.conf](./picom/picom.conf)
- **Notifications:** [dunst/dunstrc](./dunst/dunstrc) — [dunst/sound.sh](./dunst/sound.sh) plays a sound for each one, except low urgency and key feedback (player, desktop, theme). `$mod+i` opens the oldest one, or closes it if it has nothing to open
- **Music daemon:** [mpd/mpd.conf](./mpd/mpd.conf) + [ncmpcpp/config](./ncmpcpp/config) — started on demand by `mpd.socket`, never at login
- **Scripts:** [scripts/](./scripts/) — bar launcher, power menu, media transport

> Bluetooth is the blueman tray icon in the bar's systray.
> [`scripts/bluetooth_menu.sh`](./scripts/bluetooth_menu.sh) is a rofi
> alternative to it, kept but **not bound to anything** — add a `bindsym` in
> `config.local` if you want it.

> Right-click the volume in the bar for [`scripts/audio_menu.sh`](./scripts/audio_menu.sh):
> a rofi list of outputs and inputs (one row per port, e.g. Speakers / Headphones).
> Pick one and apps already playing move to it. "Advanced…" opens pavucontrol.

## On its own, or as part of best-linux-environment

Both work, and this repo is written not to care which one ran it.

**On its own** — clone it **to `~/.i3rc`** and run [`setup.sh`](./setup.sh).
The path is not a convention here: i3's config format has no way to refer to its
own directory, so the 17 `exec` lines in [config](./config) name `~/.i3rc`
literally, and `setup.sh` refuses to run from anywhere else rather than
half-working at runtime. Two things are deliberately *not* in this repo because
they are shared with the terminal and the editor — the **font** (Cascadia Code NF)
and the **cursor theme**; install those by hand from
[INSTALL.md §3](./INSTALL.md) when you go standalone.

**As part of a whole machine** —
[**best-linux-environment**](https://github.com/Spuppateddu/best-linux-environment)
sets up an entire Ubuntu box, and this is one of the config repos it manages.
Its `./setup.sh` clones this one into `~/linux-configuration/i3`, leaves
`~/.i3rc` behind as a symlink to it — which is what satisfies the path check
above — and then calls [`install.sh`](./install.sh), the thin wrapper that runs
`setup.sh` and live-reloads i3 and the eww bar afterwards. It also owns the
font and the cursor theme, and installs the programs the keybinds assume
(alacritty, firefox, flameshot), so there is nothing left to do by hand.

## Floating desktop

Every window opens **floating**, with a real draggable title bar, as a tall
rectangle: 45% of the screen wide × the full height. Two
stand side by side. Click-to-focus, not
focus-follows-mouse.

A new window lands on a **random free spot that keeps the window you came from
in sight**. `float.sh` lays 9 candidate spots across the middle of the usable workspace,
measures at each one how much of the previously focused window the new frame
would hide, and draws at random among all the spots that hide **at most a
quarter** of it — so you always keep three quarters of the old window and all of
the new one, and no two windows opened in a row land in the same place. It is
not just left or right: dead centre, a little up and to the right, low on the
left, all of them come up, whichever ones happen to leave the old window
readable. If the spot drawn is within 48px of another window, a gap or an
overlap, the new window slides that last bit so the two sit **edge to edge**
(`I3RC_SNAP_PX`, 0 turns it off).

The rest is tie-breaking you rarely notice:

- **Nothing else open** — dead centre, every time.
- **Spots that also leave the other windows alone** win the draw whenever there
  are any, so free screen is used before something gets buried.
- **A full screen**, where every spot hides more than a quarter, draws among the
  least-hiding spots instead of giving up and stacking.
- **The edges are free to use** — the outer spots sit flush against the borders
  of the usable workspace, with no gap.

**No window goes over the bar.** `float.sh guard` watches every window move
(from X, because i3 sends no event when an app moves or resizes itself, or when
you drag it). When things stop moving for 0.3s, any floating window whose top is
above the bar is pulled back down to it, and one taller than the screen is
shrunk to fit. Fullscreen windows and flameshot are left alone.

`$mod+Shift+h/j/k/l` is **layout-aware** — i3 cannot be, so
[`scripts/float.sh`](./scripts/float.sh) decides per keypress:

| | floating window | tiled window |
|---|---|---|
| `$mod+Shift+h` / `l` | one step left / right over five stops — left edge, halfway, centre, halfway, right edge — same size; stops at the edge | move it left / right |
| `$mod+Shift+k` | one step bigger on the ladder full → half → tall → small → tiny, centred vertically, left edge kept; stops at full | move it up |
| `$mod+Shift+j` | one step smaller on the same ladder, centred vertically, left edge kept; stops at tiny | move it down |

The ladder's steps: **full** (the whole screen below the bar — still a floating
window, not fullscreen), **half** (50% × 100% of the screen; only the
size changes, the left edge stays), **tall**
(45% × 100%), **small** (30% × 80%: about the size of a quarter of the
screen, but turned upright, taller than wide), **tiny** (21% × 57%: half the
area of small, same upright shape, but never under 500 px wide, the smallest
Firefox accepts). A window in none of these shapes
goes to tall on `k` and to small on `j`.

The arrow keys (`$mod+Shift+←↓↑→`) never snap: on a floating window they nudge
it a few pixels. `$mod+Shift+space` tiles the focused window, and `Super+Down`
stashes it in the scratchpad — the closest thing i3 has to a minimise.

`$mod+h/j/k/l` (and `$mod+←↓↑→`) move focus by **position**, through
[`scripts/focus_dir.sh`](./scripts/focus_dir.sh): i3's own focus walks floating
windows in list order, blind to where they sit. From a floating window it picks
the nearest window that way on the focused monitor, comparing centres, so a huge
window still has a left and a right. Nothing that way: focus stays put. Windows
stacked on the same spot, or nearly, are a pile, walked one by one in a fixed
order. Every press only goes forward in that order, so pressing one key again
and again never loops: it walks every window that way, then stops at a wall. From a tiled
window it is plain i3 focus.

`$mod+r` is layout-aware the same way, through
[`scripts/window_mode.py`](./scripts/window_mode.py): a tiled window gets i3's
own resize mode, a floating one gets a mode that sizes **one edge at a time**
and moves the window with the arrow keys.

| | floating window |
|---|---|
| `h/j/k/l` | push that edge outward; stops flush against the next window, press again to go over it |
| `H/J/K/L` | pull the same edge back in; stops flush where it leaves a window it was covering |
| `←↓↑→` | move the window, size unchanged; stops flush against the next window in the way, press again to go over it |
| `Return` / `Escape` / `$mod+r` | leave the mode |

Sizing never touches the opposite edge, so you size a window against whichever
corner you want it in. Growing stops dead at the usable workspace and a move
stops flush against it, so a floating window can never end up off the monitor;
shrinking always works, down to 120×80. Every key also stops flush against
the other floating windows, so two windows line up edge to edge with no gap: a
move or a grow at the window it runs into, a shrink at the edge of a window it
was covering. Hold the key and it stays parked there; let go and press it again
and it goes over the other window at the usual speed (a shrink just goes on). Only
windows you can see count: one on another workspace, or wholly hidden under the
windows stacked above it, is ignored (the window you move never counts as
hiding one). New windows snap by the same rule. A press more than 80ms after the
last one counts as "again" (`I3RC_MODE_REPRESS_MS`): a held key repeats every 20ms. That makes the whole window keyboard-
only: size it with `hjkl`, then place it with the arrows.

The keys never touch the window directly. Every key in the mode is a `nop`, and
`window_mode.py` — one daemon, started by `exec_always` — receives each press as
an i3 **binding event**: no process is spawned, so a held key at 50 repeats/s is
kept up with instead of queueing a 40ms script per press behind it. On each
press the daemon moves a thick frame showing where the window will be; the
real `resize`/`move` is sent once the keys pause (80ms), and at most every 250ms
while a key is held. So the app re-lays out and picom repaints a few times per
gesture rather than fifty times a second, and the frame doubles as the mode cue:
10px instead of the normal 3px border (`I3RC_MODE_FRAME_PX`), drawn over the
window so the app itself is not resized. A tiled window gets the same frame.
Tiled windows go the same way with i3's own `resize`, batched into one command.
Step is 20px per press (`I3RC_MODE_STEP_PX`), and the daemon reads the frame's
colour from the last `client.focused` line, `*.local` included.

Every window wears the same 3px border, focused or not: focus changes only its
colour. A wider focused border would resize the window on each focus change.

Nothing is hardcoded to one screen. Every number comes from the live workspace
rect, which i3 has already shrunk by the eww bar's strut, so the same commit is
exact on a 3440×1440 ultrawide and a 1366 ThinkPad panel. `float.sh watch` runs
as an `exec_always` daemon and places each new window from the `window::new`
event.

Placement is that daemon's alone — the `for_window` rule in `config` floats a
new window and gives it a border, and deliberately does **not** centre it. Any
`i3-msg reload` re-arms every `for_window` rule (i3 forgets it already ran them
for the open windows), so each rule fires again on that window's next title
change: a `move position center` there would fling windows you had placed by
hand back to the middle, minutes after the reload.

Thirteen knobs, all optional, exported before i3 starts:

```bash
I3RC_STD_W_PCT=45     # standard window width, % of the usable workspace
I3RC_STD_H_PCT=100    # ...and its height
I3RC_VMAX_W_PCT=100   # width of the full shape (top of the $mod+Shift+j/k ladder), % of the same
I3RC_VMAX_H_PCT=100   # ...and its height
I3RC_HALF_W_PCT=50    # the half shape (second rung of the ladder), % of the same
I3RC_HALF_H_PCT=100   # ...and its height
I3RC_SMALL_W_PCT=30   # the small shape (fourth rung), % of the same
I3RC_SMALL_H_PCT=80   # ...and its height
I3RC_TINY_W_PCT=21    # the tiny shape (bottom rung), % of the same
I3RC_TINY_H_PCT=57    # ...and its height
I3RC_TINY_MIN_W_PX=500 # tiny is never narrower than this (Firefox's minimum)
I3RC_PLACE_COLS=9     # candidate spots across the screen; 1 = always centred
I3RC_PLACE_ROWS=1     # ...and down it; 1 = vertically centred
I3RC_MAX_COVER_PCT=25 # how much of the window you came from a new one may hide
I3RC_SNAP_PX=48       # a new window this close to another slides flush; 0 = off
```

### Tiling mode

`$mod+Control+space` switches the **whole desktop** — floating desktop ↔ plain
tiling i3, open windows included, either way.
[`scripts/desktop_mode.sh`](./scripts/desktop_mode.sh) does it with config
rules, not a daemon: tiling mode is a generated `90-tiling-mode.local`, which
the `include ~/.i3rc/*.local` line at the end of [config](./config) picks up, so
its `floating disable` runs right after the catch-all that floats everything.
Both fire while i3 is still managing the window, so nothing is ever drawn
floating and then yanked into the layout.

The file **is** the stored mode: present = tiling, gone = floating, and it
survives a reboot. Three rules undo the tiling one for windows that must keep
floating — anything in the scratchpad (tiling one there hides it for good),
flameshot, and Firefox's Picture-in-Picture. The switch reloads i3, so the bar
blinks once, and it re-places every open window: `$mod+Shift+space` still flips
a single window inside either mode. Tiled windows never overlap, so the same file
turns focus-follows-mouse back on; the floating desktop stays click-to-focus.

Tiled windows get their own frame width for the left, right and bottom sides:
`I3RC_TILE_BORDER_PX`, exported before i3 starts like the knobs above, default
3. That is the same as `config`'s floating 3px, so out of the box the switch
leaves the width alone; 2 makes it thinner, and the seam between two tiles a
4px target. That rule is a second generated file, `00-tiling-border.local`,
named to sort *before* the per-app border files, so an image viewer's
`border pixel 1` still wins there exactly as it does over `config`. The switch
also swaps the border on the open windows — only those still wearing the
catch-all's, so a per-app border is never touched; a window flipped alone with
`$mod+Shift+space` keeps whatever it has.

The title bar stays on a tiled window unless `00-no-titlebar.local` is there.
That file is written by *best-linux-environment* (`BLE_I3_TITLEBAR=false` in its
`settings.local`) and its **presence is the flag**, the same way
`90-tiling-mode.local`'s is the mode: `desktop_mode.sh` reads it, and writes
`border pixel 3` instead of `border normal 3` — same frame width, no bar. So the
two settings are independent, and neither file has to know the other's number.
Without that file nothing changes; this repo on its own keeps its title bars.

Tiled, only the focused window is coloured. The same `90-tiling-mode.local`
puts `client.unfocused` and `client.focused_inactive` back to `config`'s greys,
over the `06-colors.local` that best-linux-environment writes to colour every
unfocused window: it sorts later, and i3 takes the last `client.*` line. Going
back to floating deletes the file, so the rolled unfocused colour returns.

`$mod+Shift+h/j/k/l` and `$mod+r` keep working in tiling mode — with nothing
floating, `float.sh` and `window_mode.py` always take their `move`/i3-resize
branch.

## Layer desktop

A third desktop mode, on top of the floating one: `$mod+y` turns it on and off
(`scripts/desktop_mode.sh layers-toggle`). Each monitor keeps **one workspace**,
and every window on it belongs to a **layer, 1 to 9**. Each monitor has its own
active layer, and starts on layer 1 with the windows you had in sight; its other
workspaces with windows become layers 2, 3, ... in order.

**Every layer stays in sight.** The active layer is on top and works as usual.
The windows of the other layers stay where you left them, drawn as usual, but
**clicks go through them** to whatever is below, and the keyboard never lands on
them. Their border too, so you cannot resize them with the mouse (i3 makes the
border clickable again after every change, and the daemon takes it back). So a terminal on layer 2 can sit next to the Firefox of layer 1, with
Firefox still readable. Behind the active layer the others follow the **history**
of that monitor, like alt-tab: the layer you viewed just before is right behind
it, the one before that further back, and so on. Layers you never viewed go to
the bottom, in ring order (from layer 2: 3, then 4, ..., then 1).

| Key | In the layer desktop | Elsewhere (unchanged) |
|---|---|---|
| `$mod+1` … `$mod+9` | show layer n | workspace n |
| `$mod+Shift+1` … `9` | send the window to layer n, and follow it there | `float.sh send n` |
| `$mod+Control+←/→` | previous / next layer | previous / next workspace |
| `$mod+0`, `$mod+Shift+0` | nothing (no layer 10) | workspace 10 |
| `$mod+o` | focus the other monitor | the same |
| `$mod+Shift+o` | send the window to the other monitor, into its active layer | the same, then `float.sh fit` |
| `$mod+Shift+a` | pin the window to every layer, or unpin it into the active one | `sticky toggle`: on every workspace |
| `$mod+x` | hide every window of the active layer (pinned ones stay), or show them again | `b-blank`: the workspace off |
| `$mod+h/j/k/l`, `$mod+←↓↑→` | focus by position, among the active layer only | among every window |
| `$mod+q` | close the window, only if it is on the active layer or pinned | close the window |

A **pinned** window is in every layer: it stays clickable and takes the keyboard
whatever layer is active, and it stays **on top** of every other window (i3 has
no "always on top": the daemon raises it again after each i3 restack, so a click
on a window below may flicker for a moment). `$mod+h/j/k/l` reach it from any
layer; switching layer gives the keyboard to that layer's last window, not to
the pinned one. The pin is i3's
`sticky` flag, so the Firefox Picture-in-Picture player (sticky by `for_window`)
is pinned from the start, and a window stays pinned (sticky) when you leave the
layer desktop. `$mod+Shift+n` on a pinned window unpins it into layer n.

A **hidden** layer (`$mod+x`, through best-linux-environment's `b-blank`) keeps its
windows where they are: their i3 frames are only unmapped, so nothing shows, no
click lands and no key reaches them. The layer stays in the bar, and the window
counter shows them in the total only (`0/2`), so you can see something is hidden.
`$mod+x` on that layer shows them again. A **fullscreen** window stays fullscreen
while hidden: it waits on a workspace of its own, `off-layers-<con_id>`, which the bar
does not show. So a YouTube video or a game comes back exactly as you left it.

Snapping (a new window's spot, `$mod+r` moves and resizes, `float.sh`,
`window_mode.py`) and `$mod+h/j/k/l` see only the active layer and the pinned
windows, never another layer's or a hidden one.

The bar shows **layers instead of workspaces**: the ones holding a window, plus
the active one (click one to go there), and the "visible / all" counter counts
the active layer only. On an empty layer no window is focused: the keyboard goes
to an invisible 1x1 window, so every border shows the unfocused colour.

A **fullscreen** window (a game, a video) works as usual in its layer. Leave
that layer and it goes out of sight, still fullscreen, so you see the other
layers; come back and it is as you left it, a YouTube video in fullscreen too.
It waits on an `off-layers-<con_id>` workspace, like one hidden with `$mod+x`. If
it leaves fullscreen while away (the video ends), it shows again behind the
active layer. A pinned window is live on every layer, so a pinned
fullscreen window stays fullscreen whatever layer you show. To get the other layers back, leave
fullscreen (`$mod+f`), or unpin it (`$mod+Shift+a`): it then goes out of sight
when you leave its layer, like any other fullscreen window.
A pinned window does **not** go over a fullscreen window of the active layer:
the game or video keeps the whole monitor, and the pinned window is back on top
when fullscreen ends. A borderless window that only fills the screen is not
fullscreen for i3, so the pinned window stays over it (then picom cannot
unredirect that game). Many "borderless" modes (SDL's "fullscreen desktop") do
ask i3 for fullscreen: `fullscreen_mode` 1 in `i3-msg -t get_tree`.

How it works:

- [`scripts/layers.py`](./scripts/layers.py) — the daemon (`exec_always`; it
  exits at once when the mode is off). It sleeps until i3 sends it an event, so
  at rest it costs no CPU (about 17 MB of memory, ~5 ms to switch a layer). The
  layer of a window is an i3 mark, `layer<N>_<con_id>`, so it survives
  `$mod+Shift+r`; the active layer of each monitor and its layer history are in `$XDG_RUNTIME_DIR/i3rc-layers.json`.
- [`scripts/layers_x11.py`](./scripts/layers_x11.py) — the X11 side, in plain
  ctypes (libX11 + libXext, nothing to install): the empty input shape that lets
  clicks through, the `_I3_LAYER_INACTIVE` property, and the invisible focus
  holder (class `i3rc-layer-void`). Nothing reads the property today; to fade
  the other layers, put `"80:_I3_LAYER_INACTIVE@:32c = 1"` first in picom's
  `opacity-rule`.
- [`scripts/numkey.sh`](./scripts/numkey.sh) — the keys above. i3 keeps the
  first binding of a key, so a mode cannot rebind `$mod+1` from a `.local`
  file; the keys call this script, which checks the mode at each press.
- [`scripts/goto_window.sh`](./scripts/goto_window.sh) — goes to a window by its X id,
  in any desktop mode: workspace or layer, monitor, focus, pointer. It also brings back
  a window hidden with `$mod+x` or `$mod+z`. A click on an agent's notification (tmux
  repo, `agent_alert.sh`) uses it.
- `~/.i3rc/85-layer-mode.local` — its presence is the mode (git-ignored, like
  `90-tiling-mode.local`). best-linux-environment's `BLE_I3_DESKTOP=layers`
  makes it the default.

**Emergency exit:** if a window is ever left unclickable, run
`~/.i3rc/scripts/layers.py exit` — every window back to normal, daemon stopped.

## Machine-specific settings

Anything that should apply to **only one computer** (and never be committed or
shared with people who clone this repo) goes in:

```
~/.i3rc/config.local
```

The main [config](./config) ends with `include ~/.i3rc/*.local`, so this file is
loaded **last** — meaning it can override anything in the shared config. Any
`*.local` file is git-ignored, and the wildcard is a harmless no-op on machines
that don't have one, so the repo stays clean and portable.

Use plain i3 config syntax. Typical uses: per-monitor layout, extra keybinds, or
display scaling. For example, to make everything on a low-res laptop panel
smaller:

```
# ~/.i3rc/config.local
exec_always --no-startup-id xrandr --output eDP-1 --scale 1.25x1.25
```

`xrandr --scale` renders the desktop at a larger virtual size and shrinks it onto
the panel — higher number = smaller UI. Reset with `--scale 1x1`. Reload i3 after
editing with `$mod+Shift+c`.

**Font sizes are the exception you don't write by hand.** Four more git-ignored
files carry them per machine — `05-fontsize.local` (i3), `eww/size.local.scss`,
`rofi/size.local.rasi` and `dunst/size.local.conf`, plus `size.local.css` beside
the GTK symlinks in `~/.config/gtk-{3,4}.0/`. Each is loaded last by the config
next to it (see the comment at the foot of each), and all of them are written
from one file: `fonts.local` in
[best-linux-environment](https://github.com/Spuppateddu/best-linux-environment).
Edit that, not these. `setup.sh` here keeps the two that are imported
unconditionally present and empty, so the bar still compiles without it.

### The bar is *not* machine-specific — don't tune it per computer

The bar sizes itself from the output's width, so the same commit has to look
right on a 1366 ThinkPad panel and a 4K monitor at once. Hand-tuning it on one
machine is what breaks the other. Two rules keep that from happening:

- **Anything inside a single element is a constant, in `eww.scss`.** The gap
  between an icon and its own value is `.val { margin-left }` — one number, the
  same on every screen. It is deliberately *not* a density-tier variable; when
  it was, the identical pair rendered tight on a wide output and roomy on a
  narrow one, and correcting either one moved the other.
- **Only the gaps *between* segments react to width**, via the three density
  tiers in [`eww/scripts/screen.sh`](./eww/scripts/screen.sh) (`wide` ≥1800px,
  `compact` ≥1500px, `dense` below). Those set `gap`/`group` and the paddings in
  `eww.scss`'s `.bar.compact` / `.bar.dense` blocks.

Only one thing on the bar is elastic, and it is elastic in *characters*, not
pixels: the media island's track title. `screen.sh` gives it a per-tier target in
characters (`tw`) and `eww/scripts/player.sh` pads or marquee-scrolls the text to
exactly that many, so the label sizes itself and the slot is right at any font
size. Never give it a pixel width — that has to assume a font size, and
`size.local.scss` changes that per machine.

Everything else is fixed: every status segment has a reserved width, and the
workspace squares are squares. All the slack goes to the one spacer, and that
spacer sits *left* of the media island — so the workspaces are pinned to the left
edge, and media + status ride together against the right edge as one block,
divider to divider. Move the spacer to the other side of the media island and the
track title drifts off into the middle of the bar, away from the network icon.

### Which monitors get a bar

One bar per monitor, by default. `scripts/eww_lib.sh` opens the `bar` window once
per active output — id `bar-<output>`, `--screen <output>`, `--arg mon=<output>`
— and each copy draws that output's own workspaces and its own calendar popup.

The other way is one bar on the primary alone, with the other outputs' workspaces
riding on it as detached cards (the little monitor glyph). Switch with
`eww/bar.local.conf`, a git-ignored one-liner read by `bar_mode`:

```sh
BAR_SCREENS=main   # primary only + detached cards; `all` (the default) is one bar per monitor
```

Write it from
[best-linux-environment](https://github.com/Spuppateddu/best-linux-environment)
rather than by hand: `BLE_I3_BAR=all|main` in its `settings.local`. Either way `launch_eww.sh` rebuilds
only when the outputs actually moved.

A short text of your own can sit right after the last workspace number: the
first line of `eww/bar-text.local` (git-ignored). No file, or an empty one, and
nothing shows. The bar re-reads it every 5 seconds, so no restart is needed.
Write it from best-linux-environment too: `BLE_BAR_TEXT=...` in `settings.local`.

Before that text sits a window counter, `1/2`: how many windows on the shown
workspace you can click right now, out of all the windows on it.
[`eww/scripts/windows.py`](./eww/scripts/windows.py) works it out. A window
counts as visible if a square of at least 30×30 px of it
(`I3RC_VISIBLE_MIN_PX`) is not covered by a window above it, so a sliver or a
bit of border does not count. Only the shown tab of a tabbed or stacked
container counts, and a fullscreen window hides the rest. i3 sends no event
when a floating window is moved or resized, so the script re-reads the tree
every second as well as on each window event, through i3's socket (no process
per read, under 1 ms). On the monitor with the focus, the chip behind the
counter and your text takes `BLE_PRIMARY_COLOR`, and all the text on it
`BLE_SECONDARY_COLOR`. On the other monitors the two colours swap. Both come
through `focus.local.scss`.

Plugging a monitor in or out, or making another one primary, re-opens the bars by
itself: `eww/scripts/screen.sh` is already subscribed to i3's `output` events, and
re-runs `launch_eww.sh` (detached — the relaunch kills the daemon and the listener
with it) whenever the list of outputs it would open on changes. Only on a real
output event, so the first emit can never fire it and loop.

The bar is **28px** tall, and that number is written in three places that must
agree: the window `:height` and the struts' `:distance` in `eww.yuck`, and
`.bar { min-height }` in `eww.scss`. The struts one is what i3 shrinks the
workspace by — get it wrong and windows sit under the bar, or a dead strip
appears below it. The calendar popup's `:y` is bar height + 20.

Every item is centred in it. The media title and its time row are the one
exception: they keep their own 21px block (`.pblock`), centred, so the two rows
stay close together instead of spreading over the whole height.

22px is the **floor** (with 15px icons), and the thing holding it is the Nerd Font icon glyphs:
their line box at `.icon`'s size, plus `.seg`'s 1px of vertical padding, is what
GTK asks for — ask for less and the window comes back 22 anyway. Shrinking the
workspace tiles, the tray's `:icon-size` or the text size moves nothing. Only a
smaller `.icon` does, and that is `BLE_SIZE_BAR` in *best-linux-environment*'s
`fonts.local`, not a number to hand-edit here.

To check a change against another size without owning the hardware, plug a width
into `screen.sh`'s tier table, or just `xrandr --output <o> --mode <smaller>`.

## Quick layout

```
~/.i3rc/
├── config                     # i3 main config (included from ~/.config/i3/config)
├── config.local               # per-machine overrides (git-ignored, optional)
├── 90-tiling-mode.local       # desktop_mode.sh writes it while tiling mode is on
├── 00-tiling-border.local     # ...and the thinner tiled border, same script
├── 00-no-titlebar.local       # best-linux-environment: drop every title bar
├── setup.sh                   # the installer (idempotent, --dry-run)
├── install.sh                 # thin wrapper for orchestrators → setup.sh + live reload
├── INSTALL.md                 # package list + step-by-step setup
├── eww/
│   ├── eww.yuck               # bar layout: workspaces, media, status, calendar
│   ├── eww.scss               # Gruvbox Dark styling
│   └── scripts/               # JSON emitters: workspaces, network, volume,
│                              #   player (what is playing + the marquee),
│                              #   screen (layout tier + the bar's output)
├── gtk/{gtk.css,settings.ini} # GTK menu theming (nm-applet, blueman tray menus)
├── rofi/{config,launcher,powermenu}.rasi
├── picom/picom.conf
├── dunst/{dunstrc,sound.sh} # notifications, and the sound they play
├── mpd/mpd.conf
├── ncmpcpp/config
└── scripts/
    ├── launch_eww.sh          # runs the bar: one per monitor, or primary only
    ├── eww_lib.sh             # shared: output detection + bar open (sourced)
    ├── emit_lib.sh            # shared: JSON escape + resubscribe loop (sourced)
    ├── powermenu.sh           # rofi lock/suspend/reboot/shutdown
    ├── lock.sh                # lock: best-linux-environment's b-lock, else i3lock
    ├── bluetooth_menu.sh      # rofi adapter toggle + device connect (unbound)
    ├── audio_menu.sh          # rofi output/input picker (right-click on volume)
    ├── play_folder.sh         # rofi-picked folder → mpd shuffle play
    ├── net_lib.sh             # shared: interface pick + wifi SSID (sourced)
    ├── runtime_lib.sh         # shared: where lock/pid/state files live (sourced)
    ├── theme.sh               # alacritty dark/light toggle ($mod+Shift+t)
    ├── theme_lib.sh           # shared: find alacritty's config (sourced)
    ├── float.sh               # floating desktop: places new windows, snap keys, $mod+Shift+N
    ├── goto_window.sh         # go to a window: workspace or layer, monitor, focus
    ├── notification_open.sh   # $mod+i: open the oldest notification, else close it
    ├── desktop_mode.sh        # $mod+Control+space: float ↔ tile the whole desktop
    ├── set_background.sh      # solid Gruvbox-dark root window (feh, picom-safe)
    ├── window_mode.py         # $mod+r daemon: preview frame, batched resize/move
    ├── launch_here.py         # $mod+space apps open on the workspace rofi was opened on
    ├── restart_kbd.sh         # key repeat + Caps→Ctrl, re-applied on hotplug
    └── restart_xbanish.sh     # hide pointer while typing, show on mouse move
```

See [INSTALL.md](./INSTALL.md) for the full keybinding cheat sheet.
