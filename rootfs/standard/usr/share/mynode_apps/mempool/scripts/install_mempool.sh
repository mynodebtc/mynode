#!/bin/bash

source /usr/share/mynode/mynode_device_info.sh
source /usr/share/mynode/mynode_app_versions.sh
source /usr/share/mynode/mynode_functions.sh

set -x
set -e

echo "==================== INSTALLING APP ===================="

# MyNode pulls the database image and builds the other two from the folders api and web ("docker"
# in mempool.json). API_IMAGE_DIGEST and WEB_IMAGE_DIGEST are set from install_env_vars there.
get_image() {
    local image="$1"
    local pin="$2"
    if [ "$VERSION" = "${pin%% *}" ]; then
        echo "$image@${pin##* }"
    elif is_custom_app_version mempool; then
        echo "Custom mempool version, building from $image:$VERSION by tag" >&2
        echo "$image:$VERSION"
    else
        echo "ERROR: no image digest for $image:$VERSION" >&2
        return 1
    fi
}
API_FROM=$(get_image mempool/backend "$API_IMAGE_DIGEST")
WEB_FROM=$(get_image mempool/frontend "$WEB_IMAGE_DIGEST")

mkdir -p api web
cp -f app_data/start_api.sh api/
cat << EOF2 > api/Dockerfile
FROM $API_FROM

COPY start_api.sh /backend/start_api.sh
CMD ["./wait-for-it.sh", "db:3306", "--timeout=720", "--strict", "--", "bash", "/backend/start_api.sh"]
EOF2

# The image's entry point writes its settings into the web files, so that is done here
cat << EOF2 > web/Dockerfile
FROM $WEB_FROM

ENV FRONTEND_HTTP_PORT=8080 BACKEND_MAINNET_HTTP_HOST=api
RUN /patch/entrypoint.sh true
ENTRYPOINT []
CMD ["nginx", "-g", "daemon off;"]
EOF2

# A new version starts with an empty database. Older versions of MyNode kept the version in .env.
cd /mnt/hdd/mynode/mempool
OLD_VERSION=""
if [ -f .version ]; then
    OLD_VERSION=$(cat .version)
elif [ -f .env ]; then
    OLD_VERSION=$(sed -n 's/^VERSION=//p' .env)
fi
if [ -n "$OLD_VERSION" ] && [ "$OLD_VERSION" != "$VERSION" ]; then
    rm -rf data mysql
fi
echo "$VERSION" > .version
rm -f .env docker-compose.yml

echo "================== DONE INSTALLING APP ================="
