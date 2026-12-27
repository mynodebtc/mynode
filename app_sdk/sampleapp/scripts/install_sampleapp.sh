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

# TODO: Perform installation steps here

# Docker apps: MyNode gets the image once this script has run (see Docker Launcher in
# doc/applications.md). This script runs as the app's user, which cannot use Docker.

echo "================== DONE INSTALLING APP ================="
