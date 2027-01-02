#!/bin/bash

source /usr/share/mynode/mynode_config.sh
source /usr/share/mynode/mynode_functions.sh

set -x
set -e

# Only Thunderhub uses this folder
chmod 700 /mnt/hdd/mynode/thunderhub

# Thunderhub looks for admin.macaroon in a folder. It is its own (see mynode_app_credentials.sh),
# whatever the name says.
mkdir -p /opt/mynode/thunderhub/macaroons
ln -sfT $APP_CREDENTIALS_DIR/thunderhub/lnd.macaroon /opt/mynode/thunderhub/macaroons/admin.macaroon

# Thunderhub config
if [ ! -f /mnt/hdd/mynode/thunderhub/.env.local ]; then
    cp -f /usr/share/mynode_apps/thunderhub/app_data/thunderhub.env /mnt/hdd/mynode/thunderhub/.env.local
fi

THUB_CONFIG=/mnt/hdd/mynode/thunderhub/thub_config.yaml
if [ ! -f $THUB_CONFIG ]; then
    cp -f /usr/share/mynode_apps/thunderhub/app_data/thub_config.yaml $THUB_CONFIG
fi
THUNDERHUB_CONFIG_UPDATE_NUM=1
if [ ! -f /mnt/hdd/mynode/thunderhub/update_settings_$THUNDERHUB_CONFIG_UPDATE_NUM ]; then
    cp -f /usr/share/mynode_apps/thunderhub/app_data/thunderhub.env /mnt/hdd/mynode/thunderhub/.env.local
    cp -f /usr/share/mynode_apps/thunderhub/app_data/thub_config.yaml $THUB_CONFIG
    touch /mnt/hdd/mynode/thunderhub/update_settings_$THUNDERHUB_CONFIG_UPDATE_NUM
fi
if [ -f $THUB_CONFIG ]; then
    set +x
    # Work out whose master password is in the config: "default" (template or the old "bolt"
    # default), "mynode" (the last one MyNode set) or "user" (changed by the user)
    export APP_PASSWORD_USER_SET
    PASSWORD_OWNER=$(/usr/bin/mynode-python -I - <<'EOF'
import bcrypt, os, re
DIR = "/mnt/hdd/mynode/thunderhub/"
# Config value of the last password MyNode set
SET_HASH_FILE = DIR + ".app_password_hash"
PREFIX = "thunderhub-"

def read(path):
    try:
        with open(path) as f:
            return f.read().strip()
    except FileNotFoundError:
        return None

def master_password(path):
    # Thunderhub writes it unquoted when it saves the config itself (e.g. enabling 2FA)
    m = re.search(r"^masterPassword:\s*(?:'([^']*)'|\"([^\"]*)\"|([^\s#]+))", read(path) or "", re.MULTILINE)
    return (m.group(1) or m.group(2) or m.group(3) or "") if m else ""

def verifies(password, value):
    if not value.startswith(PREFIX):
        return False
    try:
        return bcrypt.checkpw(password.encode("utf-8"), value[len(PREFIX):].encode("utf-8"))
    except ValueError:
        return False

value = master_password(DIR + "thub_config.yaml")
if value in ["", master_password("/usr/share/mynode_apps/thunderhub/app_data/thub_config.yaml")] or verifies("bolt", value):
    print("default")
    raise SystemExit

set_value = read(SET_HASH_FILE)
saved = read(DIR + ".app_password")
# A password saved before the hash file existed was set by MyNode if it still matches the config
if set_value is None and saved and saved != os.environ["APP_PASSWORD_USER_SET"] and verifies(saved, value):
    # Always a new file
    if os.path.lexists(SET_HASH_FILE):
        os.remove(SET_HASH_FILE)
    with open(SET_HASH_FILE, "x") as f:
        f.write(value)
    set_value = value
print("mynode" if set_value == value else "user")
EOF
)
    if [ "$PASSWORD_OWNER" = "default" ] || { [ "$PASSWORD_OWNER" = "mynode" ] && ! has_app_password thunderhub; }; then
        # Fresh config or old default password, or MyNode's own password that was cleared by
        # a reinstall or reset
        THUNDERHUB_PASSWORD=$(generate_app_password)
        export THUNDERHUB_PASSWORD
        /usr/bin/mynode-python -I - <<'EOF'
import bcrypt, os, re
path = "/mnt/hdd/mynode/thunderhub/thub_config.yaml"
password_hash = bcrypt.hashpw(os.environ["THUNDERHUB_PASSWORD"].encode("utf-8"), bcrypt.gensalt()).decode("ascii")
master_password_value = "thunderhub-{}".format(password_hash)
with open(path) as f:
    text = f.read()
text, count = re.subn(r"^masterPassword:.*", "masterPassword: '{}'".format(master_password_value), text, flags=re.MULTILINE)
if count == 0:
    raise SystemExit("masterPassword not found in " + path)
with open(path, "w") as f:
    f.write(text)
# Always a new file
hash_file = "/mnt/hdd/mynode/thunderhub/.app_password_hash"
if os.path.lexists(hash_file):
    os.remove(hash_file)
with open(hash_file, "x") as f:
    f.write(master_password_value)
EOF
        save_app_default_password thunderhub "$THUNDERHUB_PASSWORD"
        unset THUNDERHUB_PASSWORD
    elif [ "$PASSWORD_OWNER" = "user" ]; then
        save_app_password_user_set thunderhub
    fi
    set -x

    if [ -f /mnt/hdd/mynode/settings/.testnet_enabled ]; then
        sed -i "s/mainnet/testnet/g" /mnt/hdd/mynode/thunderhub/thub_config.yaml || true
    else
        sed -i "s/testnet/mainnet/g" /mnt/hdd/mynode/thunderhub/thub_config.yaml || true
    fi

    # Older configs use the node's own macaroon
    sed -i -E \
        -e 's#(/home/bitcoin/\.lnd|/mnt/hdd/mynode/lnd)/data/chain/bitcoin/(mainnet|testnet)/admin\.macaroon#/opt/mynode/thunderhub/macaroons/admin.macaroon#' \
        -e 's#/home/bitcoin/\.lnd/tls\.cert#/mnt/hdd/mynode/lnd/tls.cert#' \
        $THUB_CONFIG

    # The container reaches LND at the device's address. Nodes the user added keep theirs.
    sed -i -E "s#^([ -]*serverUrl: *['\"]?)(localhost|127\.0\.0\.1):10009#\1host.docker.internal:10009#" $THUB_CONFIG
fi

sync
sleep 3s
