#!/bin/bash

# Redis, which has LNDHub's accounts, runs in one of LNDHub's containers. It used to run on the device:
# before LNDHub's first start, give LNDHub a copy of what Redis saved there. The old file stays.
#
# Run as root.

OLD_FILE="/mnt/hdd/mynode/redis/dump.rdb"
NEW_FOLDER="/mnt/hdd/mynode/lndhub/redis"

[ -e "$NEW_FOLDER" ] && exit 0

# Redis saves when it stops
systemctl stop redis-server > /dev/null 2>&1

if [ -f "$OLD_FILE" ] && [ ! -L "$OLD_FILE" ]; then
    # Only a complete copy gets the folder's name
    runuser -u lndhub -- /bin/bash -c '
        set -e
        umask 077
        rm -rf "$1.new"
        mkdir "$1.new"
        cat > "$1.new/dump.rdb"
        mv -T "$1.new" "$1"' bash "$NEW_FOLDER" < "$OLD_FILE" || exit 1
fi
exit 0
