#!/bin/bash

source /usr/share/mynode/mynode_device_info.sh
source /usr/share/mynode/mynode_app_versions.sh
source /usr/share/mynode/mynode_functions.sh

set -x
set -e

echo "==================== INSTALLING APP ===================="

# MyNode builds the Docker image from this folder ("docker" in lnbits.json): LNbits' own image,
# started without uv, with its settings in the data folder. IMAGE_DIGEST is set from
# install_env_vars in lnbits.json.
if [ "$VERSION" = "${IMAGE_DIGEST%% *}" ]; then
    LNBITS_FROM="lnbits/lnbits@${IMAGE_DIGEST##* }"
elif is_custom_app_version lnbits; then
    echo "Custom lnbits version, building from lnbits/lnbits:$VERSION by tag"
    LNBITS_FROM="lnbits/lnbits:$VERSION"
else
    echo "ERROR: no image digest for lnbits/lnbits:$VERSION"
    exit 1
fi

cat << EOF2 > Dockerfile
FROM $LNBITS_FROM

RUN ln -sf data/.env /app/.env && ln -sf /credentials/lnd.macaroon /app/admin.macaroon
ENV PATH="/app/.venv/bin:\$PATH"
CMD ["lnbits", "--port", "5000", "--host", "0.0.0.0", "--forwarded-allow-ips=*"]
EOF2

echo "================== DONE INSTALLING APP ================="
