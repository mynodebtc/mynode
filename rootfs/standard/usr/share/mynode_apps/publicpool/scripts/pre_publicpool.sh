#!/bin/bash

# This will run prior to launching the application

source /usr/share/mynode/mynode_config.sh

APP_FOLDER=/opt/mynode/publicpool
DATA_FOLDER=/mnt/hdd/mynode/publicpool

# The app opens its database in DB, in its own folder, where its container cannot write. DB is a link
# to the data folder, so the database also stays when the app is installed again. Older versions
# had it in DB itself: copy it once, the main file last, as it shows that the copy is complete.
if [ ! -L $APP_FOLDER/DB ]; then
    if [ -f $APP_FOLDER/DB/public-pool.sqlite ] && [ ! -f $DATA_FOLDER/public-pool.sqlite ]; then
        for FILE in public-pool.sqlite-wal public-pool.sqlite; do
            if [ -f $APP_FOLDER/DB/$FILE ]; then
                cp $APP_FOLDER/DB/$FILE $DATA_FOLDER/$FILE.new && mv $DATA_FOLDER/$FILE.new $DATA_FOLDER/$FILE || exit 1
            fi
        done
    fi
    if [ -d $APP_FOLDER/DB ]; then
        rm -rf $APP_FOLDER/DB.old
        mv $APP_FOLDER/DB $APP_FOLDER/DB.old || exit 1
    fi
    ln -s $DATA_FOLDER $APP_FOLDER/DB || exit 1
fi

# Public Pool has its own Bitcoin RPC login (see mynode_app_credentials.sh)
BTCPSW=$(head -n 1 $APP_CREDENTIALS_DIR/publicpool/bitcoin_rpc_password) || exit 1

(umask 077; echo """
BITCOIN_RPC_URL=http://host.docker.internal

BITCOIN_RPC_USER=publicpool
BITCOIN_RPC_PASSWORD=$BTCPSW
BITCOIN_RPC_PORT=8332
BITCOIN_RPC_TIMEOUT=10000

# mynode_firewall.sh lets the container of this app reach this port
BITCOIN_ZMQ_HOST="tcp://host.docker.internal:28332"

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
""" > $APP_FOLDER/.env)
chmod 600 $APP_FOLDER/.env
unset BTCPSW
