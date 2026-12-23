#!/bin/bash

# Runs one of MyNode's own steps in the service of an app that runs in the sandbox:
#   ExecStartPre=+/usr/bin/mynode_root_step.sh /usr/bin/wait_on_bitcoin.sh
# The + runs the step as root, but it still gets the app's view of the files. This gives it the
# device's view. See Sandbox in doc/applications.md.

if [ $# -eq 0 ]; then
    echo "Usage: mynode_root_step.sh <command> [arguments]" >&2
    exit 1
fi

exec /usr/bin/nsenter --target 1 --mount -- "$@"
