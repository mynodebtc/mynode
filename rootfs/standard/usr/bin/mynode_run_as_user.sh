#!/bin/bash

# Runs a program as another user, with that user's home folder. For root, which starts the programs
# of Bitcoin, LND, Electrum Server and so on this way.
#
# Usage: mynode_run_as_user.sh <user> <program> [arguments]

if [ $# -lt 2 ]; then
    echo "Usage: mynode_run_as_user.sh <user> <program> [arguments]" >&2
    exit 1
fi

RUN_USER=$1
shift
exec runuser -u "$RUN_USER" -- env HOME="$(getent passwd "$RUN_USER" | cut -d: -f6)" "$@"
