#!/bin/bash

# Gen environment file to swap mainnet/testnet
if [ -f /mnt/hdd/mynode/settings/.testnet_enabled ]; then
    echo "NETWORK=testnet"                                                                          >  /run/mynode/loop.env
    echo "LND_ADMIN_MACAROON_PATH=/mnt/hdd/mynode/lnd/data/chain/bitcoin/testnet/admin.macaroon"    >> /run/mynode/loop.env
else
    echo "NETWORK=mainnet"                                                                          >  /run/mynode/loop.env
    echo "LND_ADMIN_MACAROON_PATH=/mnt/hdd/mynode/lnd/data/chain/bitcoin/mainnet/admin.macaroon"    >> /run/mynode/loop.env
fi

# Copy config file
/usr/bin/mynode_write_as_user.sh bitcoin 644 /mnt/hdd/mynode/loop/loopd.conf < /usr/share/mynode/loopd.conf || true
