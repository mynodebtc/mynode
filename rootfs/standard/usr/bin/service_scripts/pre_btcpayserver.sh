#!/bin/bash

source /usr/share/mynode/mynode_config.sh

set -x

# Update Bitcoin RPC Credentials. BTCPay Server has its own login, for the methods in
# bitcoin_rpc_methods of its app JSON.
set +x
NBXPLORER_VARIABLES_FILE=/mnt/hdd/mynode/btcpayserver/btcpayserver-docker/Generated/nbxplorer-variables.env
BTCRPCPW=$(head -n 1 $APP_CREDENTIALS_DIR/btcpayserver/bitcoin_rpc_password) || exit 1
install -m 600 /dev/null $NBXPLORER_VARIABLES_FILE
echo "NBXPLORER_BTCRPCUSER=btcpayserver"      > $NBXPLORER_VARIABLES_FILE
echo "NBXPLORER_BTCRPCPASSWORD=$BTCRPCPW"    >> $NBXPLORER_VARIABLES_FILE
set -x

# BTCPay reads only these macaroons from LND's folder, so give it copies in a folder of its own
# (mounted at /etc/lnd_bitcoin by lnd.custom.yml). Refreshed on every start.
LND_MACAROON_DIR=/mnt/hdd/mynode/lnd/data/chain/bitcoin/mainnet
BTCPAY_LND_DIR=/mnt/hdd/mynode/btcpayserver/lnd
BTCPAY_MACAROON_DIR=$BTCPAY_LND_DIR/data/chain/bitcoin/mainnet
mkdir -p $BTCPAY_MACAROON_DIR
chown -R root:root $BTCPAY_LND_DIR
chmod 700 $BTCPAY_LND_DIR
for macaroon in admin.macaroon readonly.macaroon invoice.macaroon; do
    if [ -f "$LND_MACAROON_DIR/$macaroon" ] && [ ! -L "$LND_MACAROON_DIR/$macaroon" ]; then
        install -m 600 -o root -g root "$LND_MACAROON_DIR/$macaroon" "$BTCPAY_MACAROON_DIR/$macaroon.tmp"
        mv -f "$BTCPAY_MACAROON_DIR/$macaroon.tmp" "$BTCPAY_MACAROON_DIR/$macaroon"
    else
        rm -f "$BTCPAY_MACAROON_DIR/$macaroon"
    fi
done

# Set a value in BTCPay's .env, which its compose file reads. btcpay-setup.sh writes that file
# again on every install, so these are set on every start.
BTCPAY_ENV_FILE=/mnt/hdd/mynode/btcpayserver/.env
set_btcpay_env() {
    if [ ! -f "$BTCPAY_ENV_FILE" ]; then
        return
    fi
    if grep -q "^$1=" "$BTCPAY_ENV_FILE"; then
        sed -i "s/^$1=.*/$1=$2/" "$BTCPAY_ENV_FILE"
    else
        echo "$1=$2" >> "$BTCPAY_ENV_FILE"
    fi
}

# BTCPay itself listens on 127.0.0.1:61392; nginx serves it on 49392 and 49393
set_btcpay_env NOREVERSEPROXY_HTTP_PORT 127.0.0.1:61392

# LND makes its own certificate, which BTCPay accepts by this fingerprint (see lnd.custom.yml)
LND_CERT_THUMBPRINT=$(openssl x509 -in /mnt/hdd/mynode/lnd/tls.cert -noout -fingerprint -sha256 | cut -d= -f2 | tr -d ':')
set_btcpay_env LND_CERT_THUMBPRINT "$LND_CERT_THUMBPRINT"

# Compose files generated before these mounts changed still list the old ones. A new BTCPay
# version is generated from the updated fragments.
GENERATED_COMPOSE=/mnt/hdd/mynode/btcpayserver/btcpayserver-docker/Generated/docker-compose.generated.yml
if [ -f "$GENERATED_COMPOSE" ]; then
    sed -i -e '\#^[[:space:]]*-[[:space:]]*"\?/mnt/hdd/mynode/bitcoin:/root/\.bitcoin"\?[[:space:]]*$#d' \
           -e 's#"\?/mnt/hdd/mynode/lnd:/etc/lnd_bitcoin"\?[[:space:]]*$#"/mnt/hdd/mynode/btcpayserver/lnd:/etc/lnd_bitcoin:ro"#' \
           "$GENERATED_COMPOSE"
fi
