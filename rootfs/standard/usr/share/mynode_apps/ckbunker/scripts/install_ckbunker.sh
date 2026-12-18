#!/bin/bash

source /usr/share/mynode/mynode_device_info.sh
source /usr/share/mynode/mynode_app_versions.sh

set -x
set -e

echo "==================== INSTALLING APP ===================="

# The current directory is the app install folder and the app tarball from GitHub
# has already been downloaded and extracted. Any additional env variables specified
# in the JSON file are also present.

# Make venv on the Python for apps (64-bit only). app_data/requirements.lock pins CKBunker's
# requirements with hashes. Compat mode puts the project folder on the path, since setup.py
# lists no modules.
mynode-uv venv --python $APP_PYTHON_MINOR_VERSION env
mynode-uv pip install --require-hashes --python env/bin/python -r app_data/requirements.lock
mynode-uv pip install --no-deps --python env/bin/python -C editable_mode=compat -e .

echo "================== DONE INSTALLING APP ================="
