#!/bin/bash

# Starts Mempool's backend in its container, with the image's own start script. That script fills
# in mempool-config.json from the environment, which has to be a copy: the image is read-only.

export CORE_RPC_PASSWORD=$(head -n 1 /credentials/bitcoin_rpc_password)
export MEMPOOL_CONFIG_FILE=/tmp/mempool-config.json

cp /backend/mempool-config.json $MEMPOOL_CONFIG_FILE
# With exec, the backend itself is told to stop, and saves its cache
sed -e "s#mempool-config.json#$MEMPOOL_CONFIG_FILE#g" -e 's#^node #exec node #' /backend/start.sh > /tmp/start.sh
exec bash /tmp/start.sh
