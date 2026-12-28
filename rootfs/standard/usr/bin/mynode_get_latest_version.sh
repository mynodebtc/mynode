#!/bin/bash

set -x

source /usr/share/mynode/mynode_config.sh

# Give up on Tor quickly when it is not working, the last attempt connects directly
TOR_WGET="torify wget --timeout=20 --tries=1"

$TOR_WGET $LATEST_VERSION_URL -O /usr/share/mynode/latest_version || \
    ( sleep 1s && $TOR_WGET $LATEST_VERSION_URL -O /usr/share/mynode/latest_version ) || \
    ( sleep 1s && wget $LATEST_VERSION_URL -O /usr/share/mynode/latest_version )

$TOR_WGET $LATEST_BETA_VERSION_URL -O /usr/share/mynode/latest_beta_version || \
    ( sleep 1s && $TOR_WGET $LATEST_BETA_VERSION_URL -O /usr/share/mynode/latest_beta_version ) || \
    ( sleep 1s && wget $LATEST_BETA_VERSION_URL -O /usr/share/mynode/latest_beta_version )