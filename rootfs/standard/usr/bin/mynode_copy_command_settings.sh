#!/bin/bash

# Copy the settings of a command-line tool from admin's home folder to the app's data folder. The tool ran
# as admin before it ran in a container. MyNode runs this, as root, once before it changes the command.
# admin's files stay, and settings the app already has are kept.

APP="$1"

case "$APP" in
    bos)       FROM=/home/admin/.bos           TO=.bos ;;
    lndmanage) FROM=/home/admin/.lndmanage     TO=.lndmanage ;;
    lntop)     FROM=/home/admin/.lntop         TO=.lntop ;;
    noscl)     FROM=/home/admin/.config/nostr  TO=.config/nostr ;;
    *)         exit 0 ;;
esac

# Each account opens only its own files
as_app() {
    runuser -u "$APP" -- "$@"
}

cd "/mnt/hdd/mynode/$APP" || exit 1
if ! runuser -u admin -- test -d "$FROM" || as_app test -e "$TO"; then
    exit 0
fi
echo "Copying the settings of $APP from $FROM"
as_app rm -rf "$TO.new"
as_app mkdir -p "$TO.new" || exit 1
# Files that admin cannot open, such as those of a tool that was run with sudo, are left out
runuser -u admin -- tar -C "$FROM" --ignore-failed-read -cf - . | as_app tar -C "$TO.new" -xf -
RESULT=(${PIPESTATUS[@]})
# 1: a file changed while it was read
if [ ${RESULT[0]} -le 1 ] && [ ${RESULT[1]} = 0 ] && as_app mv -T "$TO.new" "$TO"; then
    exit 0
fi
echo "Could not copy the settings of $APP"
as_app rm -rf "$TO.new"
exit 1
