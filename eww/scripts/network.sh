#!/usr/bin/env bash
# Emits network state as JSON for the eww bar (deflisten).
# `kind` (wifi/eth/off) and `vpn` (light/hard/off) are the fields the bar draws;
# `label` carries the SSID for anything that wants it. The whole tick is builtins — no forks.
# `vpn` is the Agliè WireGuard mode (my-personal-setup home-hardware/vpn/aglie-vpn.sh):
# its interface exists in /sys only while the connection is up.

INTERVAL=2

REPO="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)"
source "$REPO/scripts/net_lib.sh"  || exit 1   # pick_iface, wifi_label
source "$REPO/scripts/emit_lib.sh" || exit 1   # json_escape

# `iw` is the only fork on this path and the SSID barely changes — cache it for
# SSID_TTL ticks (~43k spawns/day down to under 3k).
SSID_TTL=15
ssid_age=0; ssid_iface=""; ssid_label=""

while :; do
    pick_iface                      # sets IFACE / IFACE_KIND

    # vpnname = the NetworkManager connection (its interface has the same name).
    if   [ -d /sys/class/net/Aglie-hard ];  then vpn=hard;  vpnname=Aglie-hard
    elif [ -d /sys/class/net/Aglie-light ]; then vpn=light; vpnname=Aglie-light
    elif [ -d /sys/class/net/Aglie ];       then vpn=light; vpnname=Aglie
    else vpn=off; vpnname=""
    fi

    if [ -z "$IFACE" ]; then
        printf '{"kind":"off","label":"offline","vpn":"%s","vpnname":"%s"}\n' "$vpn" "$vpnname"
        # Drop the cached SSID: coming back up often means a new network.
        ssid_iface=""; ssid_age=0
        sleep "$INTERVAL"
        continue
    fi

    if [ "$IFACE_KIND" = "wifi" ]; then
        if [ "$IFACE" != "$ssid_iface" ] || [ "$ssid_age" -le 0 ]; then
            wifi_label ssid_label "$IFACE"
            ssid_iface=$IFACE; ssid_age=$SSID_TTL
        fi
        ssid_age=$(( ssid_age - 1 ))
        label=$ssid_label
    else
        label=$IFACE
        ssid_iface=""; ssid_age=0
    fi

    # Only the label needs escaping; `kind` is one of our own three literals.
    json_escape jlabel "$label"
    printf '{"kind":"%s","label":"%s","vpn":"%s","vpnname":"%s"}\n' "$IFACE_KIND" "$jlabel" "$vpn" "$vpnname"

    sleep "$INTERVAL"
done
