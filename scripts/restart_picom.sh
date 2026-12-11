#!/usr/bin/env bash
# The compositor, started from i3 with `exec_always`: on every reload too.
#
# A plain `exec_always picom` started a second picom at each reload next to the
# running one. The new one gives up (only one compositor per screen), but the
# old one, left running since login, once stopped unredirecting a fullscreen
# game: every game frame went through picom again, paced to the 60 Hz monitor,
# and L4D2 stuttered whenever a video played on the other screen. A fresh
# picom fixed it. So each reload now stops the old one and starts a fresh one.

command -v picom >/dev/null 2>&1 || exit 0

pkill -x -u "$(id -u)" picom 2>/dev/null
# Wait for it to really quit (max 2 s): it holds the compositor selection on
# the screen until it exits, and a new picom started before that gives up.
for _ in $(seq 20); do
    pgrep -x -u "$(id -u)" picom >/dev/null || break
    sleep 0.1
done

exec picom --config "$HOME/.i3rc/picom/picom.conf"
