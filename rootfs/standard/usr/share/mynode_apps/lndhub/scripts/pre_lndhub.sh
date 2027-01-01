#!/bin/bash

source /usr/share/mynode/mynode_config.sh

set -e
umask 077

cd /opt/mynode/lndhub

# LNDHub reads these two from its folder. The macaroon is its own (see mynode_app_credentials.sh),
# whatever the name says.
ln -sfT /mnt/hdd/mynode/lnd/tls.cert tls.cert
ln -sfT $APP_CREDENTIALS_DIR/lndhub/lnd.macaroon admin.macaroon

# LNDHub makes this folder when it is missing, which its container cannot do
mkdir -p logs

# Accounts are in Redis, which runs in a container of its own and gets a new password at every start.
# The containers only read the two configs.
mkdir -p /mnt/hdd/mynode/lndhub/redis
PASSWORD=$(openssl rand -hex 24)
TMP_FILE=$(mktemp redis.conf.XXXXXX)
cat << CONFIG > "$TMP_FILE"
dir /data
save 300 1
requirepass $PASSWORD
CONFIG
mv -f "$TMP_FILE" redis.conf
# The password goes to sed on stdin, since command lines are visible to every user
TMP_FILE=$(mktemp config.js.XXXXXX)
sed -f - /usr/share/mynode_apps/lndhub/app_data/lndhub-config.js <<< "s/MYNODE_REDIS_PASSWORD/$PASSWORD/" > "$TMP_FILE"
mv -f "$TMP_FILE" config.js
unset PASSWORD
