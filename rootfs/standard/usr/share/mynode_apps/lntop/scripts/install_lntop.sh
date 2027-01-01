#!/bin/bash

source /usr/share/mynode/mynode_device_info.sh
source /usr/share/mynode/mynode_app_versions.sh

set -x
set -e

echo "==================== INSTALLING APP ===================="

# The current directory is the app install folder. lntop has no download: Go builds it into the bin
# folder, which its container gets read-only (see docker in lntop.json).
source /etc/profile.d/go.sh
export GOBIN="$(pwd)/bin"
export GOPATH="$(pwd)/build"
export GOCACHE="$(pwd)/build/cache"

go install github.com/edouardparis/lntop@$VERSION

# Go makes the folders of the modules it downloaded read-only
go clean -modcache
rm -rf build

echo "================== DONE INSTALLING APP ================="
