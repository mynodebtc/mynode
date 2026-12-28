#!/bin/sh

# Starts PyBlock in its container, which the Dockerfile from install_pyblock.sh makes. PyBlock
# runs in its data folder, /data, and keeps its settings and what its menus download there.

set -e
umask 077
cd /data
mkdir -p config .bitcoin
rm -f debug_*.log

# The Bitcoin login MyNode made for PyBlock, for bitcoin-cli and for PyBlock itself
RPC_PASSWORD=$(cat /credentials/bitcoin_rpc_password)
cat > .bitcoin/bitcoin.conf << EOF2
rpcconnect=host.docker.internal
rpcuser=pyblock
rpcpassword=$RPC_PASSWORD
EOF2
python3 - << 'EOF2'
import os, pickle

with open(".bitcoin/bitcoin.conf") as f:
    login = dict(line.strip().split("=", 1) for line in f)
with open("config/bclock.conf", "wb") as f:
    pickle.dump({"ip_port": "http://{}:8332".format(login["rpcconnect"]), "rpcuser": login["rpcuser"],
                 "rpcpass": login["rpcpassword"], "bitcoincli": "bitcoin-cli"}, f)

# What PyBlock asks at its first start: "B" is the menu with Bitcoin and without Lightning
if not os.path.exists("config/intro.conf"):
    with open("config/intro.conf", "wb") as f:
        pickle.dump("B", f)
EOF2

# PyBlock looks for these in the folder it runs in
for NAME in SPV SHS.py images resources; do
    ln -sfn /app/pybitblock/$NAME $NAME
done

exec python3 /app/pybitblock/PyBlock.py
