#!/bin/bash

source /usr/share/mynode/mynode_device_info.sh
source /usr/share/mynode/mynode_app_versions.sh
source /usr/share/mynode/mynode_functions.sh

set -x
set -e

echo "==================== INSTALLING APP ===================="

# The current directory is the app install folder and the app tarball from GitHub
# has already been downloaded and extracted. Any additional env variables specified
# in the JSON file are also present.

# Setup folders and config
mkdir -p /mnt/hdd/mynode/nostrrsrelay/data
if [ ! -f /mnt/hdd/mynode/nostrrsrelay/config.toml ]; then
    cp -f /usr/share/mynode_apps/nostrrsrelay/app_data/config.toml /mnt/hdd/mynode/nostrrsrelay/config.toml
fi

# The Dockerfile builds with the newest Rust, which this version does not compile with.
# RUST_IMAGE_DIGEST ("<tag> <digest>") is set from install_env_vars in nostrrsrelay.json
RUST_IMAGE="docker.io/library/rust:${RUST_IMAGE_DIGEST%% *}@${RUST_IMAGE_DIGEST##* }"
sed -i "s#^FROM docker.io/library/rust:1-bookworm as builder\$#FROM $RUST_IMAGE as builder#" Dockerfile
grep -q "^FROM $RUST_IMAGE as builder\$" Dockerfile

# Remove old containers
remove_docker_images_by_name 'nostrrsrelay'

# Build docker container
# The HOME=. is a hack to use the current folder since nostrrsrelay user doesn't have a home holder which causes failure
# A build cache that points at missing layers fails every build: clear it and retry
HOME=. docker build -t nostrrsrelay . || { HOME=. docker builder prune -af; HOME=. docker build -t nostrrsrelay .; }

echo "================== DONE INSTALLING APP ================="