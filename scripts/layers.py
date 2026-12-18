#!/usr/bin/env python3
# The layer desktop: a third desktop mode, next to floating and tiling
# (desktop_mode.sh layers, $mod+y). Each monitor keeps ONE workspace, and every
# window on it belongs to a layer, 1 to 9. Each monitor has one active layer.
#
# All layers are always visible. The active one is on top and works as usual;
# the windows of every other layer stay where they are, drawn as usual, but the
# mouse clicks go through them (layers_x11.py). So a terminal on layer 2 can sit
# beside the Firefox of layer 1, with Firefox still readable.
#
# Except a fullscreen window: when its layer is not active (or is hidden) it waits
# on a workspace of its own, off-layers-<con_id>, never shown. It stays fullscreen
# there, and comes back as it was. Taken out of fullscreen, Firefox also ends the
# page's own (a YouTube video), and nothing can give that back.
#
# A pinned window is in every layer: it stays live whatever layer is active
# ($mod+Shift+a, "layers pin"), and on top of every other window. The pin is
# i3's own `sticky` flag, so it survives a restart, and a sticky window (the
# Firefox PiP player) is pinned from the start. Sending a pinned window to a
# layer unpins it. Its layer mark follows the active layer, so focus_dir.sh
# sees it as a window of the active layer.
#
# On top: i3 has no "always on top", and raises a floating window when it gets
# the focus. So after every window event (i3 sends the focus event after it has
# restacked) the daemon raises the frames of the pinned windows again, with X.
# Not over a fullscreen window of the active layer: a game or a video keeps the
# whole monitor.
#
# State lives in i3 itself, so it survives `i3-msg restart` (the con ids change
# then: adopt_old_marks):
#   mark layer<N>_<con_id>   the window's layer
#   mark layerfs_<con_id>    left by an older version, which took a window out of
#                            fullscreen when its layer was not active; still read,
#                            so that window goes back to fullscreen with its layer
#   mark layerhide_<con_id>  hidden by $mod+x (b-blank -> "layers blank"): its
#                            frame is unmapped, nothing shows and nothing
#                            takes the focus until $mod+x on that layer again.
# plus, in <runtime_dir>/i3rc-layers.json, the active layer of each monitor and
# its layer history (the layers viewed there, least recent first).
#
# The bar: after every change the layers that hold a window (and the active one)
# go to <runtime_dir>/i3rc-layers-bar.json, then a "layers-bar" tick tells
# eww/scripts/workspaces.sh to show them in place of the workspaces.
#
# Keys reach us as i3 tick events: numkey.sh runs
#   i3-msg -t send_tick "layers view|send <n>" / "layers next|prev|send-output|pin|blank"
# and goto_window.sh "layers goto <con_id>".
#
#   layers.py watch    the daemon (exec_always); exits at once if the mode is off
#   layers.py enter    each monitor on layer 1; its other workspaces -> layers 2..9
#   layers.py exit     every window back to normal, daemon stopped
#   layers.py status   the layers as JSON
import json
import os
import re
import select
import signal
import socket
import struct
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from layers_x11 import X11  # noqa: E402

LAYER_FILE = os.environ.get("I3RC_LAYER_FILE",
                            os.path.expanduser("~/.i3rc/85-layer-mode.local"))
DEBUG = os.environ.get("I3RC_LAYERS_DEBUG") == "1"
LAYERS = range(1, 10)
VOID_CLASS = "i3rc-layer-void"   # layers_x11.create_void's window: never a layer window
# A fullscreen window out of view waits on workspace off-layers-<con_id>, one each: i3
# allows one fullscreen window per workspace. The bar skips every off-* workspace.
PARK_PREFIX = "off-layers-"
OUR_MARK = re.compile(r"^layer(fs|hide|[1-9])_\d+$")
# How long the focus events our own restack causes are ignored, at most.
RESTACK_QUIET_S = 0.3

MAGIC = b"i3-ipc"
RUN_COMMAND, GET_WORKSPACES, SUBSCRIBE, GET_TREE, SEND_TICK = 0, 1, 2, 4, 10
EVENT_BIT = 1 << 31
EV_WINDOW, EV_TICK = 3, 7


# ── i3 IPC (same as window_mode.py) ─────────────────────────────────────────
class Ipc:
    """One connection. Two are used: requests on one, the event stream on the other."""

    def __init__(self):
        path = os.environ.get("I3SOCK") or subprocess.check_output(
            ["i3", "--get-socketpath"], text=True).strip()
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.connect(path)

    def send(self, kind, payload=""):
        data = payload.encode()
        self.sock.sendall(MAGIC + struct.pack("=II", len(data), kind) + data)

    def _exact(self, n):
        buf = b""
        while len(buf) < n:
            chunk = self.sock.recv(n - len(buf))
            if not chunk:
                raise EOFError
            buf += chunk
        return buf

    def recv(self):
        head = self._exact(len(MAGIC) + 8)
        length, kind = struct.unpack("=II", head[len(MAGIC):])
        return kind, json.loads(self._exact(length) or b"null")

    def request(self, kind, payload=""):
        self.send(kind, payload)
        return self.recv()[1]

    def command(self, cmd):
        if DEBUG:
            print(f"cmd: {cmd}", file=sys.stderr)
        return self.request(RUN_COMMAND, cmd)

    def tree(self):
        return self.request(GET_TREE)


# ── Daemon plumbing (same rules as window_mode.py) ──────────────────────────
def runtime_dir():
    # Same rule as runtime_lib.sh: never /tmp, $HOME fallback survives reboots.
    d = os.environ.get("XDG_RUNTIME_DIR")
    if not d or not os.path.isdir(d):
        d = os.path.join(os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache"), "i3rc")
        os.makedirs(d, exist_ok=True)
    return d


PIDFILE = os.path.join(runtime_dir(), "i3rc-layers.pid")
STATE_FILE = os.path.join(runtime_dir(), "i3rc-layers.json")
BAR_FILE = os.path.join(runtime_dir(), "i3rc-layers-bar.json")
BAR_TICK = "layers-bar"


def daemon_pid():
    """The pid in the pidfile, only if that process really is this script."""
    try:
        with open(PIDFILE) as f:
            pid = int(f.read().strip() or 0)
        with open(f"/proc/{pid}/cmdline", "rb") as f:
            return pid if b"layers.py" in f.read() else 0
    except (OSError, ValueError):
        return 0


def take_pidfile(path):
    """exec_always re-runs us on every i3 restart: stop the copy before us, but
    only a process really running this script — never a stranger with our pid."""
    old = daemon_pid()
    if old and old != os.getpid():
        os.kill(old, signal.SIGTERM)
    with open(path, "w") as f:
        f.write(f"{os.getpid()}\n")


def release_pidfile(path):
    try:
        with open(path) as f:
            if int(f.read().strip() or 0) == os.getpid():
                os.unlink(path)
    except (OSError, ValueError):
        pass


def owns_pidfile():
    try:
        with open(PIDFILE) as f:
            return int(f.read().strip() or 0) == os.getpid()
    except (OSError, ValueError):
        return False


def load_state():
    try:
        with open(STATE_FILE) as f:
            state = json.load(f)
        return {"active": dict(state.get("active", {})),
                "history": {o: [int(n) for n in h if int(n) in LAYERS]
                            for o, h in dict(state.get("history", {})).items()}}
    except (OSError, ValueError, TypeError):
        return {"active": {}, "history": {}}


def save_state(state):
    tmp = STATE_FILE + ".tmp"
    with open(tmp, "w") as f:
        json.dump(state, f)
    os.replace(tmp, STATE_FILE)


def clamp(n):
    return min(max(n, 1), 9)


# ── The tree, read as layers ────────────────────────────────────────────────
def layer_of(con):
    prefix_end = f"_{con['id']}"
    for m in con.get("marks", ()):
        if m.startswith("layer") and m.endswith(prefix_end) and m[5:-len(prefix_end)].isdigit():
            n = int(m[5:-len(prefix_end)])
            if n in LAYERS:
                return n
    return None


def is_void(con):
    return (con.get("window_properties") or {}).get("class") == VOID_CLASS


def windows_of(node):
    """Window cons under node, floating ones in i3's stacking order (bottom first).
    The void windows are left out."""
    out = []

    def walk(n):
        if n.get("window") is not None:
            if not is_void(n):
                out.append(n)
            return
        for key in ("nodes", "floating_nodes"):
            for child in n.get(key, ()):
                walk(child)
    walk(node)
    return out


def snapshot(ipc):
    """{output: {"workspace": ws con, "others": [ws cons], "windows": [info]}}

    The visible workspace's windows are listed, and the parked ones of that monitor
    (fullscreen and out of view, PARK_PREFIX); "others" are the rest of the workspaces
    on that monitor, which `enter` folds into the visible one."""
    visible = {w["output"]: w["name"] for w in ipc.request(GET_WORKSPACES) if w["visible"]}
    out = {}
    for output in ipc.tree().get("nodes", ()):
        name = output.get("name", "")
        if name.startswith("__i3") or name not in visible:
            continue
        workspaces = [ws for content in output.get("nodes", ()) if content.get("type") == "con"
                      for ws in content.get("nodes", ()) if ws.get("type") == "workspace"]
        shown = next((ws for ws in workspaces if ws["name"] == visible[name]), None)
        if shown is None:
            continue
        parked = [ws for ws in workspaces
                  if ws is not shown and ws["name"].startswith(PARK_PREFIX)]
        wins = []
        for con in [c for ws in (shown, *parked) for c in windows_of(ws)]:
            wins.append({
                "con_id": con["id"],
                "window": con["window"],
                "name": con.get("name") or "",
                "layer": layer_of(con),
                "fullscreen": con.get("fullscreen_mode") == 1,
                "floating": con.get("floating") in ("user_on", "auto_on"),
                "focused": con.get("focused", False),
                "layerfs": f"layerfs_{con['id']}" in con.get("marks", ()),
                "pinned": bool(con.get("sticky")),
                "hidden": f"layerhide_{con['id']}" in con.get("marks", ()),
                "parked": any(con in windows_of(ws) for ws in parked),
            })
        out[name] = {"workspace": shown,
                     "others": [ws for ws in workspaces if ws is not shown and ws not in parked],
                     "windows": wins}
    return out


def adopt_old_marks(ipc):
    """`i3-msg restart` keeps the marks but gives every window a new con id, so a
    mark then ends in the old id. Write the layer (and layerfs) again with the new
    one: without this every window would join the active layer, and a parked game
    of layer 2 would cover layer 1. layerhide is dropped: hidden windows show."""
    cmds = []
    for con in all_windows(ipc.tree()):
        cid = con["id"]
        old = [m for m in con.get("marks", ())
               if OUR_MARK.match(m) and not m.endswith(f"_{cid}")]
        kinds = [m.rsplit("_", 1)[0] for m in old]
        layer = next((k for k in reversed(kinds) if k[5:].isdigit()), None)
        cmds += [f"[con_id={cid}] unmark {m}" for m in old]
        if layer and layer_of(con) is None:
            cmds.append(f"[con_id={cid}] mark --add {layer}_{cid}")
        if "layerfs" in kinds:
            cmds.append(f"[con_id={cid}] mark --add layerfs_{cid}")
    if cmds:
        ipc.command("; ".join(cmds))


def leave_parked(ipc):
    """Never show a parking workspace. After `i3-msg restart` i3 may open on one:
    go to the monitor's normal workspace, or, with none, make this one normal.
    Nothing is hidden any more then (adopt_old_marks), and apply() brings back the
    parked windows of the active layer."""
    wss = ipc.request(GET_WORKSPACES)
    names = {w["name"] for w in wss}
    focused = next((w["output"] for w in wss if w["focused"]), None)
    cmds = []
    for ws in wss:
        if not ws["visible"] or not ws["name"].startswith(PARK_PREFIX):
            continue
        normal = next((w["name"] for w in wss if w["output"] == ws["output"]
                       and not w["name"].startswith(PARK_PREFIX)), None)
        if normal is not None:
            cmds.append(f'workspace --no-auto-back-and-forth "{normal}"')
        else:
            free = next(str(n) for n in range(1, 100) if str(n) not in names)
            names.add(free)
            cmds.append(f'rename workspace "{ws["name"]}" to "{free}"')
    if cmds:
        if focused:
            cmds.append(f'focus output "{focused}"')
        ipc.command("; ".join(cmds))


def set_layer(cmd, con_id, n):
    """One i3 command: every other layer mark off, layer<n> on."""
    parts = [f"[con_id={con_id}] unmark layer{k}_{con_id}" for k in LAYERS if k != n]
    parts.append(f"[con_id={con_id}] mark --add layer{n}_{con_id}")
    cmd.command("; ".join(parts))


def focused_output(ipc):
    for w in ipc.request(GET_WORKSPACES):
        if w["focused"]:
            return w["output"]
    return None


# ── The daemon ──────────────────────────────────────────────────────────────
class Layers:
    def __init__(self, cmd, x11):
        self.cmd, self.x11 = cmd, x11
        self.state = load_state()
        self.focus_history = []          # con ids, most recent last
        self.restacking = False
        self.restack_last = None
        self.restack_until = 0.0
        self.known = {}                  # con_id -> X window id, for cleanup
        self.output_of = {}              # con_id -> output, to see a monitor change
        self.last_bar = None             # what the bar shows now
        self.voids = {}                  # output -> X id of its void window
        self.pinned = {}                 # output -> X ids of its pinned windows to raise
        self.hidden = set()              # X ids whose frame we unmapped

    def active(self, output):
        return int(self.state["active"].get(output, 1))

    def apply(self, output, snap=None, keep_focus=False):
        """Active layer on top and live, every other layer translucent and
        click-through, in one i3 command so i3 draws once. keep_focus: the
        focused window keeps the focus (fullscreen on/off, pin/unpin), instead
        of the layer's last window getting it (a layer switch)."""
        t0 = time.monotonic()
        snap = snap or snapshot(self.cmd)
        mon = snap.get(output)
        if mon is None:
            return
        n = self.active(output)
        cmds, unparks = [], []
        wins = mon["windows"]
        for w in wins:
            self.known[w["con_id"]] = w["window"]
            self.output_of[w["con_id"]] = output
            if w["pinned"] and w["layer"] != n:
                # A pinned window is in every layer: its mark follows the
                # active one, so focus_dir.sh finds it among the live windows.
                w["layer"] = n
                set_layer(self.cmd, w["con_id"], n)
            if w["layer"] is None:
                # Opened while the daemon was down: it joins the active layer.
                w["layer"] = n
                set_layer(self.cmd, w["con_id"], n)
            live = (w["layer"] == n or w["pinned"]) and not w["hidden"]
            # Parked and no longer fullscreen (the video ended while its layer was
            # away): back in sight too, behind the active layer.
            unpark = w["parked"] and not w["hidden"] and (live or not w["fullscreen"])
            if unpark:
                unparks.append(f"[con_id={w['con_id']}] move container to workspace "
                               f'"{mon["workspace"]["name"]}"')
                w["parked"] = False
            elif not live and w["fullscreen"] and not w["parked"]:
                # It stays fullscreen, out of sight. i3 makes the workspace on
                # the focused monitor, so it is sent to the window's own.
                self.x11.set_black_background(w["window"])
                cmds.append(f"[con_id={w['con_id']}] move container to workspace "
                            f'"{PARK_PREFIX}{w["con_id"]}"')
                cmds.append(f"[con_id={w['con_id']}] move workspace to output \"{output}\"")
                w["parked"] = True
            if w["parked"]:
                pass    # its workspace is not shown: i3 itself unmaps the frame
            elif w["hidden"]:
                self.x11.set_hidden(w["window"], True)
                self.hidden.add(w["window"])
            elif w["window"] in self.hidden:
                self.x11.set_hidden(w["window"], False)
                self.hidden.discard(w["window"])
            self.x11.set_click_through(w["window"], not live)
            self.x11.set_inactive(w["window"], not live)
            if unpark and live and w["fullscreen"]:
                # Nothing below focuses a window when one is fullscreen.
                unparks.append(f"[con_id={w['con_id']}] focus")
            if live and w["layerfs"]:
                # Into fullscreen the window gets a new picture: black if the
                # app is frozen, not a copy of the screen (layers_x11).
                self.x11.set_black_background(w["window"])
                cmds.append(f"[con_id={w['con_id']}] fullscreen enable")
                cmds.append(f"[con_id={w['con_id']}] unmark layerfs_{w['con_id']}")
                w["fullscreen"] = True
        # The windows that leave go first: i3 allows one fullscreen window per
        # workspace, and takes the old one out of fullscreen when another arrives.
        cmds += unparks
        self.x11.flush()

        # A fullscreen window of the active layer already covers the monitor, and
        # focusing other windows under it would only fight i3's fullscreen.
        def is_live(w):
            return (w["layer"] == n or w["pinned"]) and not w["hidden"]
        covered = any(is_live(w) and w["fullscreen"] for w in wins)
        self.pinned[output] = [] if covered else [w["window"] for w in wins
                                                  if w["pinned"] and not w["hidden"]]
        if not covered:
            # Behind the active layer the others follow the layer history of
            # this monitor: the layer viewed just before sits right behind it,
            # the one before that further back, like alt-tab. Layers never
            # viewed go to the bottom, in ring order (from 2: 3, then 4, ...).
            # sorted() is stable, so windows of one layer keep their own
            # stacking order.
            viewed = {k: i for i, k in enumerate(self.state["history"].get(output, []))}

            def depth(w):
                # Bottom to top: never-viewed first (farthest in the ring
                # first), then viewed ones from least to most recent.
                if w["layer"] in viewed:
                    return (1, viewed[w["layer"]])
                return (0, -((w["layer"] - n) % len(LAYERS)))
            hist = {c: i for i, c in enumerate(self.focus_history)}
            # A hidden window is never focused: no key may reach it unseen.
            others = sorted((w for w in wins if not is_live(w) and not w["hidden"]),
                            key=depth)
            # Pinned windows first: the last focus goes to the window of the
            # layer used last, not to the pinned one. raise_pinned() then
            # puts the pinned ones back on top. With keep_focus the focused
            # window goes last whatever it is, so the focus stays on it.
            live = sorted((w for w in wins if is_live(w)),
                          key=lambda w: (keep_focus and w["focused"], not w["pinned"],
                                         hist.get(w["con_id"], -1)))
            order = others + live
            cmds += [f"[con_id={w['con_id']}] focus" for w in order]
            if live:
                self.restack_last = live[-1]["con_id"]
            else:
                # Empty layer: the void window takes the keyboard, so no key goes
                # to a window of another layer. Not the workspace itself: i3 then
                # draws every window on it in the focused colour.
                void = self.void_for(output, mon["workspace"])
                if void:
                    cmds.append(f"[id={void}] focus")
                else:
                    cmds.append(f"[con_id={mon['workspace']['id']}] focus")
                self.restack_last = None
            self.restacking = True
            self.restack_until = time.monotonic() + RESTACK_QUIET_S
        if cmds:
            self.cmd.command("; ".join(cmds))
        if DEBUG:
            print(f"apply {output} layer {n}: {(time.monotonic() - t0) * 1000:.1f} ms",
                  file=sys.stderr)

    def raise_pinned(self):
        if not any(self.pinned.values()):
            return
        for wins in self.pinned.values():
            for win in wins:
                self.x11.raise_frame(win)
        self.x11.flush()

    def publish(self, snap=None):
        """The layers the bar shows: those with a window, plus the active one
        (empty or not, like i3 shows the focused empty workspace)."""
        snap = snap or snapshot(self.cmd)
        bar = {}
        for output, mon in snap.items():
            n = self.active(output)
            # A pinned window is in every layer: it makes none of them "used".
            used = {w["layer"] or n for w in mon["windows"] if not w["pinned"]} | {n}
            bar[output] = {"active": n, "layers": sorted(used)}
        if bar == self.last_bar:
            return
        self.last_bar = bar
        tmp = BAR_FILE + ".tmp"
        with open(tmp, "w") as f:
            json.dump(bar, f)
        os.replace(tmp, BAR_FILE)
        self.cmd.request(SEND_TICK, BAR_TICK)

    def void_for(self, output, workspace):
        """This monitor's void window, made on first use and kept on the shown
        workspace. Returns its X id, or None if i3 did not take it in time."""
        xid = self.voids.get(output)
        if xid is None:
            xid = self.x11.create_void()
            # i3 manages a new window a moment after it is mapped.
            for _ in range(25):
                if any(c.get("window") == xid for c in all_windows(self.cmd.tree())):
                    break
                time.sleep(0.02)
            else:
                return None
            # i3 grows a floating window to floating_minimum_size, in a frame of
            # its own: that frame must not take clicks either.
            self.x11.set_click_through(xid, True)
            self.x11.set_invisible(xid)
            self.x11.flush()
            self.voids[output] = xid
        self.cmd.command(f'[id={xid}] move container to workspace "{workspace["name"]}"')
        return xid

    def apply_all(self):
        snap = snapshot(self.cmd)
        for output in snap:
            self.apply(output, snap)

    # ── keys (tick events) ──
    def tick(self, payload):
        words = (payload or "").split()
        if len(words) < 2 or words[0] != "layers":
            return
        verb, arg = words[1], (words[2] if len(words) > 2 else "")
        if verb == "goto":
            if arg.isdigit():
                self.goto(int(arg))
            return
        output = focused_output(self.cmd)
        if output is None:
            return
        if verb in ("view", "send"):
            if not arg.isdigit() or int(arg) not in LAYERS:
                return
            n = int(arg)
            if verb == "view":
                self.view(output, n)
            else:
                # The window goes to layer n and we follow it there, like
                # moving a window to a workspace and switching to it.
                con = self.focused_window(output)
                if con is not None:
                    # A pinned window sent to a layer is anchored there again.
                    self.cmd.command(f"[con_id={con}] sticky disable")
                    set_layer(self.cmd, con, n)
                    if con in self.focus_history:
                        self.focus_history.remove(con)
                    self.focus_history.append(con)
                    self.view(output, n)
        elif verb in ("next", "prev"):
            self.view(output, clamp(self.active(output) + (1 if verb == "next" else -1)))
        elif verb == "send-output":
            self.send_output(output)
        elif verb == "pin":
            self.pin(output)
        elif verb == "blank":
            self.blank(output)

    def blank(self, output):
        """$mod+x: hide every window of the active layer, or, when some of them
        are hidden, show them all again. Pinned windows are in every layer, so
        they stay. The bar keeps the layer and counts them in "all", not in
        "visible" (eww/scripts/windows.py): 0/2 says something is hidden."""
        n = self.active(output)
        wins = [w for w in snapshot(self.cmd).get(output, {}).get("windows", ())
                if w["layer"] == n and not w["pinned"]]
        hidden = [w for w in wins if w["hidden"]]
        if hidden:
            cmd = [f"[con_id={w['con_id']}] unmark layerhide_{w['con_id']}" for w in hidden]
        else:
            cmd = [f"[con_id={w['con_id']}] mark --add layerhide_{w['con_id']}" for w in wins]
        if cmd:
            self.cmd.command("; ".join(cmd))
            self.apply(output)
            self.publish()

    def pin(self, output):
        """Pin the focused window to every layer, or unpin it into the active one."""
        snap = snapshot(self.cmd)
        w = next((w for w in snap.get(output, {}).get("windows", ()) if w["focused"]), None)
        if w is None:
            return
        # Either way its layer mark becomes the active layer: that is where an
        # unpinned window stays, and the bar then shows no stale layer for it.
        set_layer(self.cmd, w["con_id"], self.active(output))
        self.cmd.command(f"[con_id={w['con_id']}] sticky {'disable' if w['pinned'] else 'enable'}")
        self.apply(output, keep_focus=True)
        self.publish()

    def view(self, output, n):
        # The layer we leave and the one we show both go to the end of the
        # history (the one we leave first), so the leaving one ends up right
        # behind the new one.
        hist = self.state["history"].setdefault(output, [])
        for k in (self.active(output), n):
            if k in hist:
                hist.remove(k)
            hist.append(k)
        self.state["active"][output] = n
        save_state(self.state)
        self.apply(output)
        self.publish()

    def goto(self, con):
        """Show the layer of this window, on its own monitor, and focus it. A layer
        hidden by $mod+x shows again."""
        def find():
            return next(((o, w, m) for o, m in snapshot(self.cmd).items()
                         for w in m["windows"] if w["con_id"] == con), None)
        found = find()
        if found is None:
            # In the scratchpad or on a workspace not shown: i3's focus brings
            # it here, and it joins the active layer.
            self.cmd.command(f"[con_id={con}] focus")
            found = find()
            if found is None:
                return
            set_layer(self.cmd, con, self.active(found[0]))
            found = find()
        output, w, mon = found
        n = self.active(output) if w["pinned"] else w["layer"] or self.active(output)
        if w["hidden"]:
            self.cmd.command("; ".join(
                f"[con_id={x['con_id']}] unmark layerhide_{x['con_id']}"
                for x in mon["windows"] if x["hidden"] and x["layer"] == w["layer"]))
        if con in self.focus_history:
            self.focus_history.remove(con)
        self.focus_history.append(con)
        self.view(output, n)
        # Once more: apply() leaves the focus alone under a fullscreen window, and
        # puts a pinned window behind the layer's last one.
        self.cmd.command(f"[con_id={con}] focus")

    def focused_window(self, output):
        snap = snapshot(self.cmd)
        for w in snap.get(output, {}).get("windows", ()):
            if w["focused"]:
                return w["con_id"]
        return None

    def send_output(self, output):
        con = self.focused_window(output)
        if con is None:
            return
        self.cmd.command(f"[con_id={con}] move container to output next")
        snap = snapshot(self.cmd)
        target = next((o for o, m in snap.items()
                       if any(w["con_id"] == con for w in m["windows"])), None)
        if target is None:
            return
        set_layer(self.cmd, con, self.active(target))
        self.output_of[con] = target
        # The focus follows the window: it goes last in the focus history, and
        # its monitor is applied last, so the final focus command is for it.
        if con in self.focus_history:
            self.focus_history.remove(con)
        self.focus_history.append(con)
        snap = snapshot(self.cmd)
        for o in sorted(snap, key=lambda o: o == target):
            self.apply(o, snap)
        self.cmd.command(f"[con_id={con}] focus")
        # Then the pointer: left on the old monitor, focus_follows_mouse would
        # pull the focus back to whatever window is under it.
        subprocess.run([os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                     "warp_pointer.sh")], check=False)
        self.publish()

    # ── window events ──
    def window(self, ev):
        change, con = ev.get("change"), ev.get("container") or {}
        cid = con.get("id")
        if cid is None or is_void(con):
            return
        if self.restacking and time.monotonic() > self.restack_until:
            self.restacking = False

        if change == "new":
            snap = snapshot(self.cmd)
            out = next((o for o, m in snap.items()
                        if any(w["con_id"] == cid for w in m["windows"])), None)
            if out is None:
                return  # scratchpad, or a workspace that is not shown
            set_layer(self.cmd, cid, self.active(out))
            self.known[cid] = con.get("window")
            self.output_of[cid] = out
            self.focus_history.append(cid)
            if any(w["con_id"] == cid and w["pinned"] for w in snap[out]["windows"]):
                # Born sticky (PiP, eww's calendar popup): pinned, on top. If
                # i3 gave it the focus, it keeps it.
                self.apply(out, snap, keep_focus=True)
            if con.get("floating") not in ("user_on", "auto_on"):
                self.cmd.command(f"[con_id={cid}] floating enable")
            self.publish()
        elif change == "focus":
            if self.restacking:
                if cid == self.restack_last:
                    self.restacking = False
                return
            snap = snapshot(self.cmd)
            out = next((o for o, m in snap.items()
                        if any(w["con_id"] == cid for w in m["windows"])), None)
            if out is None:
                return
            me = next(w for w in snap[out]["windows"] if w["con_id"] == cid)
            layer = me["layer"]
            n = self.active(out)
            if (layer is None or layer == n or me["pinned"]) and not me["hidden"]:
                if cid in self.focus_history:
                    self.focus_history.remove(cid)
                self.focus_history.append(cid)
                if layer is None:
                    # Back from the scratchpad (b-blank's $mod+z): it joins the
                    # active layer now, not the one shown at the next switch.
                    set_layer(self.cmd, cid, n)
                    self.publish()
                if me["pinned"] and not any(w["fullscreen"] for w in snap[out]["windows"]) \
                        and me["window"] not in self.pinned.get(out, ()):
                    # A pinned window we did not know yet: on top from now on.
                    self.pinned.setdefault(out, []).append(me["window"])
                return
            # Keyboard (focus_dir.sh) or an app put the focus on another layer:
            # send it back to the active one.
            live = {w["con_id"] for w in snap[out]["windows"]
                    if (w["layer"] == n or w["pinned"]) and not w["hidden"]}
            back = next((c for c in reversed(self.focus_history) if c in live), None)
            if back is None and live:
                back = next(iter(live))
            self.restacking, self.restack_last = True, back
            self.restack_until = time.monotonic() + RESTACK_QUIET_S
            if back is not None:
                self.cmd.command(f"[con_id={back}] focus")
            else:
                # The active layer is empty (its last window just closed): the
                # void takes the focus, as in apply(). Not the workspace: i3
                # would draw every window of the other layers in the focused colour.
                void = self.void_for(out, snap[out]["workspace"])
                target = f"[id={void}]" if void else f"[con_id={snap[out]['workspace']['id']}]"
                self.cmd.command(f"{target} focus")
        elif change == "move":
            snap = snapshot(self.cmd)
            out = next((o for o, m in snap.items()
                        if any(w["con_id"] == cid for w in m["windows"])), None)
            if out is None:
                return  # moved to a workspace that is not shown: out of the layers
            if self.output_of.get(cid) != out:
                set_layer(self.cmd, cid, self.active(out))
                self.output_of[cid] = out
                self.apply_all()
                self.publish()
        elif change == "close":
            win = self.known.get(cid)
            for wins in self.pinned.values():
                if win in wins:
                    wins.remove(win)
            if cid in self.focus_history:
                self.focus_history.remove(cid)
            self.known.pop(cid, None)
            self.output_of.pop(cid, None)
            self.publish()
        elif change == "floating":
            if layer_of(con) is not None and con.get("floating") in ("user_off", "auto_off"):
                self.cmd.command(f"[con_id={cid}] floating enable")
        elif change == "fullscreen_mode":
            out = self.output_of.get(cid)
            if out is not None:
                self.apply(out, keep_focus=True)

    def cleanup(self):
        """Every window we touched clickable and opaque again. Not when a newer
        daemon already took the pidfile: it may have just set them up."""
        if not owns_pidfile():
            return
        for win in self.known.values():
            if win:
                self.x11.set_click_through(win, False)
                self.x11.set_inactive(win, False)
        # Hidden ones show again: the mark stays, so the next daemon hides them
        # again (an i3 restart), and `exit` drops it.
        for win in self.hidden:
            self.x11.set_hidden(win, False)
        self.x11.sync()


def all_windows(node):
    if node.get("window") is not None:
        yield node
    for key in ("nodes", "floating_nodes"):
        for child in node.get(key, ()):
            yield from all_windows(child)


def remove_stale_voids(cmd, x11):
    """Void windows left by an older daemon. On `i3-msg restart` i3 saves the
    tree and opens a placeholder window for each window in it, which the real
    window then takes back. The old daemon exits at the same moment (i3 closed
    its socket), so its void can be gone before that: the placeholder then stays
    for good, a box with a title bar and an icon. i3 owns it, so `kill` would
    close i3's own X connection: destroy the window itself instead."""
    for con in all_windows(cmd.tree()):
        if con.get("name") == VOID_CLASS:
            x11.destroy(con["window"])
    x11.sync()


def cmd_watch():
    if not os.path.exists(LAYER_FILE):
        return 0
    take_pidfile(PIDFILE)
    cmd, events = Ipc(), Ipc()
    x11 = X11()
    remove_stale_voids(cmd, x11)
    adopt_old_marks(cmd)
    leave_parked(cmd)
    layers = Layers(cmd, x11)

    def stop(*_):
        raise SystemExit(0)
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)

    events.request(SUBSCRIBE, json.dumps(["window", "tick"]))
    try:
        layers.apply_all()
        layers.publish()
        while True:
            # Two inputs: i3's events, and X's ShapeNotify for the frames of the
            # other layers (layers_x11.py: i3 makes their border clickable again).
            # Xlib may already hold events it read, so drain it before waiting.
            x11.shape_events()
            ready, _, _ = select.select([events.sock, x11.fileno()], [], [])
            if events.sock not in ready:
                continue
            kind, ev = events.recv()
            if not kind & EVENT_BIT:
                continue
            kind &= ~EVENT_BIT
            if kind == EV_TICK:
                if not ev.get("first"):
                    layers.tick(ev.get("payload"))
                    layers.raise_pinned()
            elif kind == EV_WINDOW:
                layers.window(ev)
                layers.raise_pinned()
    except (EOFError, SystemExit, KeyboardInterrupt):
        pass
    except Exception as e:  # never leave windows click-through behind a crash
        print(f"layers.py: {e!r}", file=sys.stderr)
    finally:
        layers.cleanup()
        release_pidfile(PIDFILE)
    return 0


def cmd_enter():
    ipc = Ipc()
    snap = snapshot(ipc)
    state = {"active": {}, "history": {}}
    for output, mon in snap.items():
        # Every monitor starts on layer 1, with the windows you see now. The
        # other workspaces of that monitor that hold a window follow as layers
        # 2, 3, ... in workspace order (the ninth and later all land on 9).
        shown = mon["workspace"]
        state["active"][output] = 1
        state["history"][output] = [1]
        cmds = []
        for win in mon["windows"]:
            set_layer(ipc, win["con_id"], 1)
            if not win["floating"]:
                cmds.append(f"[con_id={win['con_id']}] floating enable")
        others = [ws for ws in mon["others"]
                  if not ws["name"].startswith("__i3") and windows_of(ws)]
        others.sort(key=lambda ws: (ws.get("num", -1) < 0, ws.get("num", -1), ws["name"]))
        for i, ws in enumerate(others):
            n = clamp(i + 2)
            for con in windows_of(ws):
                set_layer(ipc, con["id"], n)
                cmds.append(f'[con_id={con["id"]}] move container to workspace "{shown["name"]}"')
                if con.get("floating") not in ("user_on", "auto_on"):
                    cmds.append(f"[con_id={con['id']}] floating enable")
        if cmds:
            ipc.command("; ".join(cmds))
    save_state(state)
    return 0


def cmd_exit():
    pid = daemon_pid()
    if pid:
        os.kill(pid, signal.SIGTERM)
        for _ in range(20):
            if not os.path.exists(f"/proc/{pid}"):
                break
            time.sleep(0.05)
    ipc = Ipc()
    x11 = X11()
    cmds = []
    leave_parked(ipc)
    # Parked windows go back to the workspace their monitor shows.
    parked = {w["con_id"]: mon["workspace"]["name"]
              for mon in snapshot(ipc).values() for w in mon["windows"] if w["parked"]}

    def walk(n):
        if n.get("window") is not None:
            yield n
        for key in ("nodes", "floating_nodes"):
            for child in n.get(key, ()):
                yield from walk(child)
    for con in walk(ipc.tree()):
        marks = [m for m in con.get("marks", ()) if OUR_MARK.match(m)]
        if not marks:
            continue
        x11.set_click_through(con["window"], False)
        x11.set_inactive(con["window"], False)
        if f"layerhide_{con['id']}" in marks:
            x11.set_hidden(con["window"], False)
        for m in marks:
            cmds.append(f"[con_id={con['id']}] unmark {m}")
        if con["id"] in parked:
            cmds.append(f"[con_id={con['id']}] move container to workspace "
                        f'"{parked[con["id"]]}"')
        if f"layerfs_{con['id']}" in marks:
            cmds.append(f"[con_id={con['id']}] fullscreen enable")
    x11.sync()
    if cmds:
        ipc.command("; ".join(cmds))
    for f in (STATE_FILE, BAR_FILE):
        try:
            os.unlink(f)
        except OSError:
            pass
    # The bar goes back to the workspaces: workspaces.sh re-reads on any tick.
    ipc.request(SEND_TICK, BAR_TICK)
    return 0


def cmd_status():
    ipc = Ipc()
    state = load_state()
    out = {}
    for output, mon in snapshot(ipc).items():
        out[output] = {
            "active": int(state["active"].get(output, 1)),
            "windows": [{"con_id": w["con_id"], "layer": w["layer"], "pinned": w["pinned"],
                         "hidden": w["hidden"],
                         "name": w["name"]}
                        for w in mon["windows"]],
        }
    print(json.dumps(out, indent=2))
    return 0


def main(argv):
    cmds = {"watch": cmd_watch, "enter": cmd_enter, "exit": cmd_exit, "status": cmd_status}
    if len(argv) != 1 or argv[0] not in cmds:
        print("usage: layers.py watch | enter | exit | status", file=sys.stderr)
        return 2
    return cmds[argv[0]]()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
