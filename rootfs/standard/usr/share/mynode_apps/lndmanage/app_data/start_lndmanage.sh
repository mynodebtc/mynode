#!/bin/bash

# Starts lndmanage, inside its container. The user can change its settings.
CONFIG=~/.lndmanage/config.ini
if [ ! -s $CONFIG ]; then
    mkdir -p ~/.lndmanage
    cat /opt/mynode/lndmanage/env/lib/python3*/site-packages/lndmanage/templates/config_sample.ini > $CONFIG
fi
# This device's LND, for new settings and those from before lndmanage ran in a container
if grep -qE '^lnd_grpc_host *= *(IP|127\.0\.0\.1|localhost):10009' $CONFIG; then
    sed -i -E -e 's#^lnd_grpc_host *=.*#lnd_grpc_host = host.docker.internal:10009#' \
        -e 's#^tls_cert_file *=.*#tls_cert_file = /mnt/hdd/mynode/lnd/tls.cert#' \
        -e 's#^macaroon_file *=.*#macaroon_file = /var/lib/mynode/app_credentials/lndmanage/lnd.macaroon#' $CONFIG
fi

exec /opt/mynode/lndmanage/env/bin/lndmanage "$@"
