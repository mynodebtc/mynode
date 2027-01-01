#!/bin/bash

source /usr/share/mynode/mynode_device_info.sh
source /usr/share/mynode/mynode_app_versions.sh

set -x
set -e

echo "==================== INSTALLING APP ===================="

# The current directory is the app install folder. noscl has no download: Go builds it into the bin
# folder, which its container gets read-only (see docker in noscl.json).
source /etc/profile.d/go.sh
export GOBIN="$(pwd)/bin"
export GOPATH="$(pwd)/build"
export GOCACHE="$(pwd)/build/cache"

# noscl does not say which fastjson version it needs, and the newest needs a newer Go. The build
# module is where that version can be set.
mkdir -p build/noscl
cd build/noscl
go mod init build
go get github.com/fiatjaf/noscl@$VERSION github.com/valyala/fastjson@v1.6.4
go install github.com/fiatjaf/noscl
cd ../..

# Go makes the folders of the modules it downloaded read-only
go clean -modcache
rm -rf build

echo "================== DONE INSTALLING APP ================="
