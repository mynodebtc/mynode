#!/bin/bash

source /usr/share/mynode/mynode_config.sh
source /usr/share/mynode/mynode_functions.sh

set -x
set -e

# Only RTL uses this folder
chmod 700 /mnt/hdd/mynode/rtl

# RTL looks for admin.macaroon and loop.macaroon in a folder. Both are its own (see
# mynode_app_credentials.sh), whatever the names say.
mkdir -p /opt/mynode/rtl/macaroons
ln -sfT $APP_CREDENTIALS_DIR/rtl/lnd.macaroon /opt/mynode/rtl/macaroons/admin.macaroon
ln -sfT $APP_CREDENTIALS_DIR/rtl/loop.macaroon /opt/mynode/rtl/macaroons/loop.macaroon

# RTL's own database was in the install folder, which its container cannot write to
if [ -d /opt/mynode/rtl/database ] && [ ! -e /mnt/hdd/mynode/rtl/database ]; then
    cp -r /opt/mynode/rtl/database /mnt/hdd/mynode/rtl/database
fi

RTL_CONFIG=/mnt/hdd/mynode/rtl/RTL-Config.json
# Hash of the last password MyNode set, so it can be told apart from one the user chose
SET_HASH_FILE=/mnt/hdd/mynode/rtl/.app_password_hash
APP_PASSWORD_FILE=/mnt/hdd/mynode/rtl/.app_password
# RTL's hash of "bolt", the password in MyNode's config template and the old MyNode default
BOLT_HASH="d0b3cba71f725563d316ea3516099328042095d10f4571be25c07f9ce31985a5"

# If config file on HDD does not exist, create it
if [ ! -f $RTL_CONFIG ]; then
    cp -f /usr/share/mynode_apps/rtl/app_data/RTL-Config.json $RTL_CONFIG
fi

# Force update of RTL config file (increment to force new update)
RTL_CONFIG_UPDATE_NUM=1
if [ ! -f /mnt/hdd/mynode/rtl/update_settings_$RTL_CONFIG_UPDATE_NUM ]; then
    cp -f /usr/share/mynode_apps/rtl/app_data/RTL-Config.json $RTL_CONFIG
    touch /mnt/hdd/mynode/rtl/update_settings_$RTL_CONFIG_UPDATE_NUM
fi

function set_generated_rtl_password() {
    RTL_PASSWORD=$(generate_app_password)
    export RTL_PASSWORD
    /usr/bin/mynode-python -I - <<'EOF'
import hashlib, os, re
path = "/mnt/hdd/mynode/rtl/RTL-Config.json"
digest = hashlib.sha256(os.environ["RTL_PASSWORD"].encode("utf-8")).hexdigest()
with open(path) as f:
    text = f.read()
text, count = re.subn(r'"multiPassHashed":.*', lambda m: '"multiPassHashed": "{}",'.format(digest), text)
if count == 0:
    raise SystemExit("multiPassHashed not found in " + path)
with open(path, "w") as f:
    f.write(text)
# Always a new file
hash_file = "/mnt/hdd/mynode/rtl/.app_password_hash"
if os.path.lexists(hash_file):
    os.remove(hash_file)
with open(hash_file, "x") as f:
    f.write(digest)
EOF
    save_app_default_password rtl "$RTL_PASSWORD"
    unset RTL_PASSWORD
}

set +x
CONFIG_HASH=$(sed -n 's/.*"multiPassHashed": *"\([^"]*\)".*/\1/p' $RTL_CONFIG)

# A password saved before the hash file existed was set by MyNode if it still matches the config
if [ ! -f $SET_HASH_FILE ] && has_app_password rtl && ! is_app_password_user_set rtl; then
    SAVED_HASH=$(printf '%s' "$(cat $APP_PASSWORD_FILE)" | sha256sum | cut -d' ' -f1)
    if [ "$SAVED_HASH" = "$CONFIG_HASH" ]; then
        rm -f $SET_HASH_FILE
        printf '%s' "$CONFIG_HASH" > $SET_HASH_FILE
    fi
fi

if [ -z "$CONFIG_HASH" ] || [ "$CONFIG_HASH" = "$BOLT_HASH" ]; then
    # Fresh config, or still using the old default password
    set_generated_rtl_password
elif [ -f $SET_HASH_FILE ] && [ "$(cat $SET_HASH_FILE)" = "$CONFIG_HASH" ]; then
    # MyNode's own password, so replace it if it was cleared by a reinstall or reset
    if ! has_app_password rtl; then
        set_generated_rtl_password
    fi
else
    # The user changed the password inside RTL (or before MyNode generated passwords)
    save_app_password_user_set rtl
fi
set -x

# Update for testnet
if [ -f /mnt/hdd/mynode/settings/.testnet_enabled ]; then
    sed -i "s/mainnet/testnet/g" /mnt/hdd/mynode/rtl/RTL-Config.json || true
else
    sed -i "s/testnet/mainnet/g" /mnt/hdd/mynode/rtl/RTL-Config.json || true
fi

# The container reaches LND and Loop at the device's address. Nodes the user added keep theirs.
sed -i -E \
    -e 's#("lnServerUrl": *"https://)(localhost|127\.0\.0\.1):10080#\1host.docker.internal:10080#' \
    -e 's#("swapServerUrl": *"https://)(localhost|127\.0\.0\.1):8081#\1host.docker.internal:8081#' \
    $RTL_CONFIG

# mynode_startup.sh moves the channel backups into the data folder and leaves a link. Until then RTL
# must not start a new folder there.
if [ -L /mnt/hdd/mynode/rtl_backup ] || [ ! -e /mnt/hdd/mynode/rtl_backup ]; then
    sed -i -E 's#("channelBackupPath": *)"/mnt/hdd/mynode/rtl_backup/?"#\1"/mnt/hdd/mynode/rtl/channel_backup/"#' $RTL_CONFIG
fi

# Older configs use the node's own macaroons, and show LND's config file
sed -i -E \
    -e 's#("macaroonPath": *)"(/home/bitcoin/\.lnd|/mnt/hdd/mynode/lnd)/data/chain/bitcoin/(mainnet|testnet)/?"#\1"/opt/mynode/rtl/macaroons"#' \
    -e 's#("swapMacaroonPath": *)"/mnt/hdd/mynode/loop/(mainnet|testnet)/?"#\1"/opt/mynode/rtl/macaroons"#' \
    -e 's#("configPath": *)"(/home/bitcoin/\.lnd|/mnt/hdd/mynode/lnd)/lnd\.conf"#\1""#' \
    $RTL_CONFIG

sync
sleep 3s
