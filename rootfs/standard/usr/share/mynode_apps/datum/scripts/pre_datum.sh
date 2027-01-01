#!/bin/bash

# This will run prior to launching the application

source /usr/share/mynode/mynode_config.sh
source /usr/share/mynode/mynode_functions.sh

set -e

DATUM_CONFIG=/mnt/hdd/mynode/datum/datum_config.json
# Hash of the last password MyNode set, so it can be told apart from one the user chose
SET_HASH_FILE=/mnt/hdd/mynode/datum/.app_password_hash

# Set the config's file mode. DATUM still starts with a config that belongs to another user.
if [ -f $DATUM_CONFIG ]; then
    chmod 600 $DATUM_CONFIG || true
fi

# Keep DATUM's own Bitcoin RPC login in the config current (see mynode_app_credentials.sh)
DATUM_RPC_PASSWORD_FILE=$APP_CREDENTIALS_DIR/datum/bitcoin_rpc_password
if [ -f $DATUM_CONFIG ] && [ -s $DATUM_RPC_PASSWORD_FILE ]; then
    BTCPSW=$(head -n 1 $DATUM_RPC_PASSWORD_FILE)
    if [ "$(jq -r '.bitcoind.rpcuser // ""' $DATUM_CONFIG)" != "datum" ] || \
       [ "$(jq -r '.bitcoind.rpcpassword // ""' $DATUM_CONFIG)" != "$BTCPSW" ]; then
        export BTCPSW
        (umask 077
         jq '.bitcoind.rpcuser = "datum" | .bitcoind.rpcpassword = env.BTCPSW' $DATUM_CONFIG > $DATUM_CONFIG.tmp
         mv $DATUM_CONFIG.tmp $DATUM_CONFIG)
    fi
    unset BTCPSW
fi

# The container's ports for the dashboard and for miners, which nginx passes on to (21000, 21001 and
# 23334), and the device's Bitcoin. Another address for Bitcoin is the user's own and stays.
if [ -f $DATUM_CONFIG ]; then
    (umask 077
     jq '.api.listen_addr = "0.0.0.0" | .api.listen_port = 31000 |
         .stratum.listen_addr = "0.0.0.0" | .stratum.listen_port = 23334 |
         (.bitcoind.rpcurl | strings) |= sub("^(?<scheme>http://)?(127.0.0.1|localhost):8332"; "\(.scheme // "")host.docker.internal:8332")' \
        $DATUM_CONFIG > $DATUM_CONFIG.tmp
     mv $DATUM_CONFIG.tmp $DATUM_CONFIG)
fi

function set_generated_datum_password() {
    DATUM_ADMIN_PASSWORD=$(generate_app_password)
    export DATUM_ADMIN_PASSWORD
    (umask 077
     jq '.api.admin_password = env.DATUM_ADMIN_PASSWORD' $DATUM_CONFIG > $DATUM_CONFIG.tmp
     mv $DATUM_CONFIG.tmp $DATUM_CONFIG
     printf '%s' "$DATUM_ADMIN_PASSWORD" | sha256sum | cut -d' ' -f1 > $SET_HASH_FILE)
    save_app_default_password datum "$DATUM_ADMIN_PASSWORD"
    unset DATUM_ADMIN_PASSWORD
}

if [ -f $DATUM_CONFIG ]; then
    CONFIG_PASSWORD=$(jq -r '.api.admin_password // ""' $DATUM_CONFIG)
    CONFIG_HASH=$(printf '%s' "$CONFIG_PASSWORD" | sha256sum | cut -d' ' -f1)

    # A password saved before the hash file existed was set by MyNode if it still matches the config
    if [ ! -f $SET_HASH_FILE ] && has_app_password datum && ! is_app_password_user_set datum && \
       [ "$(cat /mnt/hdd/mynode/datum/.app_password)" = "$CONFIG_PASSWORD" ]; then
        (umask 077; printf '%s\n' "$CONFIG_HASH" > $SET_HASH_FILE)
    fi

    if [ -z "$CONFIG_PASSWORD" ] || [ "$CONFIG_PASSWORD" = "bolt" ]; then
        # Fresh config, or still using the old default password
        set_generated_datum_password
    elif [ -f $SET_HASH_FILE ] && [ "$(cat $SET_HASH_FILE)" = "$CONFIG_HASH" ]; then
        # MyNode's own password, so replace it if it was cleared by a reinstall or reset
        if ! has_app_password datum; then
            set_generated_datum_password
        fi
    else
        # The user changed the password in the DATUM config
        save_app_password_user_set datum
    fi
fi
