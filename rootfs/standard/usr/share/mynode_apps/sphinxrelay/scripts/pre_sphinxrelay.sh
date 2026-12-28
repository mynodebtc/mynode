#!/bin/bash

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
