#!/bin/bash

source /usr/share/mynode/mynode_device_info.sh
source /usr/share/mynode/mynode_app_versions.sh

set -x
set -e

echo "==================== INSTALLING APP ===================="

# The current directory is the app install folder and the app tarball from GitHub
# has already been downloaded and extracted. Any additional env variables specified
# in the JSON file are also present.

# Make venv (64-bit only, on the Python for apps). pyblock.lock pins the packages with hashes.
mynode-uv venv --python $APP_PYTHON_MINOR_VERSION env
mynode-uv pip install --require-hashes --config-file /usr/share/mynode/venvs/pyblock.uv.toml \
    --python env/bin/python -r /usr/share/mynode/venvs/pyblock.lock

# Copy default settings files
mkdir -p config
cp -f app_data/*.conf config/

echo "================== DONE INSTALLING APP ================="
