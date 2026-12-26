#!/bin/bash

# Writes a file in a folder that belongs to another user, with the contents it reads from stdin. The
# user writes a new file and moves it in place, so the file is theirs and is never half written.
#
# Usage: mynode_write_as_user.sh <user> <mode> <file> < <contents>

if [ $# -ne 3 ]; then
    echo "Usage: mynode_write_as_user.sh <user> <mode> <file> < <contents>" >&2
    exit 1
fi

if ! runuser -u "$1" -- /bin/bash -c '
    umask 077
    tmp=$(mktemp "$2.XXXXXX") || exit 1
    if cat > "$tmp" && chmod "$1" "$tmp" && mv -fT "$tmp" "$2"; then
        exit 0
    fi
    rm -f "$tmp"
    exit 1' _ "$2" "$3"; then
    echo "ERROR: could not write $3" >&2
    exit 1
fi
