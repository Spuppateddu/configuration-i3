#!/usr/bin/env python3
# Open an app on the workspace it was launched from, not on the one that has
# focus when its window finally shows up.
#
# rofi's $mod+space runs every launch through this script (`-run-command` and
# `-run-shell-command` on that binding in `config`). It notes the focused workspace, starts
# the app, then watches i3's window events. A new window that belongs to the app
# is moved back to the noted workspace if it opened on another one. So a slow app
# launched on workspace 2 still lands on 2 after you moved on to 4.
#
# A window belongs to the app if its process carries our token in its
# environment (children inherit it, even after their parent exits), or descends
# from the process we started. A window i3 placed by an `assign` rule is left
# alone: we move only windows that landed on the workspace focused at that moment.
# An app that hands off to an instance already running (Firefox, for one) opens
# its window from that old process, so it is not matched and stays where i3 puts it.
#
# On the floating desktop float.sh places every new window with `move position`
# in the coordinates of the monitor you are on. If the noted workspace is on the
# other monitor, i3 hands the window back to this one. So after the move we check
# for a while and move it again until it stays, then let float.sh place it there.
#
# The watch stops WAIT_S seconds after launch, or EXTRA_S seconds after the
# first matched window (splash screens, a second main window).
#   launch_here.py <cmd> [args…]
import json
import os
import select
import subprocess
import sys
import time
import uuid

WAIT_S = 60
EXTRA_S = 5
TOKEN_VAR = "BLE_LAUNCH_TOKEN"
# How long to keep a moved window on its workspace, and how long it must stay
# there before we call it settled.
SETTLE_S = 2.0
STABLE_S = 0.5
FLOAT_SH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "float.sh")


def i3(*args):
    out = subprocess.run(["i3-msg", *args], capture_output=True, text=True).stdout
    return json.loads(out) if out else None


def focused_workspace():
    for ws in i3("-t", "get_workspaces") or []:
        if ws.get("focused"):
            return ws["name"]
    return None


def window_pid(xid):
    out = subprocess.run(["xprop", "-id", str(xid), "_NET_WM_PID"],
                         capture_output=True, text=True).stdout
    try:
        return int(out.rsplit("=", 1)[1])
    except (IndexError, ValueError):
        return None


def has_token(pid, token):
    try:
        with open(f"/proc/{pid}/environ", "rb") as f:
            return f"{TOKEN_VAR}={token}".encode() in f.read().split(b"\0")
    except OSError:
        return False


def descends_from(pid, root):
    for _ in range(64):
        if pid == root:
            return True
        if pid <= 1:
            return False
        try:
            with open(f"/proc/{pid}/stat") as f:
                # Field 4 is the parent; the name in (…) may hold spaces.
                pid = int(f.read().rsplit(")", 1)[1].split()[1])
        except (OSError, IndexError, ValueError):
            return False
    return False


def workspace_of(con_id, node=None, ws=None):
    if node is None:
        node = i3("-t", "get_tree")
    if node.get("type") == "workspace":
        ws = node["name"]
    if node.get("id") == con_id:
        return ws
    for child in node.get("nodes", []) + node.get("floating_nodes", []):
        found = workspace_of(con_id, child, ws)
        if found:
            return found
    return None


def quote(name):
    return '"' + name.replace("\\", "\\\\").replace('"', '\\"') + '"'


def send_back(con_id, target):
    move = f"[con_id={con_id}] move container to workspace {quote(target)}"
    end = time.monotonic() + SETTLE_S
    stable_since = None
    while time.monotonic() < end:
        ws = workspace_of(con_id)
        if ws is None:              # closed already
            return
        if ws != target:
            i3(move)
            stable_since = None
        elif stable_since is None:
            stable_since = time.monotonic()
        elif time.monotonic() - stable_since >= STABLE_S:
            break
        time.sleep(0.1)
    # Size and spot it on its own monitor; a tiled window is left alone there.
    if os.access(FLOAT_SH, os.X_OK):
        subprocess.run([FLOAT_SH, "place", str(con_id)],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def main():
    if len(sys.argv) < 2:
        sys.exit("usage: launch_here.py <cmd> [args…]")

    target = focused_workspace()
    token = uuid.uuid4().hex
    env = dict(os.environ, **{TOKEN_VAR: token})

    # Listen before the app starts, so a fast window is not missed.
    sub = subprocess.Popen(["i3-msg", "-t", "subscribe", "-m", '["window"]'],
                           stdout=subprocess.PIPE, text=True)
    try:
        app = subprocess.Popen(sys.argv[1:], env=env, start_new_session=True,
                               stdin=subprocess.DEVNULL,
                               stdout=subprocess.DEVNULL,
                               stderr=subprocess.DEVNULL)
    except OSError as e:
        sub.kill()
        sys.exit(f"launch_here.py: {e}")

    if target is None:
        sub.kill()
        return

    deadline = time.monotonic() + WAIT_S
    os.set_blocking(sub.stdout.fileno(), False)
    buf = ""
    while time.monotonic() < deadline:
        ready, _, _ = select.select([sub.stdout], [], [], deadline - time.monotonic())
        if not ready:
            break
        chunk = sub.stdout.read()
        if not chunk:
            break
        buf += chunk
        *lines, buf = buf.split("\n")
        for line in lines:
            try:
                ev = json.loads(line)
            except ValueError:
                continue
            if not isinstance(ev, dict) or ev.get("change") != "new":
                continue
            con = ev.get("container") or {}
            pid = window_pid(con.get("window") or 0)
            if pid is None or not (has_token(pid, token) or descends_from(pid, app.pid)):
                continue
            deadline = min(deadline, time.monotonic() + EXTRA_S)
            now = focused_workspace()
            if now != target and workspace_of(con["id"]) == now:
                send_back(con["id"], target)
    sub.kill()


if __name__ == "__main__":
    main()
