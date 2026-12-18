#!/bin/bash

source /usr/share/mynode/mynode_device_info.sh
source /usr/share/mynode/mynode_app_versions.sh

set -x
set -e

echo "==================== INSTALLING APP ===================="

# Balance of Satoshis has no download here. npm installs it for every user, so the script runs as
# root and bos is on the PATH of the admin user. Newer versions need NodeJS 22+, so devices that
# stay on NodeJS 18 get an older one (see version_overrides in bos.json).
export HOME=/root

# A reinstall starts clean. An upgrade keeps the old version until the new one is in.
if npm ls -g --depth=0 "balanceofsatoshis@$VERSION" > /dev/null 2>&1; then
    npm uninstall -g balanceofsatoshis
fi
npm install -g balanceofsatoshis@$VERSION

echo "================== DONE INSTALLING APP ================="
