#!/bin/bash

source /usr/share/mynode/mynode_device_info.sh
source /usr/share/mynode/mynode_app_versions.sh

set -x
set -e

echo "==================== INSTALLING APP ===================="

# The current directory is the app install folder and the app tarball from GitHub
# has already been downloaded and extracted. Any additional env variables specified
# in the JSON file are also present.

# On ARM this builds a ZeroMQ version that Debian 13's own compiler (GCC 14) rejects
if [ "$IS_X86" != 1 ] && [ "$DEBIAN_VERSION" -ge 13 ]; then
    export CC=gcc-12 CXX=g++-12
fi

# Install node app
npm install
npm run build

echo "================== DONE INSTALLING APP ================="