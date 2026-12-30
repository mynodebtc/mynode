#!/bin/bash

source /usr/share/mynode/mynode_config.sh

set -x
set -e

# Only the explorer uses these folders. It keeps its login token and its cache in the second one.
chmod 700 /opt/mynode/btcrpcexplorer /mnt/hdd/mynode/btcrpcexplorer
rm -f /opt/mynode/btcrpcexplorer/token

# The settings are made from MyNode's template each time the explorer starts
install -m 600 /usr/share/mynode_apps/btcrpcexplorer/app_data/btcrpcexplorer_env /opt/mynode/btcrpcexplorer/.env

# The explorer has its own Bitcoin RPC login (see mynode_app_credentials.sh)
set +x
BTCRPCPW=$(head -n 1 $APP_CREDENTIALS_DIR/btcrpcexplorer/bitcoin_rpc_password)
printf 's/BTCEXP_BITCOIND_PASS=.*/BTCEXP_BITCOIND_PASS=%s/g\n' "$BTCRPCPW" | sed -i -f - /opt/mynode/btcrpcexplorer/.env
set -x

# Enable / disable token requirement
if [ -f /mnt/hdd/mynode/settings/.btcrpcexplorer_disable_token ]; then
    sed -i "s/BTCEXP_SSO_TOKEN_FILE/#BTCEXP_SSO_TOKEN_FILE/g" /opt/mynode/btcrpcexplorer/.env
fi
