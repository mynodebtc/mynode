#!/bin/bash

# Setup Initial LND Node Name
if [ ! -f /mnt/hdd/mynode/settings/.lndalias ]; then
    echo "mynodebtc.com [MyNode]" > /mnt/hdd/mynode/settings/.lndalias
fi

# LiT makes its self-signed TLS certificate only when there is none (valid about 14 months) and
# never renews it. Remove one expiring within 60 days, so LiT makes a new one when it starts.
LIT_TLS_CERT=/mnt/hdd/mynode/lit/tls.cert
if [ -f $LIT_TLS_CERT ] && ! openssl x509 -checkend 5184000 -noout -in $LIT_TLS_CERT > /dev/null 2>&1; then
    rm -f $LIT_TLS_CERT /mnt/hdd/mynode/lit/tls.key
fi

# Generate Lightning Terminal Config. It is put in place at the end.
NEW_LIT_CONF=$(mktemp -p /run/mynode)
if [ -f /mnt/hdd/mynode/settings/lit_custom.conf ]; then
    # Use Custom Config
    cp -f /mnt/hdd/mynode/settings/lit_custom.conf $NEW_LIT_CONF
else
    # Generate a default config
    cp -f /usr/share/mynode/lit.conf $NEW_LIT_CONF

    # Adjust Mainnet/Testnet
    if [ -f /mnt/hdd/mynode/settings/.testnet_enabled ]; then
        sed -i "s/mainnet/testnet/g" $NEW_LIT_CONF
    fi
fi

# LiT listens on 127.0.0.1 only, custom config or not; nginx serves it on 8443 behind the MyNode login
sed -i -e '/^[[:space:]]*httpslisten[[:space:]]*=/d' -e '/^[[:space:]]*insecure-httplisten[[:space:]]*=/d' $NEW_LIT_CONF
sed -i '1i httpslisten=127.0.0.1:8444' $NEW_LIT_CONF

# LiT's Taproot Assets daemon keeps its data on the data drive and an encrypted backup of the assets
# in one file. Have that file on the OS drive, next to LND's channel backup, unless a custom config
# has a place for it. LiT before v0.18 does not start with this setting.
TAPD_BACKUP_FILE=/home/bitcoin/lnd_backup/taproot_assets.backup
if [ -f /mnt/hdd/mynode/settings/.testnet_enabled ]; then
    TAPD_BACKUP_FILE=/home/bitcoin/lnd_backup/taproot_assets_testnet.backup
fi
if ! grep -q '^[[:space:]]*taproot-assets.backup.filepath[[:space:]]*=' $NEW_LIT_CONF && \
   /usr/bin/mynode_run_as_user.sh lnd litd --help 2>&1 | grep 'taproot-assets.backup.filepath' > /dev/null; then
    sed -i "1i taproot-assets.backup.filepath=$TAPD_BACKUP_FILE" $NEW_LIT_CONF
fi

# Faraday reads Bitcoin Core over RPC with LiT's own login (see mynode_app_credentials.sh), custom
# config or not. The password goes to sed on stdin with tracing off (startup sources this script),
# so it stays out of command lines and logs.
# (mynode_config.sh has the folder as APP_CREDENTIALS_DIR. It is not sourced here: startup
# sources this script and stops on any failed command.)
LIT_RPC_PASSWORD_FILE=${APP_CREDENTIALS_DIR:-/var/lib/mynode/app_credentials}/lit/bitcoin_rpc_password
sed -i 's/^faraday.bitcoin.user=.*/faraday.bitcoin.user=lit/' $NEW_LIT_CONF
case $- in *x*) LIT_CONFIG_XTRACE=1 ;; *) LIT_CONFIG_XTRACE=0 ;; esac
set +x
LIT_RPC_PASSWORD=$(head -n 1 $LIT_RPC_PASSWORD_FILE 2>/dev/null) || true
if [[ "$LIT_RPC_PASSWORD" =~ ^[A-Za-z0-9]+$ ]]; then
    printf 's/^faraday.bitcoin.password=.*/faraday.bitcoin.password=%s/\n' "$LIT_RPC_PASSWORD" | \
        sed -i -f - $NEW_LIT_CONF
fi
unset LIT_RPC_PASSWORD
if [ "$LIT_CONFIG_XTRACE" = "1" ]; then
    set -x
fi

/usr/bin/mynode_write_as_user.sh lnd 600 /mnt/hdd/mynode/lit/lit.conf < $NEW_LIT_CONF || true
rm -f $NEW_LIT_CONF
