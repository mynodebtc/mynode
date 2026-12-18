#!/bin/bash

source /usr/share/mynode/mynode_device_info.sh
source /usr/share/mynode/mynode_app_versions.sh
source /usr/share/mynode/mynode_functions.sh

set -x
set -e

echo "==================== INSTALLING APP ===================="

# lndmanage has no download here. It is installed from /usr/share/mynode/venvs/lndmanage.lock, which
# pins it and its dependencies with hashes (latest_version in lndmanage.json must match
# lndmanage.in), into a venv only root can change. The admin user runs it from /usr/local/bin, so
# the script runs as root.
export HOME=/root

# Remove the copy installed in the web UI's Python before lndmanage had its own venv
/usr/local/bin/python3 -m pip uninstall -y lndmanage || true

build_root_venv lndmanage "import lndmanage"
ln -sfn /usr/local/lib/mynode/venv/lndmanage/bin/lndmanage /usr/local/bin/lndmanage

echo "================== DONE INSTALLING APP ================="
