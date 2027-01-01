#!/bin/bash

# Starts bos, inside its container. This device is a saved node, and the one bos uses unless the user's
# own settings name another.
NODE=this-device
FILE=~/.bos/$NODE/credentials.json
CREDENTIALS='{
  "cert_path": "/mnt/hdd/mynode/lnd/tls.cert",
  "macaroon_path": "/var/lib/mynode/app_credentials/bos/lnd.macaroon",
  "socket": "host.docker.internal:10009"
}'
if [ "$(cat $FILE 2> /dev/null)" != "$CREDENTIALS" ]; then
    mkdir -p ~/.bos/$NODE
    # bos can run more than once at the same time
    echo "$CREDENTIALS" > $FILE.$HOSTNAME
    mv $FILE.$HOSTNAME $FILE
fi
if ! grep -qsE '"default_saved_node": *"[^"]' ~/.bos/config.json; then
    export BOS_DEFAULT_SAVED_NODE=$NODE
fi

exec /opt/mynode/bos/bin/bos "$@"
