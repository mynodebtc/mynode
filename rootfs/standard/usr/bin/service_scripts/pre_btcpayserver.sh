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

# BTCPay has its own LND macaroon, for the permissions in lnd_permissions of its app JSON. It
# reads it from a folder of its own (mounted at /etc/lnd_bitcoin by lnd.custom.yml), where it is
# named admin.macaroon, whatever the name says. Every start makes a new one, so it is copied on
# every start. BTCPay reads the file again for each call.
BTCPAY_LND_DIR=/mnt/hdd/mynode/btcpayserver/lnd
BTCPAY_MACAROON_DIR=$BTCPAY_LND_DIR/data/chain/bitcoin/mainnet
mkdir -p $BTCPAY_MACAROON_DIR
chown -R root:root $BTCPAY_LND_DIR
chmod 700 $BTCPAY_LND_DIR
# Older versions kept copies of LND's own macaroons here
rm -f "$BTCPAY_MACAROON_DIR/readonly.macaroon" "$BTCPAY_MACAROON_DIR/invoice.macaroon"
if ! install -m 600 -o root -g root "$APP_CREDENTIALS_DIR/btcpayserver/lnd.macaroon" "$BTCPAY_MACAROON_DIR/admin.macaroon.tmp"; then
    rm -f "$BTCPAY_MACAROON_DIR/admin.macaroon" "$BTCPAY_MACAROON_DIR/admin.macaroon.tmp"
    echo "ERROR: BTCPay Server has no LND macaroon"
    exit 1
fi
mv -f "$BTCPAY_MACAROON_DIR/admin.macaroon.tmp" "$BTCPAY_MACAROON_DIR/admin.macaroon"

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

# Compose files generated before these mounts changed still list the old ones, and the LND
# entries of BTCPay's Services page that lnd.custom.yml no longer has. A new BTCPay version is
# generated from the updated fragments.
GENERATED_COMPOSE=/mnt/hdd/mynode/btcpayserver/btcpayserver-docker/Generated/docker-compose.generated.yml
if [ -f "$GENERATED_COMPOSE" ]; then
    sed -i -e '\#^[[:space:]]*-[[:space:]]*"\?/mnt/hdd/mynode/bitcoin:/root/\.bitcoin"\?[[:space:]]*$#d' \
           -e 's#"\?/mnt/hdd/mynode/lnd:/etc/lnd_bitcoin"\?[[:space:]]*$#"/mnt/hdd/mynode/btcpayserver/lnd:/etc/lnd_bitcoin:ro"#' \
           -e '/^[[:space:]]*BTCPAY_BTCEXTERNALLNDGRPC:/d' \
           -e '/^[[:space:]]*BTCPAY_BTCEXTERNALLNDREST:/d' \
           -e '/^[[:space:]]*BTCPAY_BTCEXTERNALLNDSEEDBACKUP:/d' \
           "$GENERATED_COMPOSE"
fi

# BTCPay's database gets a new password on every start. It is in .env for BTCPay and NBXplorer, and
# is set in the database here, before those two start. Postgres itself takes local commands in its
# container without one.
set_btcpay_database_password() {
    local password
    set +x
    password=$(openssl rand -hex 24) || return 1
    chmod 600 "$BTCPAY_ENV_FILE"
    sed -i '/^MYNODE_DATABASE_PASSWORD=/d' "$BTCPAY_ENV_FILE"
    echo "MYNODE_DATABASE_PASSWORD=$password" >> "$BTCPAY_ENV_FILE"
    . /etc/profile.d/btcpay-env.sh
    set -x
    sed -i 's/\(User ID=postgres;Host=postgres;Port=5432;\)\(Password=[^;]*;\)\{0,1\}/\1Password=${MYNODE_DATABASE_PASSWORD};/' "$GENERATED_COMPOSE"

    cd "$(dirname "$BTCPAY_ENV_FILE")" || return 1
    docker-compose -f "$GENERATED_COMPOSE" up -d postgres || return 1
    # A new database is made without the network, so wait for that
    local ready=0
    for _ in $(seq 1 150); do
        if docker-compose -f "$GENERATED_COMPOSE" exec -T postgres pg_isready -q -h 127.0.0.1 -U postgres; then
            ready=1
            break
        fi
        sleep 2
    done
    [ "$ready" = "1" ] || return 1

    set +x
    echo "ALTER ROLE postgres PASSWORD '$password';" | \
        docker-compose -f "$GENERATED_COMPOSE" exec -T postgres psql -q -v ON_ERROR_STOP=1 -U postgres || return 1
    set -x

    # Use the password for connections over the network, and see that every rule for them does
    docker-compose -f "$GENERATED_COMPOSE" exec -T -u postgres postgres sh -c \
        'sed -i -E "/^[[:space:]]*host/ { /127\.0\.0\.1|::1/! s/trust[[:space:]]*$/scram-sha-256/ }" "$PGDATA/pg_hba.conf"' || return 1
    local open_rules
    open_rules=$(echo "SELECT pg_reload_conf() \gset
        SELECT count(*) FROM pg_hba_file_rules WHERE type LIKE 'host%' AND auth_method = 'trust'
        AND address NOT IN ('127.0.0.1', '::1');" | \
        docker-compose -f "$GENERATED_COMPOSE" exec -T postgres psql -q -t -A -v ON_ERROR_STOP=1 -U postgres) || return 1
    [ "$open_rules" = "0" ]
}
if [ -f "$BTCPAY_ENV_FILE" ] && [ -f "$GENERATED_COMPOSE" ]; then
    if ! set_btcpay_database_password; then
        echo "ERROR: The password of BTCPay's database could not be set"
        exit 1
    fi
fi
