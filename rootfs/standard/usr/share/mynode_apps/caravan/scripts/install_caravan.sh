#!/bin/bash

source /usr/share/mynode/mynode_device_info.sh
source /usr/share/mynode/mynode_app_versions.sh

set -x
set -e

echo "==================== INSTALLING APP ===================="

# The current directory is the app install folder and the app tarball from GitHub
# has already been downloaded and extracted. Any additional env variables specified
# in the JSON file are also present.

# Change path to / from /caravan
sed -i 's|/caravan/#|/#|' vite.config.js

# nginx serves the build from build/
npm install
npm run build

echo "================== DONE INSTALLING APP ================="
