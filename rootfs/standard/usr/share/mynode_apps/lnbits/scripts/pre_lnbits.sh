#!/bin/bash

# This will run prior to launching the application, in two steps (see lnbits.service):
#   config   - before the setup copy of LNbits starts
#   password - while the setup copy runs, if LNbits has no saved password yet

source /usr/share/mynode/mynode_functions.sh

set -x

LNBITS_DIR=/mnt/hdd/mynode/lnbits
APP_DATA_DIR=/usr/share/mynode_apps/lnbits/app_data
# Written by "mynode-app-docker setup lnbits": the address of a copy of LNbits that publishes no
# port, started only while LNbits has no saved password
SETUP_ADDRESS_FILE=/run/mynode/lnbits_setup_address

function lnbits_config() {
    # Only LNbits uses this folder
    chmod 700 $LNBITS_DIR

    # Copy config file
    if [ ! -f $LNBITS_DIR/.env ]; then
        cp $APP_DATA_DIR/lnbits.env $LNBITS_DIR/.env
    fi

    # Force update of LNBits config file (increment to force new update)
    LNBITS_CONFIG_UPDATE_NUM=1
    if [ ! -f $LNBITS_DIR/update_config_$LNBITS_CONFIG_UPDATE_NUM ]; then
        cp -f $APP_DATA_DIR/lnbits.env $LNBITS_DIR/.env
        touch $LNBITS_DIR/update_config_$LNBITS_CONFIG_UPDATE_NUM
    fi

    # Make folder for persistent extensions
    mkdir -p $LNBITS_DIR/extensions

    # Update env file. The container path stays /app/admin.macaroon because LNbits also saves it
    # in its own settings, which take precedence over the env file.
    sed -i "s|^LND_REST_MACAROON=.*|LND_REST_MACAROON=\"/app/admin.macaroon\"|g" $LNBITS_DIR/.env

    # Env files made before v0.3.38 have no extensions path. LNbits then uses its own program folder,
    # which is read-only in the container, and does not start.
    if ! grep -qE '^[[:space:]]*(export[[:space:]]+)?LNBITS_EXTENSIONS_PATH[[:space:]]*=' $LNBITS_DIR/.env; then
        printf '\n# Define extensions path for docker persistent location\nLNBITS_EXTENSIONS_PATH="./data"\n' >> $LNBITS_DIR/.env
    fi
}

# Reads and sets the password in LNbits' database. Passwords go in on stdin.
function lnbits_password_tool() {
    /usr/bin/mynode-python $APP_DATA_DIR/lnbits_password.py "$1"
}

# Give the super user account a login before LNbits starts listening. Until the account has a
# password, LNbits sends every request to its first install page.
function lnbits_password() {
    if is_app_password_user_set lnbits; then
        # The user set their own password, so MyNode no longer manages it
        return 0
    fi

    if has_app_password lnbits; then
        # Stop showing the saved password on the app page once it stops working, which means the
        # user changed it in LNbits itself
        if [ -f $LNBITS_DIR/database.sqlite3 ]; then
            lnbits_password_tool check < $LNBITS_DIR/.app_password
            if [ $? -eq 3 ]; then
                save_app_password_user_set lnbits
            fi
        fi
        return 0
    fi

    set -e

    # LNbits answers once its database is up to date and the account is in it
    LNBITS_URL=$(cat $SETUP_ADDRESS_FILE)
    for _ in $(seq 1 180); do
        if curl -s -o /dev/null --max-time 5 $LNBITS_URL/; then
            break
        fi
        sleep 1
    done
    curl -s -o /dev/null --max-time 5 $LNBITS_URL/

    set +x
    LNBITS_PASSWORD=$(generate_app_password)
    # "mynode" once this sets the password, "user" if the user completed first install themselves
    PASSWORD_OWNER=$(printf '%s' "$LNBITS_PASSWORD" | lnbits_password_tool set)
    if [ "$PASSWORD_OWNER" = "mynode" ]; then
        save_app_default_password lnbits "$LNBITS_PASSWORD"
    else
        save_app_password_user_set lnbits
    fi
    unset LNBITS_PASSWORD
    set -x
}

case "$1" in
    config)   lnbits_config ;;
    password) lnbits_password ;;
    *)        echo "Usage: pre_lnbits.sh config|password"; exit 1 ;;
esac
