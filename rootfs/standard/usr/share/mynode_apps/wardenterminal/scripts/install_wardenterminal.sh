#!/bin/bash

source /usr/share/mynode/mynode_device_info.sh
source /usr/share/mynode/mynode_app_versions.sh

set -x
set -e

echo "==================== INSTALLING APP ===================="

# The current directory is the app install folder and the app tarball from GitHub
# has already been downloaded and extracted. Any additional env variables specified
# in the JSON file are also present.

# Make venv (64-bit only, on the Python for apps). wardenterminal.lock pins the packages with hashes.
mynode-uv venv --python $APP_PYTHON_MINOR_VERSION env
mynode-uv pip install --require-hashes --python env/bin/python -r /usr/share/mynode/venvs/wardenterminal.lock

# An upgrade builds the venv again when the lock file is no longer the one recorded here
sha256sum < /usr/share/mynode/venvs/wardenterminal.lock | cut -d' ' -f1 > env/.mynode_lock_sha256

echo "================== DONE INSTALLING APP ================="
