#!/bin/bash

# This will run prior to launching the application

source /usr/share/mynode/mynode_config.sh

# Public Pool has its own Bitcoin RPC login (see mynode_app_credentials.sh)
BTCPSW=$(head -n 1 $APP_CREDENTIALS_DIR/publicpool/bitcoin_rpc_password) || exit 1

(umask 077; echo """
# bitcoin node running in your private network 192.168.1.0/24
BITCOIN_RPC_URL=http://localhost
# If running in docker...
#BITCOIN_RPC_URL=http://host.docker.internal

BITCOIN_RPC_USER=publicpool
BITCOIN_RPC_PASSWORD=$BTCPSW
BITCOIN_RPC_PORT=8332
BITCOIN_RPC_TIMEOUT=10000

# Enable in bitcoin.conf with zmqpubrawblock=...
BITCOIN_ZMQ_HOST="tcp://localhost:28332"

API_PORT=3334
STRATUM_PORT=3333

#optional telegram bot
#TELEGRAM_BOT_TOKEN=

#optional discord bot
#DISCORD_BOT_CLIENTID=
#DISCORD_BOT_GUILD_ID=
#DISCORD_BOT_CHANNEL_ID=

#optional
DEV_FEE_ADDRESS=

# mainnet | testnet
NETWORK=mainnet

API_SECURE=false
# Default is "Public-Pool", you can change it to any string it will be removed if it will make the block or coinbase script too big
POOL_IDENTIFIER="Public-Pool on MyNode"
""" > /opt/mynode/publicpool/.env)
chmod 600 /opt/mynode/publicpool/.env
unset BTCPSW
