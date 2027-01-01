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

# The address phones connect to, for the container
TMP_FILE=$(mktemp $DATA/address.env.XXXXXX)
echo "PUBLIC_URL=$APP_PUBLIC_ADDRESS:53001" > $TMP_FILE
mv -fT $TMP_FILE $DATA/address.env

# The keys phones encrypt their token with were in the install folder
for KEY in transportTokenPublicKey.pem transportTokenPrivateKey.pem; do
    if [ -f $APP/creds/$KEY ] && [ ! -e $DATA/$KEY ]; then
        cp $APP/creds/$KEY $DATA/$KEY
    fi
done

# Without a container, the relay was changed to listen on 127.0.0.1 only
sed -i "s/server.listen(port, '127.0.0.1', (err) =>/server.listen(port, (err) =>/" $APP/dist/app.js
