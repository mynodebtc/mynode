#!/bin/bash

source /usr/share/mynode/mynode_config.sh

umask 077
# Start from a folder of our own, never one that is already there
rm -rf /run/mynode/mynode_lndconnect
mkdir -m 700 /run/mynode/mynode_lndconnect || exit 1
cd /run/mynode/mynode_lndconnect/ || exit 1

# lndconnect runs as the lnd user. It saves its image in the folder it runs in, so it has one of its own.
run_lndconnect() {
    /usr/bin/mynode_run_as_user.sh lnd lndconnect --lnddir=/mnt/hdd/mynode/lnd $net "$@"
}
generate_qr_code() {
    local file="$1" folder=/run/mynode/mynode_lndconnect_image
    shift
    rm -rf $folder
    install -d -o lnd -g lnd -m 700 $folder
    (cd $folder && run_lndconnect -o "$@")
    /usr/bin/mynode_run_as_user.sh lnd cat $folder/lndconnect-qr.png > "$file"
    rm -rf $folder
}

echo "Starting lndconnect script..."

echo "Waiting on lnd wallet file..."
while [ ! -f $LND_WALLET_FILE ]; do
    sleep 1m
done
echo "LND Wallet found!"
echo "Waiting on admin macaroon..."
while [ ! -f $LND_ADMIN_MACAROON_FILE ]; do
    sleep 15s
done
echo "Admin macroon found!"
sleep 30s

while true; do
    echo "Generating lndconnect QR codes..."
    rm -rf /run/mynode/mynode_lndconnect/*

    while [ ! -f $LND_ADMIN_MACAROON_FILE ] || [ ! -f $LND_WALLET_FILE ] || [ ! -f $LND_TLS_CERT_FILE ]; do
        sleep 15s
    done

    # Find URLs
    LND_TOR_ADDR=""
    if [ -f /var/lib/tor/mynode_lnd/hostname ]; then
        LND_TOR_ADDR=$(grep -a -m 1 -xE '[a-z2-7]{56}\.onion' /var/lib/tor/mynode_lnd/hostname)
    fi
    if [ -f /mnt/hdd/mynode/settings/tor_remote_access_disabled ] || [ -f /home/bitcoin/.mynode/tor_remote_access_disabled ]; then
        LND_TOR_ADDR=""
    fi
    LOCAL_IP_ADDR=$(hostname -I | head -n 1 | cut -d' ' -f1)

    net="--bitcoin.mainnet"
    if [ -f /mnt/hdd/mynode/settings/.testnet_enabled ]; then
        net="--bitcoin.testnet"
    fi

    # Generate QR Codes
    generate_qr_code lndconnect_local_grpc.png --host=$LOCAL_IP_ADDR
    generate_qr_code lndconnect_local_rest.png --host=$LOCAL_IP_ADDR -p 10080
    if [ "$LND_TOR_ADDR" != "" ]; then
        generate_qr_code lndconnect_tor_grpc.png --host=$LND_TOR_ADDR
        generate_qr_code lndconnect_tor_rest.png --host=$LND_TOR_ADDR -p 10080
        generate_qr_code zap_tor.png --host=$LND_TOR_ADDR --nocert
    fi


    # Generate Text Files
    run_lndconnect -j --host=$LOCAL_IP_ADDR | grep lndconnect > lndconnect_local_grpc.txt
    run_lndconnect -j --host=$LOCAL_IP_ADDR -p 10080 | grep lndconnect > lndconnect_local_rest.txt
    if [ "$LND_TOR_ADDR" != "" ]; then
        run_lndconnect -j --host=$LND_TOR_ADDR | grep lndconnect > lndconnect_tor_grpc.txt
        run_lndconnect -j --host=$LND_TOR_ADDR -p 10080 | grep lndconnect > lndconnect_tor_rest.txt
        run_lndconnect -j --host=$LND_TOR_ADDR --nocert | grep lndconnect > zap_tor.txt
    fi

    echo "Done! Waiting until LND changes, then regen lndconnect codes! (or 24 hours)"
    inotifywait -t 86400 -e modify -e create -e delete $LND_TLS_CERT_FILE $LND_ADMIN_MACAROON_FILE
done

# Should never exit
exit 99