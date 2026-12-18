#!/bin/bash

source /usr/share/mynode/mynode_config.sh

set -e
umask 077

cd /opt/mynode/lndhub

# LNDHub reads these two from its folder. The macaroon is its own (see mynode_app_credentials.sh),
# whatever the name says.
ln -sfT /mnt/hdd/mynode/lnd/tls.cert tls.cert
ln -sfT $APP_CREDENTIALS_DIR/lndhub/lnd.macaroon admin.macaroon

# Write the config with the Redis password (see mynode_redis_password.sh). The password goes to sed
# on stdin, since command lines are visible to every user.
TMP_FILE=$(mktemp config.js.XXXXXX)
sed 's|.*|s/MYNODE_REDIS_PASSWORD/&/|' $APP_CREDENTIALS_DIR/lndhub/redis_password | sed -f - /usr/share/mynode_apps/lndhub/app_data/lndhub-config.js > "$TMP_FILE"
mv -f "$TMP_FILE" config.js
