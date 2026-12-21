#!/bin/bash

source /usr/share/mynode/mynode_device_info.sh
source /usr/share/mynode/mynode_app_versions.sh
source /usr/share/mynode/mynode_functions.sh

set -x
set -e

echo "==================== INSTALLING APP ===================="

# The current directory is the app install folder and the app tarball from GitHub
# has already been downloaded and extracted. Any additional env variables specified
# in the JSON file are also present.

# MyNode builds the Docker image from this folder ("docker" in jam.json): Jam's own image, with a
# larger nginx zone. IMAGE_DIGEST is set from install_env_vars in jam.json.
JAM_IMAGE=ghcr.io/joinmarket-webui/${DOCKER_IMAGE_NAME%%:*}
JAM_TAG=${DOCKER_IMAGE_NAME#*:}
if [ "$JAM_TAG" = "${IMAGE_DIGEST%% *}" ]; then
    JAM_FROM="$JAM_IMAGE@${IMAGE_DIGEST##* }"
elif is_custom_app_version jam; then
    echo "Custom jam version, building from $JAM_IMAGE:$JAM_TAG by tag"
    JAM_FROM="$JAM_IMAGE:$JAM_TAG"
else
    echo "ERROR: no image digest for $JAM_IMAGE:$JAM_TAG"
    exit 1
fi

cat << EOF2 > Dockerfile
FROM $JAM_FROM

RUN sed -i 's/zone upstreams 64K/zone upstreams 256K/g' /etc/nginx/conf.d/default.conf
RUN sed -i 's/zone upstreams 64K/zone upstreams 256K/g' /etc/nginx/templates/default.conf.template
EOF2

echo "================== DONE INSTALLING APP ================="
