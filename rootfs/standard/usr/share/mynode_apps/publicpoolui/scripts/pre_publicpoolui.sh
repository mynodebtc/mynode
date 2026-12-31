#!/bin/bash

# This will run prior to launching the application

# The installed pages show the public server at public-pool.io. nginx serves this copy of them, which
# has the pool on this device instead: the current local IP address for miners, and /api on the UI's
# own port, which nginx passes on to the pool, so it works over HTTP, HTTPS and Tor.
set -e

LOCAL_IP_ADDR=$(hostname -I | head -n 1 | cut -d' ' -f1)

cd /opt/mynode/publicpoolui
rm -rf www.new
cp -r dist/public-pool-ui www.new
rm -f www.new/*.gz www.new/*.br
sed -i "s|https://public-pool\.io:40557||g; s|public-pool\.io:21496|${LOCAL_IP_ADDR}:3333|g" www.new/main.*.js

if grep -q "public-pool\.io:" www.new/*.js || ! grep -qF "${LOCAL_IP_ADDR}:3333" www.new/main.*.js; then
    echo "The addresses in the pages of Public Pool UI could not be changed"
    exit 1
fi

rm -rf www
mv www.new www
