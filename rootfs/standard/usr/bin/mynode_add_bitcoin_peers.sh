#!/bin/bash

set -x

# Bitcoin can stop answering for a while (starting, reindexing, restarting), so RPC errors wait and
# try again instead of failing the service

# Wait for Bitcoin, then give it some time to find peers itself
until bitcoin-cli getconnectioncount > /dev/null 2>&1; do
    sleep 30s
done
sleep 1m

# Check if btc has peers
while true; do
    echo "Checking Bitcoin outbound peer count..."
    PEER_COUNT=$(bitcoin-cli getpeerinfo 2> /dev/null | jq '[.[] | select(.inbound == false)] | length' 2> /dev/null)
    if ! [[ "$PEER_COUNT" =~ ^[0-9]+$ ]]; then
        echo "Bitcoin is not answering. Trying again in a minute."
        sleep 1m
    elif [ "$PEER_COUNT" -lt "8" ]; then
        echo "$PEER_COUNT outbound peers. Try adding one."

        NEW_PEERS=""
        if [ -f /mnt/hdd/mynode/settings/btc_ipv4_enabled ] || [ -f /home/bitcoin/.mynode/btc_ipv4_enabled ]; then
            RANDOM_PEER=$(shuf /usr/share/mynode/bitcoin_peers.txt | egrep "([0-9]{1,3}[\.]){3}[0-9]{1,3}" | head -n 1)
            NEW_PEERS="${NEW_PEERS}${RANDOM_PEER}"$'\n'
        fi
        if [ -f /mnt/hdd/mynode/settings/btc_tor_enabled ] || [ -f /home/bitcoin/.mynode/btc_tor_enabled ]; then
            RANDOM_PEER=$(shuf /usr/share/mynode/bitcoin_peers.txt | grep ".onion" | head -n 1)
            NEW_PEERS="${NEW_PEERS}${RANDOM_PEER}"$'\n'
        fi
        if [ -f /mnt/hdd/mynode/settings/btc_i2p_enabled ] || [ -f /home/bitcoin/.mynode/btc_i2p_enabled ]; then
            RANDOM_PEER=$(shuf /usr/share/mynode/bitcoin_peers.txt | grep "b32.i2p:0" | head -n 1)
            NEW_PEERS="${NEW_PEERS}${RANDOM_PEER}"$'\n'
        fi
        RANDOM_PEER=$(printf "%s" "$NEW_PEERS" | shuf | head -n 1)

        if [ -n "$RANDOM_PEER" ]; then
            echo "Attempting to add peer $RANDOM_PEER"
            bitcoin-cli addnode "$RANDOM_PEER" "onetry" || echo "Could not add peer $RANDOM_PEER"
        fi

        sleep 10s
    else
        echo "We have $PEER_COUNT outbound peers!"
        sleep 10m
    fi
done