#!/bin/bash

source /usr/share/mynode/mynode_config.sh
source /usr/share/mynode/mynode_app_versions.sh

set -x

BTCPAY_DIR=/mnt/hdd/mynode/btcpayserver
BTCPAY_ENV_FILE=$BTCPAY_DIR/.env
mkdir -p $BTCPAY_DIR

# nginx opens BTCPay once post_btcpayserver.sh removes this
touch /run/mynode/btcpayserver_setup || exit 1

btcpay_compose() {
    docker-compose --project-directory $BTCPAY_DIR -f /usr/share/btcpayserver/docker-compose.yml "$@"
}

# BTCPay and NBXplorer run as this user in their containers
BTCPAY_UID=$(id -u btcpayserver) && BTCPAY_GID=$(id -g btcpayserver)
if [ -z "$BTCPAY_UID" ] || [ -z "$BTCPAY_GID" ]; then
    echo "ERROR: The btcpayserver user is missing. Restarting the device makes it."
    exit 1
fi

# BTCPay has its own LND macaroon, for the permissions in lnd_permissions of its app JSON. It
# reads it from a folder of its own (mounted at /etc/lnd_bitcoin), where it is named
# admin.macaroon, whatever the name says. Every start makes a new one, so it is copied on
# every start. BTCPay reads the file again for each call.
BTCPAY_LND_DIR=$BTCPAY_DIR/lnd
BTCPAY_MACAROON_DIR=$BTCPAY_LND_DIR/data/chain/bitcoin/mainnet
mkdir -p $BTCPAY_MACAROON_DIR
chown -R root:btcpayserver $BTCPAY_LND_DIR
chmod 750 $BTCPAY_LND_DIR
# Older versions kept copies of LND's own macaroons here
rm -f "$BTCPAY_MACAROON_DIR/readonly.macaroon" "$BTCPAY_MACAROON_DIR/invoice.macaroon"
if ! install -m 640 -o root -g btcpayserver "$APP_CREDENTIALS_DIR/btcpayserver/lnd.macaroon" "$BTCPAY_MACAROON_DIR/admin.macaroon.tmp"; then
    rm -f "$BTCPAY_MACAROON_DIR/admin.macaroon" "$BTCPAY_MACAROON_DIR/admin.macaroon.tmp"
    echo "ERROR: BTCPay Server has no LND macaroon"
    exit 1
fi
mv -f "$BTCPAY_MACAROON_DIR/admin.macaroon.tmp" "$BTCPAY_MACAROON_DIR/admin.macaroon"

# LND makes its own certificate, which BTCPay accepts by this fingerprint
LND_CERT_THUMBPRINT=$(openssl x509 -in /mnt/hdd/mynode/lnd/tls.cert -noout -fingerprint -sha256 | cut -d= -f2 | tr -d ':')

# Write the values that docker-compose.yml fills in. BTCPay Server has its own Bitcoin login, for
# the methods in bitcoin_rpc_methods of its app JSON. Its database gets a new password on every
# start, which is set in the database below.
set +x
BITCOIN_RPC_PASSWORD=$(head -n 1 $APP_CREDENTIALS_DIR/btcpayserver/bitcoin_rpc_password) || exit 1
DATABASE_PASSWORD=$(openssl rand -hex 24) || exit 1
rm -f $BTCPAY_ENV_FILE.tmp
install -m 600 -o root -g root /dev/null $BTCPAY_ENV_FILE.tmp || exit 1
cat > $BTCPAY_ENV_FILE.tmp << ENV_FILE
BTCPAY_IMAGE=$(get_app_docker_image btcpayserver/btcpayserver "$BTCPAYSERVER_VERSION" "$BTCPAYSERVER_DIGEST")
NBXPLORER_IMAGE=$(get_app_docker_image nicolasdorier/nbxplorer "$NBXPLORER_VERSION" "$NBXPLORER_DIGEST")
POSTGRES_IMAGE=$(get_app_docker_image btcpayserver/postgres "$BTCPAYSERVER_POSTGRES_VERSION" "$BTCPAYSERVER_POSTGRES_DIGEST")
BTCPAY_USER=$BTCPAY_UID:$BTCPAY_GID
BTCPAY_TMPFS_OPTIONS=uid=$BTCPAY_UID,gid=$BTCPAY_GID,mode=0700
LND_CERT_THUMBPRINT=$LND_CERT_THUMBPRINT
BITCOIN_RPC_PASSWORD=$BITCOIN_RPC_PASSWORD
MYNODE_DATABASE_PASSWORD=$DATABASE_PASSWORD
ENV_FILE
mv -f $BTCPAY_ENV_FILE.tmp $BTCPAY_ENV_FILE || exit 1
set -x

# A network without the bridge name in docker-compose.yml is made again, with the containers on it.
# Compose alone would put the database back on it without its name. The volumes stay.
BTCPAY_BRIDGE=$(docker network inspect -f '{{index .Options "com.docker.network.bridge.name"}}' generated_default 2> /dev/null)
if [ "$BTCPAY_BRIDGE" != "mn-btcpayserver" ]; then
    btcpay_compose down --remove-orphans -t 180 || exit 1
fi

# Make the volumes and the containers, without starting them. Containers with other settings, like
# those of an older version that Docker started by itself, are stopped and replaced here.
if ! btcpay_compose up --no-start --remove-orphans -t 180; then
    echo "ERROR: BTCPay's containers could not be made"
    exit 1
fi

# The volumes of BTCPay and NBXplorer belong to their user. A new volume is root's, and so are the
# files of older versions, whose containers ran as root.
for VOLUME in btcpay_datadir btcpay_pluginsdir nbxplorer_datadir; do
    FOLDER=$(docker volume inspect -f '{{.Mountpoint}}' generated_$VOLUME)
    if [ ! -d "$FOLDER" ]; then
        echo "ERROR: The volume generated_$VOLUME is missing"
        exit 1
    fi
    if [ -n "$(find "$FOLDER" \( ! -uid $BTCPAY_UID -o ! -gid $BTCPAY_GID \) -print -quit)" ]; then
        btcpay_compose stop -t 180 btcpayserver nbxplorer || exit 1
        chown -Rh $BTCPAY_UID:$BTCPAY_GID "$FOLDER" || exit 1
    fi
done

# Set the new password in the database, before BTCPay and NBXplorer start. Postgres itself takes
# local commands in its container without one.
set_btcpay_database_password() {
    btcpay_compose up -d -t 180 postgres || return 1
    # A new database is made without the network, so wait for that
    local ready=0
    for _ in $(seq 1 150); do
        if btcpay_compose exec -T postgres pg_isready -q -h 127.0.0.1 -U postgres; then
            ready=1
            break
        fi
        sleep 2
    done
    [ "$ready" = "1" ] || return 1

    set +x
    echo "ALTER ROLE postgres PASSWORD '$DATABASE_PASSWORD';" | \
        btcpay_compose exec -T postgres psql -q -v ON_ERROR_STOP=1 -U postgres || return 1
    set -x

    # Use the password for connections over the network, and see that every rule for them does
    btcpay_compose exec -T -u postgres postgres sh -c \
        'sed -i -E "/^[[:space:]]*host/ { /127\.0\.0\.1|::1/! s/trust[[:space:]]*$/scram-sha-256/ }" "$PGDATA/pg_hba.conf"' || return 1
    local open_rules
    open_rules=$(echo "SELECT pg_reload_conf() \gset
        SELECT count(*) FROM pg_hba_file_rules WHERE type LIKE 'host%' AND auth_method = 'trust'
        AND address NOT IN ('127.0.0.1', '::1');" | \
        btcpay_compose exec -T postgres psql -q -t -A -v ON_ERROR_STOP=1 -U postgres) || return 1
    [ "$open_rules" = "0" ]
}
if ! set_btcpay_database_password; then
    echo "ERROR: The password of BTCPay's database could not be set"
    exit 1
fi
