#!/usr/bin/env bash
# Play a short sound when dunst shows a notification (the [sound] rule in dunstrc).

# Feedback for a key I just pressed, and low urgency: no sound.
case "${DUNST_APP_NAME:-}" in player | desktop | theme) exit 0 ;; esac
[[ "${DUNST_URGENCY:-}" == LOW ]] && exit 0

sound=/usr/share/sounds/Yaru/stereo/dialog-question.oga # yaru-theme-sound
[[ -r "$sound" ]] || exit 0
# Set here, or PipeWire reuses the last volume it saved for paplay. 65536 = 100%.
exec paplay --volume="$((65536 * ${I3RC_SOUND_VOLUME:-70} / 100))" "$sound"
