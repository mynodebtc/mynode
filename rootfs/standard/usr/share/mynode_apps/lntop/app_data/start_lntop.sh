#!/bin/bash

# Starts lntop, inside its container. The user can change its settings, and choose columns there.
CONFIG=~/.lntop/config.toml
mkdir -p ~/.lntop
if [ ! -s $CONFIG ]; then
    cat > $CONFIG << END
# For the columns you can choose, see https://github.com/edouardparis/lntop
[logger]
type = "production"
dest = ""

[network]
name = "lnd"
type = "lnd"
address = "//127.0.0.1:10009"
cert = ""
macaroon = ""
macaroon_timeout = 60
max_msg_recv_size = 52428800
conn_timeout = 1000000
pool_capacity = 4
END
fi
# lntop needs this part, which settings from older versions do not have
if ! grep -q '^\[views\.fwdinghist' $CONFIG; then
    cat >> $CONFIG << END

# The forwarding history: how far back, and how many
[views.fwdinghist.options]
START_TIME = { start_time = "-12h" }
MAX_NUM_EVENTS = { max_num_events = "333" }
END
fi
# This device's LND, for new settings and those from before lntop ran in a container
if grep -qE '^address *= *"//(127\.0\.0\.1|localhost):10009"' $CONFIG; then
    sed -i -E -e 's#^dest *=.*#dest = "/mnt/hdd/mynode/lntop/.lntop/lntop.log"#' \
        -e 's#^address *=.*#address = "//host.docker.internal:10009"#' \
        -e 's#^cert *=.*#cert = "/mnt/hdd/mynode/lnd/tls.cert"#' \
        -e 's#^macaroon *=.*#macaroon = "/var/lib/mynode/app_credentials/lntop/lnd.macaroon"#' $CONFIG
fi

exec /opt/mynode/lntop/bin/lntop --config $CONFIG "$@"
