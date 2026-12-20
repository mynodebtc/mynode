#!/bin/bash

# Message
echo "Stopping MyNode services..."

# Mark we are shutting down
touch /run/mynode/shutting_down

# Stop installing Docker apps. An upgrade installs apps itself, and the rest is done after
# the restart.
date
systemctl stop docker_images

# Stop dynamic apps
date
mynode-manage-apps stop

# Stop additional services
date
systemctl stop glances netdata
date
systemctl stop btcpayserver lnbits
date
systemctl stop mempool  
date


if [ "$(systemctl is-active docker)" = "active" ] && [ -f /mnt/hdd/mynode/dojo/docker/my-dojo/dojo.sh ]; then
    /mnt/hdd/mynode/dojo/docker/my-dojo/dojo.sh stop || true
fi


# Stop core services
date
systemctl stop electrs loop pool lnd
date
killall bitcoind || true
systemctl stop bitcoin
date


# Sync filesystem
sync

echo "Done stopping services."