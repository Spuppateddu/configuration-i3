#!/usr/bin/env bash
# Play a short sound when dunst shows a notification (the [sound] rule in dunstrc).

# Feedback for a key I just pressed, and low urgency: no sound.
case "${DUNST_APP_NAME:-}" in player | desktop | theme) exit 0 ;; esac
[[ "${DUNST_URGENCY:-}" == LOW ]] && exit 0

sound=/usr/share/sounds/Yaru/stereo/dialog-question.oga # yaru-theme-sound
[[ -r "$sound" ]] || exit 0
exec paplay "$sound"
