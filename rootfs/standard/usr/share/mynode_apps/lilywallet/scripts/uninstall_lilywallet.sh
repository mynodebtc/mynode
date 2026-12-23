#!/bin/bash

source /usr/share/mynode/mynode_functions.sh

set -x

echo "==================== UNINSTALLING APP ===================="

# The wallet file in /mnt/hdd/mynode/lilywallet is kept
CONTAINERS=$(docker ps -a -q --filter label=com.docker.compose.project=lilywallet)
if [ -n "$CONTAINERS" ]; then
    docker rm -f $CONTAINERS
fi
remove_docker_images_by_name "^lilywallet[_-]lily-wallet:"

echo "================== DONE UNINSTALLING APP ================="
