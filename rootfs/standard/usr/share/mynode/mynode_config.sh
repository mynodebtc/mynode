#!/bin/bash

source /usr/share/mynode/mynode_device_info.sh

# Set all default / standard bash config settings
MYNODE_DIR=/mnt/hdd/mynode
# Runtime state (status, flags, caches). systemd-tmpfiles makes the folder at boot; it is made here
# too for scripts that run from a newly installed rootfs before the next reboot.
MYNODE_RUN_DIR=/run/mynode
[ -d $MYNODE_RUN_DIR ] || mkdir -p -m 0755 $MYNODE_RUN_DIR 2>/dev/null || true
MYNODE_STATUS_FILE=$MYNODE_RUN_DIR/.mynode_status
DEVICE_ARCHITECTURE_FILE="/mnt/hdd/mynode/settings/.device_arch"
VPN_BACKUP_DIR=/mnt/hdd/mynode/vpn
LATEST_VERSION_URL="https://www.mynodebtc.com/device_api/get_latest_version.php?type=${DEVICE_TYPE}"
LATEST_BETA_VERSION_URL="https://www.mynodebtc.com/device_api/get_latest_version.php?type=${DEVICE_TYPE}&beta=1"
UPGRADE_ERROR_FILE="/mnt/hdd/mynode/settings/upgrade_error"
UPGRADE_INCOMPLETE_FILE="$MYNODE_RUN_DIR/upgrade_incomplete"
UPGRADE_FAILED_STEP_FILE="/mnt/hdd/mynode/settings/upgrade_failed_step"
LND_BACKUP_FOLDER="/home/bitcoin/lnd_backup/"
LND_TLS_CERT_FILE="/mnt/hdd/mynode/lnd/tls.cert"
LND_WALLET_FILE="/mnt/hdd/mynode/lnd/data/chain/bitcoin/mainnet/wallet.db"
LND_CHANNEL_FILE="/mnt/hdd/mynode/lnd/data/chain/bitcoin/mainnet/channel.backup"
LND_CHANNEL_FILE_BACKUP="/home/bitcoin/lnd_backup/channel.backup"
LND_ADMIN_MACAROON_FILE="/mnt/hdd/mynode/lnd/data/chain/bitcoin/mainnet/admin.macaroon"
PRODUCT_KEY_FILE="/home/bitcoin/.mynode/.product_key"
IS_TESTNET_ENABLED_FILE="/mnt/hdd/mynode/settings/.testnet_enabled"
# Credentials MyNode makes for apps (mynode_app_credentials.sh)
APP_CREDENTIALS_DIR="/var/lib/mynode/app_credentials"
# Reads the settings in set_private_settings_owner (mynode_functions.sh). Only the lnd user is in
# it. utilities.py has this name too.
MYNODE_PRIVATE_GROUP="mynode_private"

if [ -f $IS_TESTNET_ENABLED_FILE ]; then
    LND_WALLET_FILE="/mnt/hdd/mynode/lnd/data/chain/bitcoin/testnet/wallet.db"
    LND_CHANNEL_FILE="/mnt/hdd/mynode/lnd/data/chain/bitcoin/testnet/channel.backup"
    LND_CHANNEL_FILE_BACKUP="/home/bitcoin/lnd_backup/channel_testnet.backup"
    LND_ADMIN_MACAROON_FILE="/mnt/hdd/mynode/lnd/data/chain/bitcoin/testnet/admin.macaroon"
fi

BITCOIN_SYNCED_FILE="/mnt/hdd/mynode/.mynode_bitcoin_synced"
BITCOIN_SYNCED_AT_LEAST_ONCE="/mnt/hdd/mynode/.mynode_bitcoin_synced_at_least_once"

# Keep the product key out of traced logs
case $- in *x*) MYNODE_CONFIG_XTRACE=1 ;; *) MYNODE_CONFIG_XTRACE=0 ;; esac
set +x
IS_PREMIUM=0
PRODUCT_KEY="not_found"
if [ -f $PRODUCT_KEY_FILE ]; then
    PRODUCT_KEY=$(cat $PRODUCT_KEY_FILE 2>/dev/null || echo "not_found")
    if [ ! -f /home/bitcoin/.mynode/.product_key_skipped ] && [ ! -f /mnt/hdd/mynode/settings/.product_key_skipped ]; then
        if [ ! -f /home/bitcoin/.mynode/.product_key_error ] && [ ! -f /mnt/hdd/mynode/settings/.product_key_error ]; then
            IS_PREMIUM=1
        fi
    fi
fi

UPGRADE_DOWNLOAD_URL="https://www.mynodebtc.com/device_api/download_latest_standard.php?type=${DEVICE_TYPE}&product_key=${PRODUCT_KEY}"
UPGRADE_DOWNLOAD_SIGNATURE_URL="https://www.mynodebtc.com/device_api/download_latest_standard.php?type=${DEVICE_TYPE}&product_key=${PRODUCT_KEY}&hash=1"
UPGRADE_BETA_DOWNLOAD_URL="https://www.mynodebtc.com/device_api/download_latest_standard.php?type=${DEVICE_TYPE}&product_key=${PRODUCT_KEY}&beta=1"
UPGRADE_BETA_DOWNLOAD_SIGNATURE_URL="https://www.mynodebtc.com/device_api/download_latest_standard.php?type=${DEVICE_TYPE}&product_key=${PRODUCT_KEY}&beta=1&hash=1"
if [ "$MYNODE_CONFIG_XTRACE" = "1" ]; then
    set -x
fi

# Update settings for other devices
if [ -f /usr/share/mynode/mynode_config_raspi.sh ]; then
    source /usr/share/mynode/mynode_config_raspi.sh
fi
if [ -f /usr/share/mynode/mynode_config_debian.sh ]; then
    source /usr/share/mynode/mynode_config_debian.sh
fi