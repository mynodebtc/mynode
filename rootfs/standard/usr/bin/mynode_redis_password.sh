#!/bin/bash

# The Redis password. LNDHub is the only app that uses Redis.
#
#   mynode_redis_password.sh          Makes the password (see the include at the end of
#                                     /etc/redis/redis.conf), before Redis starts. It is replaced
#                                     when LNDHub does not have a copy of it.
#   mynode_redis_password.sh lndhub   Gives LNDHub its copy, before LNDHub starts
#
# Run as root.

source /usr/share/mynode/mynode_config.sh

# The character ranges below must mean ASCII, whatever locale this runs under
export LC_ALL=C

REDIS_CONF_DIR="/etc/redis"
PASSWORD_CONF="$REDIS_CONF_DIR/mynode_redis_password.conf"
APP_COPY="$APP_CREDENTIALS_DIR/lndhub/redis_password"

# Redis and LNDHub can start at the same time
exec 9> /run/lock/mynode_redis_password.lock
flock 9

umask 077

# Redis only reads its config. Its package gives the folder to Redis at an install or upgrade. The
# folder is changed first, so nothing in it changes after that.
mkdir -p "$REDIS_CONF_DIR"
chown root:redis "$REDIS_CONF_DIR"
chmod 750 "$REDIS_CONF_DIR"
chown -R root:redis "$REDIS_CONF_DIR"
find "$REDIS_CONF_DIR" -type f -exec chmod 640 {} +
if [ -L "$PASSWORD_CONF" ] || [ ! -f "$PASSWORD_CONF" ]; then
    rm -rf "$PASSWORD_CONF"   # Not one of this script
fi

password=""
if [ -f "$PASSWORD_CONF" ]; then
    password="$(sed -n 's/^requirepass \([A-Za-z0-9]\{32,\}\)$/\1/p' "$PASSWORD_CONF" | head -n 1)"
fi

if [ "$1" = "lndhub" ]; then
    if [ -z "$password" ]; then
        echo "Redis has no password yet. It gets one when it starts." >&2
        exit 1
    fi
    TMP_FILE="$(mktemp "${APP_COPY}.XXXXXX")" || exit 1
    echo "$password" > "$TMP_FILE"
    chown lndhub:lndhub "$TMP_FILE"
    mv -fT "$TMP_FILE" "$APP_COPY"
elif [ -z "$password" ] || [ "$(cat "$APP_COPY" 2> /dev/null)" != "$password" ]; then
    password="$(< /dev/urandom tr -dc A-Za-z0-9 | head -c 48)"
    TMP_FILE="$(mktemp "${PASSWORD_CONF}.XXXXXX")" || exit 1
    echo "requirepass $password" > "$TMP_FILE"
    chown root:redis "$TMP_FILE"
    chmod 640 "$TMP_FILE"
    mv -fT "$TMP_FILE" "$PASSWORD_CONF"
fi
