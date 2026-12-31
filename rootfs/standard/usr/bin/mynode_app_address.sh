#!/bin/bash

# Writes the addresses an app can be opened at to /run/mynode/<app>.env, for an app that has to know
# them. A service uses it with these lines (see The app's service in doc/applications.md):
#   ExecStartPre=+/usr/bin/mynode_root_step.sh /usr/bin/mynode_app_address.sh <app>
#   EnvironmentFile=-/run/mynode/<app>.env
#
#   APP_ADDRESSES       Every address of the app's http_port and https_port, separated by commas:
#                       the device's IPs, host name, mynode.local, Tailscale name and Tor address
#   APP_PUBLIC_ADDRESS  The Tor address, or the local IP when there is none or Tor remote access is off
#
# Run as root, which can read the Tor address.

source /usr/share/mynode/mynode_config.sh

APP="$1"
APP_JSON="/usr/share/mynode_apps/$APP/$APP.json"
if [[ ! "$APP" =~ ^[a-z0-9_]+$ ]] || [ ! -f "$APP_JSON" ]; then
    echo "Usage: mynode_app_address.sh <app>" >&2
    exit 1
fi
HTTP_PORT=$(jq -r '.http_port // ""' "$APP_JSON")
HTTPS_PORT=$(jq -r '.https_port // ""' "$APP_JSON")
TOR_NAME=$(jq -r '.tor_service_name // .short_name' "$APP_JSON")
if [[ ! "$HTTP_PORT$HTTPS_PORT" =~ ^[0-9]*$ ]] || [[ ! "$TOR_NAME" =~ ^[a-z0-9_]+$ ]]; then
    echo "The ports or tor_service_name of $APP cannot be used" >&2
    exit 1
fi

# The app reads this once, at its start, so at boot wait (up to 30 seconds) for the LAN address
for i in $(seq 1 30); do
    ip -4 route get 1.1.1.1 2>/dev/null | grep -q " src " && break
    sleep 1
done

HOSTS="localhost 127.0.0.1 mynode.local"
NAME=$(hostname | tr '[:upper:]' '[:lower:]')
if [ -n "$NAME" ]; then
    HOSTS="$HOSTS $NAME $NAME.local"
fi
TAILSCALE=""
if command -v tailscale > /dev/null 2>&1; then
    TAILSCALE=$(timeout 5 tailscale status --json 2>/dev/null | python3 -I -c '
import json, sys
s = json.load(sys.stdin).get("Self", {})
print(" ".join([s.get("DNSName", "").rstrip(".")] + s.get("TailscaleIPs", [])))' 2>/dev/null)
fi
for addr in $(hostname -I) $TAILSCALE; do
    case "$addr" in
        fe80:*) ;;                      # Link-local IPv6 needs a zone ID, which browsers do not send
        *:*) HOSTS="$HOSTS [$addr]" ;;
        *) HOSTS="$HOSTS $addr" ;;
    esac
done

ONION=""
if [ ! -f /mnt/hdd/mynode/settings/tor_remote_access_disabled ] && [ ! -f /home/bitcoin/.mynode/tor_remote_access_disabled ]; then
    ONION=$(grep -a -m 1 -xE '[a-z2-7]{56}\.onion' "/var/lib/tor/mynode_$TOR_NAME/hostname" 2>/dev/null)
fi

ADDRESSES=""
for h in $HOSTS; do
    [ -n "$HTTP_PORT" ] && ADDRESSES="$ADDRESSES,http://$h:$HTTP_PORT"
    [ -n "$HTTPS_PORT" ] && ADDRESSES="$ADDRESSES,https://$h:$HTTPS_PORT"
done
if [ -n "$ONION" ]; then
    [ -n "$HTTP_PORT" ] && ADDRESSES="$ADDRESSES,http://$ONION"
    [ -n "$HTTPS_PORT" ] && ADDRESSES="$ADDRESSES,https://$ONION"
fi

LOCAL_IP=$(hostname -I | head -n 1 | cut -d' ' -f1)
umask 077
TMP_FILE=$(mktemp "$MYNODE_RUN_DIR/$APP.env.XXXXXX") || exit 1
{
    echo "APP_ADDRESSES=${ADDRESSES#,}"
    echo "APP_PUBLIC_ADDRESS=${ONION:-$LOCAL_IP}"
} > "$TMP_FILE"
mv -fT "$TMP_FILE" "$MYNODE_RUN_DIR/$APP.env"
