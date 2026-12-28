#!/bin/bash

sleep 10s

# Set folders g+x so files can be navigated by the lnd group (admin), and by no one else
chmod g+x,o-rwx /mnt/hdd/mynode/lnd/data || true
chmod g+x,o-rwx /mnt/hdd/mynode/lnd/data/chain || true
chmod g+x,o-rwx /mnt/hdd/mynode/lnd/data/chain/bitcoin || true
chmod g+x,o-rwx /mnt/hdd/mynode/lnd/data/chain/bitcoin/mainnet || true

# New files should be 640, if it already exists update it so the lnd group can read the macaroon
if [ -f /mnt/hdd/mynode/lnd/data/chain/bitcoin/mainnet/admin.macaroon ]; then
    chmod 640 /mnt/hdd/mynode/lnd/data/chain/bitcoin/mainnet/admin.macaroon
fi

exit 0