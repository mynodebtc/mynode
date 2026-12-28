#!/bin/bash

echo "==================== UNINSTALLING APP ===================="

# MyNode removes the Docker images ("docker" in canary.json)

# The folder itself belongs to MyNode, so only what is in it is removed
find /mnt/hdd/mynode/canary -mindepth 1 -delete

echo "================== DONE UNINSTALLING APP ================="
