#!/bin/bash

# Gen environment file to swap mainnet/testnet
if [ -f /mnt/hdd/mynode/settings/.testnet_enabled ]; then
    echo "NETWORK=testnet"                                                                          >  /run/mynode/pool.env
    echo "LND_ADMIN_MACAROON_PATH=/mnt/hdd/mynode/lnd/data/chain/bitcoin/testnet/admin.macaroon"    >> /run/mynode/pool.env
else
    echo "NETWORK=mainnet"                                                                          >  /run/mynode/pool.env
    echo "LND_ADMIN_MACAROON_PATH=/mnt/hdd/mynode/lnd/data/chain/bitcoin/mainnet/admin.macaroon"    >> /run/mynode/pool.env
fi
