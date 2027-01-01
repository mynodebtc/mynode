#!/bin/bash

# Run before nginx starts. nginx does not start, and neither does the web interface, when another
# program already uses one of its ports, such as the owner's own mining pool on the port of Public
# Pool. A port of an app that is in use is left out, until MyNode writes the file again at startup.

PORTS_FILE="/etc/nginx/mynode/mynode_app_tcp_ports.conf"

[ -f $PORTS_FILE ] || exit 0
for PORT in $(sed -n 's/^server { listen \([0-9]*\);.*/\1/p' $PORTS_FILE); do
    if [ -n "$(ss -Hltn "sport = :$PORT")" ]; then
        echo "Port $PORT is in use by another program: nginx does not serve it" >&2
        sed -i "/^server { listen $PORT;/d" $PORTS_FILE
    fi
done
