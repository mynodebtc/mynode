#!/bin/bash

set -x
#set -e

source /usr/share/mynode/mynode_config.sh
source /usr/share/mynode/mynode_app_versions.sh
source /usr/share/mynode/mynode_functions.sh

# Make sure we have an app argument
if [ "$#" -ne 1 ]; then
    echo "Usage: mynode_uninstall_app.sh <app_name>"
    exit 1
fi
APP="$1"


# Delete the app's version file and install file
rm -f /home/bitcoin/.mynode/${APP}_version || true
rm -f /mnt/hdd/mynode/settings/${APP}_version || true
rm -f /home/bitcoin/.mynode/install_${APP} || true
rm -f /mnt/hdd/mynode/settings/install_${APP} || true
sync

# Remove a leftover container named after the app, which blocks image removal
docker rm -f "$APP" 2>/dev/null || true

# Custom uninstall steps
if [ "$APP" = "btcpayserver" ]; then
    # Stop and clean images
    /usr/local/bin/btcpay-down.sh
    #/usr/local/bin/btcpay-clean.sh # This removes WAY too much!
    remove_docker_images_by_name 'btcpayserver/btcpayserver'
    remove_docker_images_by_name 'nicolasdorier/nbxplorer'
    remove_docker_images_by_name 'btcpayserver/postgres'

    # Remove files and data
    source /etc/profile.d/btcpay-env.sh
    cd "$(dirname "$BTCPAY_ENV_FILE")"
    docker-compose -f $BTCPAY_DOCKER_COMPOSE down -v # Remove volumes (uninstall only, not reinstall)
    cd ~
    rm -f /etc/profile.d/btcpay-env.sh
    rm -rf /usr/local/bin/btcpay-*
    rm -rf /usr/local/bin/changedomain.sh

    # Finally remove main folder
    rm -rf /mnt/hdd/mynode/btcpayserver
elif [ "$APP" = "dojo" ]; then
    rm -f /mnt/hdd/mynode/settings/dojo_url
    rm -f /mnt/hdd/mynode/settings/mynode_dojo_install
    cd /mnt/hdd/mynode/dojo/docker/my-dojo/

    # Stop and uninstall
    ./dojo.sh uninstall --auto
    ./dojo.sh clean

    # Reset config files
    cd ~
    rm -rf /opt/download/dojo
    rm -rf /mnt/hdd/mynode/dojo
elif [ "$APP" = "joininbox" ]; then
    systemctl disable --now joinmarket-api ob-watcher || true
    rm -f /home/bitcoin/.mynode/joininbox_patch_revision
    rm -rf /home/joinmarket/*
    rm -rf /home/joinmarket/joininbox-*
    rm -rf /home/joinmarket/.cache
elif [ "$APP" = "mempool" ]; then
    rm -rf /mnt/hdd/mynode/mempool/data
    rm -rf /mnt/hdd/mynode/mempool/mysql
elif [ "$APP" = "lilywallet" ]; then
    # It no longer runs, so only an old container and image are left. The wallet file in
    # /mnt/hdd/mynode/lilywallet is kept.
    CONTAINERS=$(docker ps -a -q --filter label=com.docker.compose.project=lilywallet)
    if [ -n "$CONTAINERS" ]; then
        docker rm -f $CONTAINERS
    fi
    remove_docker_images_by_name "^lilywallet[_-]lily-wallet:"
else
    echo "No custom uninstall steps"
fi

# Attempt dynamic app uninstall
mynode-manage-apps uninstall "$APP"

# Remove app folder
rm -rf /opt/mynode/${APP}

chown -R admin:admin /home/admin/upgrade_logs
sync