#!/bin/bash

source /usr/share/mynode/mynode_device_info.sh
source /usr/share/mynode/mynode_app_versions.sh
source /usr/share/mynode/mynode_functions.sh

set -x
set -e

echo "==================== INSTALLING APP ===================="

# MyNode builds the Docker image from this folder ("docker" in netdata.json): Netdata's own image
# with MyNode's settings, started without the image's root steps. IMAGE_DIGEST is set from
# install_env_vars in netdata.json.
if [ "$VERSION" = "${IMAGE_DIGEST%% *}" ]; then
    NETDATA_FROM="netdata/netdata@${IMAGE_DIGEST##* }"
elif is_custom_app_version netdata; then
    echo "Custom netdata version, building from netdata/netdata:$VERSION by tag"
    NETDATA_FROM="netdata/netdata:$VERSION"
else
    echo "ERROR: no image digest for netdata/netdata:$VERSION"
    exit 1
fi

cat << EOF2 > Dockerfile
FROM $NETDATA_FROM

COPY app_data/netdata.conf /etc/netdata/netdata.conf
COPY app_data/start_netdata.sh /start_netdata.sh
ENTRYPOINT []
CMD ["/bin/sh", "/start_netdata.sh"]
EOF2

echo "================== DONE INSTALLING APP ================="
