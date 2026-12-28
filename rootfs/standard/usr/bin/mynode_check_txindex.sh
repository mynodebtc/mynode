#!/bin/bash

# Bitcoin 32 made the transaction index much smaller (28 GB instead of 73 GB), but it keeps the
# entries that older versions wrote. Remove an index that still has them, so Bitcoin builds a new one
# in the background. Older versions cannot use the new format, so nothing is removed for them.
#
# mynode_startup.sh runs this at every boot, before Bitcoin starts.

source /usr/share/mynode/mynode_config.sh

NEW_FORMAT_VERSION=32

BITCOIN_FOLDER=/mnt/hdd/mynode/bitcoin
BITCOIN_CONFIG=$BITCOIN_FOLDER/bitcoin.conf
NETWORK_FOLDER=$BITCOIN_FOLDER
if [ -f $IS_TESTNET_ENABLED_FILE ]; then
    NETWORK_FOLDER=$BITCOIN_FOLDER/testnet3
fi
INDEX=$NETWORK_FOLDER/indexes/txindex
REMOVED_INDEX=$NETWORK_FOLDER/indexes/txindex.removing
# Says that the index was checked, so it is removed at most once. It is next to the index, so it goes
# away with the rest of the blockchain data.
FORMAT_FILE=$NETWORK_FOLDER/indexes/txindex_format

# The folder belongs to the bitcoin user
function as_bitcoin() {
    runuser -u bitcoin -- "$@"
}

# Leave it alone while Bitcoin runs. Its process has another name while it shuts down.
if [ ! -d $NETWORK_FOLDER/indexes ] || pgrep -f "^/usr/local/bin/bitcoind" > /dev/null; then
    exit 0
fi

# Finish a removal that was interrupted
if [ -d $REMOVED_INDEX ]; then
    echo "Removing the rest of the old transaction index"
    as_bitcoin rm -rf $REMOVED_INDEX
fi

# Ask the installed program, since a failed upgrade leaves the previous version
VERSION=$(as_bitcoin env HOME=/home/bitcoin /usr/local/bin/bitcoind --version 2>/dev/null | head -n 1 | grep -o "v[0-9][0-9]*" | head -n 1 | tr -d v)
if [ -z "$VERSION" ]; then
    echo "Unknown Bitcoin version, leaving the transaction index as it is"
    exit 0
fi
if [ "$VERSION" -lt $NEW_FORMAT_VERSION ]; then
    # This version writes old entries, so check again after an upgrade
    as_bitcoin rm -f $FORMAT_FILE
    exit 0
fi

# An index that is a link was moved by the user
if [ -f $FORMAT_FILE ] || [ ! -d $INDEX ] || [ -L $INDEX ]; then
    exit 0
fi
if ! grep -qE "^[[:space:]]*txindex[[:space:]]*=[[:space:]]*1" $BITCOIN_CONFIG; then
    exit 0
fi

# See what Bitcoin logged when it last started: its version, and a line about old entries when a new
# version found some. An older version only wrote old entries.
LAST_START=$(grep -a -E "Bitcoin [A-Za-z]+ version v[0-9]+|txindex contains entries in the legacy format" $NETWORK_FOLDER/debug.log | awk '
    /Bitcoin [A-Za-z]+ version v[0-9]+/ { match($0, /version v[0-9]+/); version = substr($0, RSTART + 9, RLENGTH - 9); old = 0 }
    /txindex contains entries in the legacy format/ { old = 1 }
    END { print version + 0, old + 0 }')
LAST_VERSION=${LAST_START% *}
HAS_OLD_ENTRIES=${LAST_START#* }

if [ "$LAST_VERSION" -eq 0 ]; then
    echo "Bitcoin has not logged a start, leaving the transaction index as it is"
    exit 0
fi

if [ "$LAST_VERSION" -lt $NEW_FORMAT_VERSION ] || [ "$HAS_OLD_ENTRIES" -eq 1 ]; then
    echo "Removing the old transaction index ($(du -sm $INDEX | cut -f1) MB), Bitcoin builds a new one in the background"
    # Bitcoin may not start with half an index, so rename it before removing it
    as_bitcoin mv -T $INDEX $REMOVED_INDEX || exit 1
    echo $NEW_FORMAT_VERSION | /usr/bin/mynode_write_as_user.sh bitcoin 644 $FORMAT_FILE
    as_bitcoin rm -rf $REMOVED_INDEX
    echo "Removed the old transaction index"
else
    echo $NEW_FORMAT_VERSION | /usr/bin/mynode_write_as_user.sh bitcoin 644 $FORMAT_FILE
fi
sync
