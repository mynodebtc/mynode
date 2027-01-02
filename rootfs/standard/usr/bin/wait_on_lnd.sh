#!/bin/bash

source /usr/share/mynode/mynode_config.sh

NETWORK=mainnet
if [ -f $IS_TESTNET_ENABLED_FILE ]; then
    NETWORK=testnet
fi

# Wait until lnd is synced
echo "Checking if LND is synced..."
/usr/bin/mynode_run_as_user.sh lnd lncli --network=$NETWORK --lnddir /mnt/hdd/mynode/lnd getinfo | grep 'synced_to_chain":\s*true'
while [ $? -ne 0 ]; do
    echo "LND not synced, sleeping for 60 seconds..."
    /bin/sleep 60s
    /usr/bin/mynode_run_as_user.sh lnd lncli --network=$NETWORK --lnddir /mnt/hdd/mynode/lnd getinfo | grep 'synced_to_chain":\s*true'
done
echo "LND is ready."
exit 0