#!/bin/bash

# Prints the address of the TunnelSats tunnel that LND announces, as <IPv4 address>:<port>, or nothing
# without one. The app writes it to its data folder, so only a valid address counts.

ADDRESS=$(dd if=/mnt/hdd/mynode/tunnelsats/public_address iflag=nofollow,nonblock bs=64 count=1 status=none 2> /dev/null | \
    tr -d '\000')
NUMBER="(25[0-5]|2[0-4][0-9]|1[0-9][0-9]|[1-9]?[0-9])"
if [[ "$ADDRESS" =~ ^($NUMBER\.){3}$NUMBER:([1-9][0-9]{0,4})$ ]] && [ "${BASH_REMATCH[4]}" -le 65535 ]; then
    echo "$ADDRESS"
fi
