#!/bin/bash

source /usr/share/mynode/mynode_device_info.sh
source /usr/share/mynode/mynode_app_versions.sh

set -x
set -e

echo "==================== INSTALLING APP ===================="

# The current directory is the app install folder. Specter has no download: it is installed
# from PyPI into a venv on the Python for apps (64-bit only). app_data/requirements.lock pins
# it and all of its dependencies with hashes.
mynode-uv venv --python $APP_PYTHON_MINOR_VERSION env
mynode-uv pip install --require-hashes --python env/bin/python -r app_data/requirements.lock

# Apply the MyNode patch, which makes Specter ask Bitcoin Core 32+ for v0 PSBTs
SPECTER_PATCH=$(pwd)/app_data/specter-v2.3.0.patch
SPECTER_SITE_PACKAGES=$(env/bin/python -c "import sysconfig; print(sysconfig.get_paths()['purelib'])")
cd "$SPECTER_SITE_PACKAGES"
git apply --check "$SPECTER_PATCH"
git apply "$SPECTER_PATCH"

echo "================== DONE INSTALLING APP ================="
