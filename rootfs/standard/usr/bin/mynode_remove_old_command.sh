#!/bin/bash

# Remove the copy of a command-line tool that an older version of MyNode installed as root.
# MyNode runs this once the tool is installed in its own folder, and when it is uninstalled.

export HOME=/root
cd /

case "$1" in
    bos)
        # npm takes a few seconds, so only run it when there is a copy to remove
        if [ -d "$(npm root -g 2> /dev/null)/balanceofsatoshis" ]; then
            npm uninstall -g balanceofsatoshis
        fi
        ;;
    lndmanage)
        rm -rf /usr/local/lib/mynode/venv/lndmanage /usr/local/lib/mynode/venv/lndmanage-*
        # The command's link, if it is still the one to that venv
        if [ "$(readlink /usr/local/bin/lndmanage)" = "/usr/local/lib/mynode/venv/lndmanage/bin/lndmanage" ]; then
            rm -f /usr/local/bin/lndmanage
        fi
        # The copy installed in the web UI's Python before lndmanage had its own venv
        if /usr/local/bin/python3 -m pip show -q lndmanage > /dev/null 2>&1; then
            /usr/local/bin/python3 -m pip uninstall -y lndmanage
        fi
        ;;
    lntop)
        rm -f /usr/local/go/bin/lntop
        ;;
    noscl)
        rm -f /usr/local/go/bin/noscl
        ;;
esac

exit 0
