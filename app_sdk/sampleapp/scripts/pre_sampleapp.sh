#!/bin/bash

# This will run prior to launching the application, as the app's user.
#
# The credentials the app JSON asks for are in $APP_CREDENTIALS_DIR/sampleapp
# (see Bitcoin and Lightning Access in doc/applications.md), for example:
#   source /usr/share/mynode/mynode_config.sh
#   RPC_PASSWORD=$(head -n 1 $APP_CREDENTIALS_DIR/sampleapp/bitcoin_rpc_password)
#   MACAROON_FILE=$APP_CREDENTIALS_DIR/sampleapp/lnd.macaroon
