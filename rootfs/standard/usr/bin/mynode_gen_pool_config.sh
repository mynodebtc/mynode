#!/bin/bash

# Gen environment file to swap mainnet/testnet
if [ -f /mnt/hdd/mynode/settings/.testnet_enabled ]; then
    echo "NETWORK=testnet" > /run/mynode/pool.env
else
    echo "NETWORK=mainnet" > /run/mynode/pool.env
fi
