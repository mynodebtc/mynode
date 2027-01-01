#!/bin/bash

source /usr/share/mynode/mynode_device_info.sh
source /usr/share/mynode/mynode_app_versions.sh

set -x
set -e

echo "==================== INSTALLING APP ===================="

# The current directory is the app install folder. Balance of Satoshis has no download: npm
# installs it into this folder, which its container gets read-only (see docker in bos.json). Newer
# versions need NodeJS 22+, so devices that stay on NodeJS 18 get an older one (see
# version_overrides in bos.json).
npm install -g --prefix "$(pwd)" balanceofsatoshis@$VERSION
rm -rf .npm .cache

echo "================== DONE INSTALLING APP ================="
