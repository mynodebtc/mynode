#!/bin/bash

source /usr/share/mynode/mynode_config.sh
source /usr/share/mynode/mynode_functions.sh

umask 077

# Make sure we have wallet pw
mkdir -p -m 755 /mnt/hdd/mynode/settings
if [ ! -f /mnt/hdd/mynode/settings/.lndpw ]; then
    < /dev/urandom tr -dc A-Za-z0-9 | head -c${1:-24} > /mnt/hdd/mynode/settings/.lndpw
fi
if [ ! -f /mnt/hdd/mynode/settings/.litpw ]; then
    < /dev/urandom tr -dc A-Za-z0-9 | head -c${1:-12} > /mnt/hdd/mynode/settings/.litpw
fi
set_private_settings_owner /mnt/hdd/mynode/settings

# LND makes admin.macaroon once and never updates it. One from before LND v0.12 cannot revoke
# macaroons, and the apps with a macaroon of their own do not start (see mynode_app_credentials.sh).
# Move it aside, and LND makes a new one when it starts. The old one stays valid for the wallets
# that use it. With no-macaroons, LND would not make a new one.
if [ -f "$LND_ADMIN_MACAROON_FILE" ] && \
   ! grep -qsiE "^[[:space:]]*no-macaroons[[:space:]]*=[[:space:]]*(true|1)" /mnt/hdd/mynode/settings/lnd_custom.conf /mnt/hdd/mynode/settings/lnd_extra_config.conf; then
    # Empty if the file could not be read, and then it is left alone
    PERMISSIONS=$(runuser -u lnd -- lncli --lnddir /mnt/hdd/mynode/lnd printmacaroon --macaroon_file "$LND_ADMIN_MACAROON_FILE" | jq -r '.permissions[]')
    if grep -qx "offchain:write" <<< "$PERMISSIONS" && ! grep -qx "macaroon:write" <<< "$PERMISSIONS"; then
        echo "LND's admin macaroon is from an old version of LND. LND makes a new one."
        runuser -u lnd -- mv -f "$LND_ADMIN_MACAROON_FILE" "$LND_ADMIN_MACAROON_FILE.old"
    fi
fi

exit 0