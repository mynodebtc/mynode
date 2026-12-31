#!/bin/bash

# This will run prior to launching the application

source /usr/share/mynode/mynode_functions.sh

set -x

ALBYHUB_DIR=/mnt/hdd/mynode/albyhub
PENDING_PASSWORD_FILE=$ALBYHUB_DIR/.app_password_pending
# Written by the service's step before this one, "mynode-app-docker setup albyhub": the address of
# a copy of Alby Hub that publishes no port, started only while the hub has no saved password
SETUP_ADDRESS_FILE=/run/mynode/albyhub_setup_address

# Only Alby Hub uses this folder
chmod 700 $ALBYHUB_DIR

# Set up the hub with a generated unlock password, shown on the app page. Alby Hub counts as set
# up once it has started its node, so both steps run here, on the setup copy.
if has_app_password albyhub; then
    exit 0
fi

set -e

ALBYHUB_URL=$(cat $SETUP_ADDRESS_FILE)

function albyhub_info() {
    curl -sf --max-time 5 $ALBYHUB_URL/api/info | \
        /usr/bin/mynode-python -I -c 'import json, sys; v = json.load(sys.stdin).get(sys.argv[1]); print("" if v is None else str(v).lower())' "$1"
}

# Prints the HTTP status. 401 means the hub does not accept the password.
function albyhub_post_password() {
    printf '{"unlockPassword": "%s", "permission": "readonly"}' "$2" | \
        curl -s -o /dev/null -w '%{http_code}' --max-time 30 -H 'Content-Type: application/json' --data @- $ALBYHUB_URL$1
}

# Prints the HTTP status of trying the password. A hub whose node is not running answers
# /api/unlock with 400 whatever the password, so its node is started with it instead.
function albyhub_try_password() {
    if [ "$(albyhub_info running)" = "true" ]; then
        albyhub_post_password /api/unlock "$1"
    else
        albyhub_post_password /api/start "$1"
    fi
}

for _ in $(seq 1 60); do
    if curl -s -o /dev/null --max-time 5 $ALBYHUB_URL/api/info; then
        break
    fi
    sleep 1
done

set +x
if [ "$(albyhub_info setupCompleted)" = "true" ]; then
    if [ -s $PENDING_PASSWORD_FILE ]; then
        # An earlier run started the setup with this password. A hub that does not take it is not
        # started; Reset Data sets it up again.
        STATUS=$(albyhub_try_password "$(cat $PENDING_PASSWORD_FILE)")
        if [ "$STATUS" = "401" ]; then
            echo "Alby Hub was set up with a password MyNode did not set. Use Reset Data on the Alby Hub page to set it up again."
            exit 1
        elif [ "$STATUS" != "200" ] && [ "$STATUS" != "204" ]; then
            echo "Could not check Alby Hub's password (HTTP $STATUS), trying again at the next start"
            exit 1
        fi
        save_app_default_password albyhub "$(cat $PENDING_PASSWORD_FILE)"
    else
        # Set up by the user before MyNode set the password
        save_app_password_user_set albyhub
    fi
    rm -f $PENDING_PASSWORD_FILE
    exit 0
fi

# Kept until setup completes, so a retry sets up with the same password
if [ ! -s $PENDING_PASSWORD_FILE ]; then
    (umask 077; generate_app_password > $PENDING_PASSWORD_FILE)
fi
ALBYHUB_PASSWORD=$(cat $PENDING_PASSWORD_FILE)

[ "$(albyhub_post_password /api/setup "$ALBYHUB_PASSWORD")" = "204" ]
[ "$(albyhub_post_password /api/start "$ALBYHUB_PASSWORD")" = "200" ]

for _ in $(seq 1 60); do
    if [ "$(albyhub_info setupCompleted)" = "true" ]; then
        break
    fi
    STARTUP_ERROR=$(albyhub_info startupError || true)
    if [ -n "$STARTUP_ERROR" ]; then
        echo "Alby Hub failed to start: $STARTUP_ERROR"
        exit 1
    fi
    sleep 1
done

[ "$(albyhub_info setupCompleted)" = "true" ]
save_app_default_password albyhub "$ALBYHUB_PASSWORD"
rm -f $PENDING_PASSWORD_FILE
unset ALBYHUB_PASSWORD
set -x
