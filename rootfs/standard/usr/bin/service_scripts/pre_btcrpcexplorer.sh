#!/bin/bash

source /usr/share/mynode/mynode_config.sh

set -x

# Initialize BTC RPC Explorer Config
mkdir -p /opt/mynode/btc-rpc-explorer
cp /usr/share/mynode/btcrpcexplorer_env /opt/mynode/btc-rpc-explorer/.env
chown -R bitcoin:bitcoin /opt/mynode/btc-rpc-explorer

# The explorer has its own Bitcoin RPC login (see mynode_app_credentials.sh)
set +x
BTCRPCPW=$(head -n 1 $APP_CREDENTIALS_DIR/btcrpcexplorer/bitcoin_rpc_password)
if [ -f /opt/mynode/btc-rpc-explorer/.env ]; then
    printf 's/BTCEXP_BITCOIND_PASS=.*/BTCEXP_BITCOIND_PASS=%s/g\n' "$BTCRPCPW" | sed -i -f - /opt/mynode/btc-rpc-explorer/.env
    chmod 600 /opt/mynode/btc-rpc-explorer/.env
fi
set -x

# Enable / disable token requirement
if [ -f /mnt/hdd/mynode/settings/.btcrpcexplorer_disable_token ]; then
    sed -i "s/BTCEXP_SSO_TOKEN_FILE/#BTCEXP_SSO_TOKEN_FILE/g" /opt/mynode/btc-rpc-explorer/.env
fi
