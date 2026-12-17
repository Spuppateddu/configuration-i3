#!/usr/bin/env python3
# Window counters for the bar: per output, how many windows on its visible
# workspace you can click right now, and how many there are in all.
# Shape: {"eDP-1": {"vis": 2, "all": 3, "focused": true}, ...}
# `focused`: this monitor has the focus, so the bar can colour its chip by it.
#
# "Visible" means clickable: some part of the window, at least MIN_PX x MIN_PX,
# is not covered by a window above it. A sliver — a few pixels, a bit of border
# — does not count. The stacking order is i3's own: tiled windows at the bottom,
# then the floating ones in floating_nodes order, the last one on top. Only the
# shown tab of a tabbed or stacked container is visible, and a fullscreen
# window hides everything else on the workspace.
#
# i3 sends no event when a floating window is moved or resized (by a command or
# the mouse), so the tree is re-read every POLL_S as well as on each event, and
# a line is printed only when a number changes.
#
# In the layer desktop ($mod+y, scripts/layers.py) only the active layer counts:
# the other layers' windows take no clicks and cover nothing. Their layer is the
# mark layer<N>_<con_id>, the active layer of each output is in layers.py's
# state file, and layers.py's ticks are an event here too. A window hidden by
# $mod+x there (mark layerhide_<con_id>) counts in "all" but is never visible
# and covers nothing, so the bar says 0/2: something is hidden. One hidden in
# fullscreen waits on a workspace of its own, off-layers-<con_id>: it counts too.
import json
import os
import re
import select
import socket
import struct
import subprocess
import sys
import time

MIN_PX = int(os.environ.get("I3RC_VISIBLE_MIN_PX", "30"))
POLL_S = 1.0

LAYER_FILE = os.environ.get("I3RC_LAYER_FILE",
                            os.path.expanduser("~/.i3rc/85-layer-mode.local"))
PARK_PREFIX = "off-layers-"   # same as layers.py
LAYER_MARK = re.compile(r"^layer([1-9])_(\d+)$")


def runtime_dir():
    # Same rule as scripts/runtime_lib.sh and layers.py.
    d = os.environ.get("XDG_RUNTIME_DIR")
    if not d or not os.path.isdir(d):
        d = os.path.join(os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache"), "i3rc")
    return d


def active_layers():
    """{output: active layer} in the layer desktop, None outside it."""
    if not os.path.exists(LAYER_FILE):
        return None
    try:
        with open(os.path.join(runtime_dir(), "i3rc-layers.json")) as f:
            return {k: int(v) for k, v in json.load(f).get("active", {}).items()}
    except (OSError, ValueError, AttributeError):
        return {}


def layer_of(con):
    for m in con.get("marks", ()):
        hit = LAYER_MARK.match(m)
        if hit and int(hit.group(2)) == con["id"]:
            return int(hit.group(1))
    return None


# i3's IPC socket, spoken directly: no i3-msg process per read. Opened on first
# use and again after i3 restarts (the old socket then fails).
GET_WORKSPACES, GET_TREE = 1, 4
_sock = None


def _connect():
    path = subprocess.run(["i3", "--get-socketpath"], capture_output=True,
                          text=True).stdout.strip()
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.connect(path)
    return s


def _recv(s, n):
    buf = b""
    while len(buf) < n:
        chunk = s.recv(n - len(buf))
        if not chunk:
            raise OSError("i3 closed the socket")
        buf += chunk
    return buf


def i3(msg_type):
    global _sock
    try:
        if _sock is None:
            _sock = _connect()
        _sock.sendall(b"i3-ipc" + struct.pack("=II", 0, msg_type))
        n, _ = struct.unpack("=II", _recv(_sock, 14)[6:])
        return json.loads(_recv(_sock, n))
    except (OSError, ValueError):
        if _sock is not None:
            _sock.close()
        _sock = None
        return None


def leaves(con):
    """Every window under con, tiled or floating."""
    if con.get("window") is not None:
        yield con
    for c in con.get("nodes", []) + con.get("floating_nodes", []):
        yield from leaves(c)


def shown_tiled(con):
    """Tiled windows under con that are drawn: one tab per tabbed/stacked."""
    if con.get("window") is not None:
        yield con
        return
    kids = con.get("nodes", [])
    if con.get("layout") in ("tabbed", "stacked") and kids:
        top = con.get("focus", [None])[0] if con.get("focus") else None
        kids = [c for c in kids if c["id"] == top] or kids[:1]
    for c in kids:
        yield from shown_tiled(c)


def clip(r, area):
    x0, y0 = max(r["x"], area["x"]), max(r["y"], area["y"])
    x1 = min(r["x"] + r["width"], area["x"] + area["width"])
    y1 = min(r["y"] + r["height"], area["y"] + area["height"])
    return x0, y0, x1, y1


def clickable(rect, above, area):
    """True if a MIN_PX square inside rect (and the area) misses every rect above.

    Works on the square's top-left corner: it may go anywhere in the window
    shrunk by MIN_PX, and each window above blocks the corners whose square
    would touch it. If any corner is free, one is free that sits on the left
    edge or right after a blocker, and on the top edge or right below one — so
    only those few points need checking.
    """
    t = MIN_PX
    x0, y0, x1, y1 = clip(rect, area)
    if x1 - x0 < t or y1 - y0 < t:
        return False
    bl = [(b["x"] - t, b["y"] - t, b["x"] + b["width"], b["y"] + b["height"])
          for b in above]
    xs = [x0] + [b[2] for b in bl if x0 <= b[2] <= x1 - t]
    ys = [y0] + [b[3] for b in bl if y0 <= b[3] <= y1 - t]
    for cx in xs:
        for cy in ys:
            if not any(a < cx < c and b < cy < d for a, b, c, d in bl):
                return True
    return False


def hidden(con):
    return f"layerhide_{con['id']}" in con.get("marks", ())


def count(ws, layer=None, parked=()):
    """parked: the workspaces of hidden fullscreen windows on this monitor.
    layer: the active layer in the layer desktop, else None (every window).
    A window with no layer mark yet counts as the active layer, as layers.py
    will put it there."""
    def live(con):
        if any((w.get("window_properties") or {}).get("class") == "i3rc-layer-void"
               for w in leaves(con)):
            return False
        return layer is None or all(layer_of(w) in (None, layer) or w.get("sticky")
                                    for w in leaves(con))

    allw = [w for c in (ws, *parked) for w in leaves(c) if live(w)]
    area = ws["rect"]
    fs = [w for w in allw if w.get("fullscreen_mode") == 1 and not hidden(w)]
    if fs:
        return {"vis": 1, "all": len(allw)}
    # Bottom to top: (rect, window) pairs. A floating con is drawn as one frame.
    stack = [(w["rect"], w) for w in shown_tiled(ws) if live(w) and not hidden(w)]
    for fc in ws.get("floating_nodes", []):
        if live(fc) and not any(hidden(w) for w in leaves(fc)):
            stack.append((fc["rect"], fc))
    vis = 0
    for i, (r, _) in enumerate(stack):
        if clickable(r, [s[0] for s in stack[i + 1:]], area):
            vis += 1
    return {"vis": vis, "all": len(allw)}


def state():
    tree = i3(GET_TREE)
    wss = i3(GET_WORKSPACES)
    if tree is None or wss is None:
        return {}
    shown = {w["name"]: w["output"] for w in wss if w.get("visible")}
    focused = next((w["output"] for w in wss if w.get("focused")), None)
    layers = active_layers()
    out = {}
    for o in tree.get("nodes", []):
        for content in o.get("nodes", []):
            parked = [] if layers is None else [
                ws for ws in content.get("nodes", [])
                if (ws.get("name") or "").startswith(PARK_PREFIX)]
            for ws in content.get("nodes", []):
                if ws.get("type") == "workspace" and shown.get(ws["name"]) == o["name"]:
                    out[o["name"]] = count(
                        ws, None if layers is None else layers.get(o["name"], 1), parked)
                    out[o["name"]]["focused"] = o["name"] == focused
    return out


def main():
    last = None
    sub = None
    while True:
        if sub is None or sub.poll() is not None:
            sub = subprocess.Popen(
                ["i3-msg", "-t", "subscribe", "-m",
                 '["window","workspace","output","tick"]'],
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        ready, _, _ = select.select([sub.stdout], [], [], POLL_S)
        if ready:
            # Drain the burst: one switch fires several events. Nothing read
            # means i3 went away (a restart): wait, then subscribe again.
            if not os.read(sub.stdout.fileno(), 65536):
                sub.wait()
                sub = None
                time.sleep(1)
        cur = state()
        if cur != last:
            print(json.dumps(cur, separators=(",", ":")), flush=True)
            last = cur


if __name__ == "__main__":
    try:
        main()
    except (KeyboardInterrupt, BrokenPipeError):
        sys.exit(0)
