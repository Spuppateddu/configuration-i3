#!/usr/bin/env bash
# Like a left click on the oldest notification: opens it, or just closes it if it has
# nothing to open. It is the one on top, because dunstrc sorts by id.

set -u

# Waiting ones count too: when one closes, a waiting one takes its place on screen.
total() { echo "$(($(dunstctl count displayed) + $(dunstctl count waiting)))"; }

before="$(total)"
((before > 0)) || exit 0
dunstctl action 0
# dunst closes it after running its action. Still there = it had none.
sleep 0.1
(($(total) < before)) || dunstctl close
