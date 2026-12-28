#!/bin/bash

# Runs as root, to read the Tor address. Sphinx Relay's own files are set up as its user.

source /usr/share/mynode/mynode_config.sh

set -x
set -e

# The address phones connect to (Tor address, or the local IP when Tor remote access is off)
PUBLIC_ADDR=$(hostname -I | head -n 1 | cut -d' ' -f1)
if [ ! -f /mnt/hdd/mynode/settings/tor_remote_access_disabled ] && [ ! -f /home/bitcoin/.mynode/tor_remote_access_disabled ] && [ -s /var/lib/tor/mynode_sphinx/hostname ]; then
    PUBLIC_ADDR=$(cat /var/lib/tor/mynode_sphinx/hostname)
fi
rm -f $MYNODE_RUN_DIR/sphinxrelay.env
if [ "$PUBLIC_ADDR" != "" ]; then
    echo "PUBLIC_URL=${PUBLIC_ADDR}:53001" > $MYNODE_RUN_DIR/sphinxrelay.env
fi

runuser -u sphinxrelay -- /bin/bash -s <<'USER_STEPS'
set -x
set -e

DATA=/mnt/hdd/mynode/sphinxrelay
APP=/opt/mynode/sphinxrelay

# Only Sphinx Relay uses these folders
chmod 700 $DATA $APP

# The connection string was kept here before. It is written again at every start.
rm -f $APP/connection_string.txt

# The settings are kept with the data
if [ ! -f $DATA/update_settings_1 ]; then
    cp -f /usr/share/mynode_apps/sphinxrelay/app_data/app.json $DATA/app.json
    cp -f /usr/share/mynode_apps/sphinxrelay/app_data/config.json $DATA/config.json
    touch $DATA/update_settings_1
fi
ln -sfT $DATA/app.json $APP/config/app.json
ln -sfT $DATA/config.json $APP/config/config.json

# Listen on 127.0.0.1 only; nginx serves 53001. The relay has no setting for this.
sed -i "s/server.listen(port, (err) =>/server.listen(port, '127.0.0.1', (err) =>/" $APP/dist/app.js
if ! grep -q "server.listen(port, '127.0.0.1'," $APP/dist/app.js; then
    echo "WARNING: Unable to limit Sphinx Relay to 127.0.0.1"
fi
USER_STEPS
