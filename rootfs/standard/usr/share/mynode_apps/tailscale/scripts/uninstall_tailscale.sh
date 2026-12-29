#!/bin/bash

source /usr/share/mynode/mynode_device_info.sh
source /usr/share/mynode/mynode_app_versions.sh

echo "==================== UNINSTALLING APP ===================="

# The app folder will be removed automatically after this script runs. You may not need to do anything here.

# Tailscale's own service is stopped when the app is off, and logging out needs it. It is stopped again
# after this script, when the app is disabled.
systemctl start tailscaled
timeout 60 /usr/bin/tailscale logout

echo "================== DONE UNINSTALLING APP ================="
