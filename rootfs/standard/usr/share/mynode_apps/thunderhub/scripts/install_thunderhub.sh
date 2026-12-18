#!/bin/bash

source /usr/share/mynode/mynode_device_info.sh
source /usr/share/mynode/mynode_app_versions.sh

set -x
set -e

echo "==================== INSTALLING APP ===================="

# The current directory is the app install folder and the app tarball from GitHub
# has already been downloaded and extracted. Any additional env variables specified
# in the JSON file are also present.

# npm install --omit=dev can't be used (dev dependencies needed to build)
npm install
npm run build
npx --yes next telemetry disable || true

# The settings are kept with the data
ln -sfT /mnt/hdd/mynode/thunderhub/.env.local .env.local

echo "================== DONE INSTALLING APP ================="
