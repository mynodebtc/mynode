#!/bin/bash

source /usr/share/mynode/mynode_config.sh

set -x

# Try to migrate wallet.dat
if [ -f /mnt/hdd/mynode/bitcoin/wallet.dat ]; then
    runuser -u bitcoin -- mkdir -p /mnt/hdd/mynode/bitcoin/wallet_folder.dat
    runuser -u bitcoin -- mv /mnt/hdd/mynode/bitcoin/wallet.dat /mnt/hdd/mynode/bitcoin/wallet_folder.dat/wallet.dat
    runuser -u bitcoin -- mv /mnt/hdd/mynode/bitcoin/wallet_folder.dat /mnt/hdd/mynode/bitcoin/wallet.dat
    chown -R bitcoin:bitcoin /mnt/hdd/mynode/bitcoin/wallet.dat
fi

# Newer Bitcoin Core versions create their data folders (wallets/, settings.json, testnet3/, ...) even
# for --version, so ask as the bitcoin user. MyNode v0.3.53 asked as root, and bitcoind cannot start
# with root-owned folders: give back any it left.
for folder in testnet3 testnet4 signet regtest wallets; do
    if [ -d "/mnt/hdd/mynode/bitcoin/$folder" ] && [ "$(stat -c %U "/mnt/hdd/mynode/bitcoin/$folder")" = "root" ]; then
        chown -R bitcoin:bitcoin "/mnt/hdd/mynode/bitcoin/$folder"
    fi
done

# Bitcoin Core 30 and newer cannot load legacy (BDB) wallets. Move JoinMarket's old watch-only wallet
# aside; MyNode creates a descriptor wallet with the same name once Bitcoin is synced.
BTC_MAJOR_VERSION=$(runuser -u bitcoin -- env HOME=/home/bitcoin /usr/local/bin/bitcoind --version 2>/dev/null | head -1 | grep -o "v[0-9][0-9]*" | head -1 | tr -d v)
if [ "${BTC_MAJOR_VERSION:-0}" -ge 30 ]; then
    for wallet in /mnt/hdd/mynode/bitcoin/joinmarket_wallet.dat /mnt/hdd/mynode/bitcoin/testnet3/wallets/joinmarket_wallet.dat; do
        wallet_file="$wallet"
        if [ -d "$wallet" ]; then
            wallet_file="$wallet/wallet.dat"
        fi
        if [ -f "$wallet_file" ] && [ ! -L "$wallet" ] && [ "$(head -c 15 "$wallet_file")" != "SQLite format 3" ]; then
            backup="$wallet.legacy-bdb"
            if [ -e "$backup" ]; then
                backup="$wallet.legacy-bdb.$(date +%s)"
            fi
            mv -T "$wallet" "$backup"
        fi
    done
fi

rm -f /mnt/hdd/mynode/bitcoin/settings.json

# Bitcoin shuts down when it cannot listen on an address in its config. The Docker bridge address
# only exists once Docker has started, which can be after Bitcoin, so wait for it (up to 2 minutes).
if grep -q "^bind=172.17.0.1" /mnt/hdd/mynode/bitcoin/bitcoin.conf; then
    for i in $(seq 1 60); do
        if ip -4 -o addr show | grep -q " 172.17.0.1/"; then
            break
        fi
        sleep 2
    done
fi

# Sync FS
sync