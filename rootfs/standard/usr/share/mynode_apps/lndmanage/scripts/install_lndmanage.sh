#!/bin/bash

source /usr/share/mynode/mynode_device_info.sh
source /usr/share/mynode/mynode_app_versions.sh

set -x
set -e

echo "==================== INSTALLING APP ===================="

# The current directory is the app install folder. lndmanage has no download: it is installed from
# PyPI into a venv on the Python for apps (64-bit only), which its container gets read-only (see docker
# in lndmanage.json). lndmanage.lock pins it and its dependencies with hashes (latest_version in
# lndmanage.json must match lndmanage.in).
mynode-uv venv --python $APP_PYTHON_MINOR_VERSION env
mynode-uv pip install --require-hashes --python env/bin/python -r /usr/share/mynode/venvs/lndmanage.lock

# An upgrade builds the venv again when the lock file is no longer the one recorded here
sha256sum < /usr/share/mynode/venvs/lndmanage.lock | cut -d' ' -f1 > env/.mynode_lock_sha256

echo "================== DONE INSTALLING APP ================="
