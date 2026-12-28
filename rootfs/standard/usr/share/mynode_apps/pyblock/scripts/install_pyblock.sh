#!/bin/bash

source /usr/share/mynode/mynode_device_info.sh
source /usr/share/mynode/mynode_app_versions.sh

set -x
set -e

echo "==================== INSTALLING APP ===================="

# The current directory is the app install folder and the app tarball from GitHub
# has already been downloaded and extracted. Any additional env variables specified
# in the JSON file are also present.

# The Peers Monitor page closes when Bitcoin leaves out a field, such as startingheight in newer versions
sed -i -E "s/peer\['([a-z]+)'\]/peer.get('\1')/g" pybitblock/peers_monitor.py

# MyNode builds the Docker image from this folder next ("docker" in pyblock.json): PyBlock on
# Python's own image, with the packages pinned in app_data/requirements.lock and the programs its
# menus use. IMAGE_DIGEST ("<tag> <digest>") is set from install_env_vars in pyblock.json.
cat << EOF2 > Dockerfile
FROM python:${IMAGE_DIGEST%% *}@${IMAGE_DIGEST##* }

RUN apt-get update && \\
    apt-get install -y --no-install-recommends ca-certificates curl git gnupg hexyl jq procps unzip wget xxd && \\
    rm -rf /var/lib/apt/lists/*
COPY app_data/requirements.lock /app/requirements.lock
RUN pip install --no-cache-dir --require-hashes --only-binary :all: --no-binary embit -r /app/requirements.lock
COPY pybitblock /app/pybitblock
COPY app_data/start_pyblock.sh /app/start_pyblock.sh
RUN chmod -R a+rX /app
CMD ["sh", "/app/start_pyblock.sh"]
EOF2

echo "================== DONE INSTALLING APP ================="
