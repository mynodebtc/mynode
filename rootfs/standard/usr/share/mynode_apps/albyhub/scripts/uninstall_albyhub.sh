#!/bin/bash

source /usr/share/mynode/mynode_device_info.sh
source /usr/share/mynode/mynode_app_versions.sh
source /usr/share/mynode/mynode_functions.sh

echo "==================== UNINSTALLING APP ===================="

# The app folder will be removed automatically after this script runs. You may not need to do anything here.

# MyNode removes the Docker image ("docker" in albyhub.json)

# no backup / restore implemented

echo "================== DONE UNINSTALLING APP ================="
