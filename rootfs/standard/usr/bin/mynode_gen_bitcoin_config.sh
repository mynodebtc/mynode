#!/bin/bash

TOTAL_RAM_GB=$(free --giga | grep Mem | awk '{print $2}')

# Setup default settings (new - 2022)
if [ ! -f /mnt/hdd/mynode/settings/btc_network_settings_defaulted ] && [ ! -f /home/bitcoin/.mynode/btc_network_settings_defaulted ]; then

    # based on old settings, set ipv4 or tor
    if [ -f /mnt/hdd/mynode/settings/.btc_lnd_tor_enabled_defaulted ] || [ -f /home/bitcoin/.mynode/.btc_lnd_tor_enabled_defaulted ]; then
        if [ -f /home/bitcoin/.mynode/btc_lnd_tor_enabled ] || [ -f /mnt/hdd/mynode/settings/btc_lnd_tor_enabled ]; then
            # Old settings indicate tor
            touch /home/bitcoin/.mynode/btc_tor_enabled
            touch /mnt/hdd/mynode/settings/btc_tor_enabled
        else
            # Old settings indicate ipv4
            touch /home/bitcoin/.mynode/btc_ipv4_enabled
            touch /mnt/hdd/mynode/settings/btc_ipv4_enabled
        fi
    else
        # Set new defaults (Tor only - I2P stays off unless turned on in Settings)
        touch /home/bitcoin/.mynode/btc_tor_enabled
        touch /mnt/hdd/mynode/settings/btc_tor_enabled
    fi

    touch /mnt/hdd/mynode/settings/btc_network_settings_defaulted
    touch /home/bitcoin/.mynode/btc_network_settings_defaulted
    sync
fi


# Generate BTC Config. It is put in place at the end.
NEW_BITCOIN_CONF=$(mktemp -p /run/mynode)
if [ -f /mnt/hdd/mynode/settings/bitcoin_custom.conf ]; then
    # Use Custom Config
    cp -f /mnt/hdd/mynode/settings/bitcoin_custom.conf $NEW_BITCOIN_CONF
else
    # Start with blank config
    echo "" > $NEW_BITCOIN_CONF

    # Append "pre" config
    if [ -f /mnt/hdd/mynode/settings/bitcoin_pre_config.conf ]; then
        echo "### Custom Pre BTC Config ###############" >> $NEW_BITCOIN_CONF
        cat /mnt/hdd/mynode/settings/bitcoin_pre_config.conf >> $NEW_BITCOIN_CONF
        echo "" >> $NEW_BITCOIN_CONF
        echo "#########################################" >> $NEW_BITCOIN_CONF
        echo "" >> $NEW_BITCOIN_CONF
    fi

    echo "### MyNode Generated BTC Config #########" >> $NEW_BITCOIN_CONF
    echo "" >> $NEW_BITCOIN_CONF

    # Generate a default config
    cat /usr/share/mynode/bitcoin.conf >> $NEW_BITCOIN_CONF
    echo "" >> $NEW_BITCOIN_CONF
    if ! ip -6 addr show dev lo 2>/dev/null | grep -q "inet6 ::1"; then
        # IPv6 is turned off. Knots does not start unless it can use every RPC address.
        sed -i '/^rpcbind=\[::1\]$/d' $NEW_BITCOIN_CONF
    fi
    sync

    # Generate config based on RAM
    if [ "$TOTAL_RAM_GB" -le "1"  ]; then
        sed -i "s/dbcache=.*/dbcache=225/g" $NEW_BITCOIN_CONF
        sed -i "s/maxmempool=.*/maxmempool=50/g" $NEW_BITCOIN_CONF
    elif [ "$TOTAL_RAM_GB" -le "2" ]; then
        sed -i "s/dbcache=.*/dbcache=500/g" $NEW_BITCOIN_CONF
        sed -i "s/maxmempool=.*/maxmempool=100/g" $NEW_BITCOIN_CONF
    elif [ "$TOTAL_RAM_GB" -le "3" ]; then
        sed -i "s/dbcache=.*/dbcache=700/g" $NEW_BITCOIN_CONF
        sed -i "s/maxmempool=.*/maxmempool=150/g" $NEW_BITCOIN_CONF
    elif [ "$TOTAL_RAM_GB" -le "4" ]; then
        sed -i "s/dbcache=.*/dbcache=1000/g" $NEW_BITCOIN_CONF
        sed -i "s/maxmempool=.*/maxmempool=250/g" $NEW_BITCOIN_CONF
    elif [ "$TOTAL_RAM_GB" -le "6" ]; then
        sed -i "s/dbcache=.*/dbcache=2000/g" $NEW_BITCOIN_CONF
        sed -i "s/maxmempool=.*/maxmempool=300/g" $NEW_BITCOIN_CONF
    elif [ "$TOTAL_RAM_GB" -le "8" ]; then
        sed -i "s/dbcache=.*/dbcache=2500/g" $NEW_BITCOIN_CONF
        sed -i "s/maxmempool=.*/maxmempool=300/g" $NEW_BITCOIN_CONF
    elif [ "$TOTAL_RAM_GB" -le "12" ]; then
        sed -i "s/dbcache=.*/dbcache=3000/g" $NEW_BITCOIN_CONF
        sed -i "s/maxmempool=.*/maxmempool=500/g" $NEW_BITCOIN_CONF
    elif [ "$TOTAL_RAM_GB" -le "16" ]; then
        sed -i "s/dbcache=.*/dbcache=4000/g" $NEW_BITCOIN_CONF
        sed -i "s/maxmempool=.*/maxmempool=800/g" $NEW_BITCOIN_CONF
    elif [ "$TOTAL_RAM_GB" -le "32" ]; then
        sed -i "s/dbcache=.*/dbcache=8000/g" $NEW_BITCOIN_CONF
        sed -i "s/maxmempool=.*/maxmempool=1500/g" $NEW_BITCOIN_CONF
    elif [ "$TOTAL_RAM_GB" -le "64" ]; then
        sed -i "s/dbcache=.*/dbcache=12000/g" $NEW_BITCOIN_CONF
        sed -i "s/maxmempool=.*/maxmempool=2000/g" $NEW_BITCOIN_CONF
    else
        echo "UNKNOWN RAM AMOUNT: $TOTAL_RAM_GB"
        sed -i "s/dbcache=.*/dbcache=500/g" $NEW_BITCOIN_CONF
        sed -i "s/maxmempool=.*/maxmempool=50/g" $NEW_BITCOIN_CONF
    fi

    # Append network sections (IPv4 / Tor / I2P)
    if [ -f /mnt/hdd/mynode/settings/btc_ipv4_enabled ] || [ -f /home/bitcoin/.mynode/btc_ipv4_enabled ]; then
        cat /usr/share/mynode/bitcoin_ipv4.conf >> $NEW_BITCOIN_CONF
    else
        cat /usr/share/mynode/bitcoin_no_ipv4.conf >> $NEW_BITCOIN_CONF
    fi
    if [ -f /mnt/hdd/mynode/settings/btc_tor_enabled ] || [ -f /home/bitcoin/.mynode/btc_tor_enabled ]; then
        cat /usr/share/mynode/bitcoin_tor.conf >> $NEW_BITCOIN_CONF
    fi
    if [ -f /mnt/hdd/mynode/settings/btc_i2p_enabled ] || [ -f /home/bitcoin/.mynode/btc_i2p_enabled ]; then
        cat /usr/share/mynode/bitcoin_i2p.conf >> $NEW_BITCOIN_CONF
    fi

    # Append Mainnet/Testnet section
    if [ -f /mnt/hdd/mynode/settings/.testnet_enabled ]; then
        cat /usr/share/mynode/bitcoin_testnet.conf >> $NEW_BITCOIN_CONF
    fi

    # Append BIP setting toggles
    if [ -f /mnt/hdd/mynode/settings/.bip37_enabled ]; then
        cat /usr/share/mynode/bitcoin_bip37.conf >> $NEW_BITCOIN_CONF
    fi
    if [ -f /mnt/hdd/mynode/settings/.bip157_enabled ]; then
        cat /usr/share/mynode/bitcoin_bip157.conf >> $NEW_BITCOIN_CONF
    fi
    if [ -f /mnt/hdd/mynode/settings/.bip158_enabled ]; then
        cat /usr/share/mynode/bitcoin_bip158.conf >> $NEW_BITCOIN_CONF
    fi

    # Add assumevalid setting
    if [ ! -f /mnt/hdd/mynode/.mynode_bitcoin_synced_at_least_once ]; then
        ASSUMEVALID_FILE=$(mktemp)
        torify wget https://mynodebtc.com/device_api/get_assumevalid.php --timeout 5 --tries 2 -q -O $ASSUMEVALID_FILE || \
               wget https://mynodebtc.com/device_api/get_assumevalid.php --timeout 5 --tries 2 -q -O $ASSUMEVALID_FILE || \
               true
        if [ -f $ASSUMEVALID_FILE ]; then
            assumevalid_hash=$(cat $ASSUMEVALID_FILE)
            echo "" >> $NEW_BITCOIN_CONF
            echo "" >> $NEW_BITCOIN_CONF
            echo "# Dynamic Assume Valid Setting for Faster Initial Sync" >> $NEW_BITCOIN_CONF
            if [[ "$assumevalid_hash" =~ ^[0-9a-fA-F]{64}$ ]]; then
                echo "assumevalid=$assumevalid_hash" >> $NEW_BITCOIN_CONF
            else
                echo "# BAD HASH" >> $NEW_BITCOIN_CONF
            fi
            echo "" >> $NEW_BITCOIN_CONF
            echo "" >> $NEW_BITCOIN_CONF
        fi
        rm -f $ASSUMEVALID_FILE
    fi

    # Update Debug Log Settings
    if [ -f /home/bitcoin/.mynode/keep_bitcoin_debug_log ] || [ -f /mnt/hdd/mynode/settings/keep_bitcoin_debug_log ]; then
        sed -i "s/shrinkdebugfile=.*/shrinkdebugfile=0/g" $NEW_BITCOIN_CONF
    fi

    # append BIP-110 / RDTS settings if needed
    CHECK_CONSENSUS=$(cat /home/bitcoin/.mynode/bitcoin_version | head -n 1)
    if [ "$CHECK_CONSENSUS" == "29.3.3-knots" ] || [ "$CHECK_CONSENSUS" == "bip110_autoupdate" ]; then
        echo "" >> $NEW_BITCOIN_CONF
        echo "# BIP-110 / RDTS Settings (BIP 110 version of Bitcoin detected - $CHECK_CONSENSUS)" >> $NEW_BITCOIN_CONF
        echo "consensusrules=rdts" >> $NEW_BITCOIN_CONF
        echo "" >> $NEW_BITCOIN_CONF
    fi

    echo "" >> $NEW_BITCOIN_CONF
    echo "#########################################" >> $NEW_BITCOIN_CONF

    # Append "post" config
    if [ -f /mnt/hdd/mynode/settings/bitcoin_extra_config.conf ]; then
        # Migrate old file to new name
        cp -f --remove-destination /mnt/hdd/mynode/settings/bitcoin_extra_config.conf /mnt/hdd/mynode/settings/bitcoin_post_config.conf
        rm -f /mnt/hdd/mynode/settings/bitcoin_extra_config.conf
        sleep 1s
        sync
    fi
    if [ -f /mnt/hdd/mynode/settings/bitcoin_post_config.conf ]; then
        echo "" >> $NEW_BITCOIN_CONF
        echo "" >> $NEW_BITCOIN_CONF
        echo "### Custom Post BTC Config ##############" >> $NEW_BITCOIN_CONF
        cat /mnt/hdd/mynode/settings/bitcoin_post_config.conf >> $NEW_BITCOIN_CONF
        echo "" >> $NEW_BITCOIN_CONF
        echo "#########################################" >> $NEW_BITCOIN_CONF
        echo "" >> $NEW_BITCOIN_CONF
    fi
fi

# One-time reindex requested in Settings. Only bitcoin.service passes --from-service: mynode_startup.sh
# also sources this script, and using the request there would leave it out of the start that follows.
if [ "${1:-}" = "--from-service" ] && [ -f /mnt/hdd/mynode/settings/.bitcoin_reindex ]; then
    REINDEX_TYPE=$(head -n 1 /mnt/hdd/mynode/settings/.bitcoin_reindex | tr -d '[:space:]')
    REINDEX_OPTION=""
    if [ "$REINDEX_TYPE" = "full" ]; then
        REINDEX_OPTION="reindex=1"
    elif [ "$REINDEX_TYPE" = "chainstate" ]; then
        REINDEX_OPTION="reindex-chainstate=1"
    fi
    if [ -n "$REINDEX_OPTION" ]; then
        # Put it first, so a [section] header in a custom or post config does not scope it
        CONF_TMP=$(mktemp)
        echo "# One-time reindex requested in Settings (gone on the next start)" > $CONF_TMP
        echo "$REINDEX_OPTION" >> $CONF_TMP
        echo "" >> $CONF_TMP
        cat $NEW_BITCOIN_CONF >> $CONF_TMP
        cat $CONF_TMP > $NEW_BITCOIN_CONF
        rm -f $CONF_TMP
        echo "$REINDEX_TYPE" > /mnt/hdd/mynode/.bitcoin_reindex_running
    fi
    rm -f /mnt/hdd/mynode/settings/.bitcoin_reindex
    sync
fi

# Keep the RPC password out of traced logs
case $- in *x*) GEN_BITCOIN_CONFIG_XTRACE=1 ;; *) GEN_BITCOIN_CONFIG_XTRACE=0 ;; esac
set +x
PW=$(cat /mnt/hdd/mynode/settings/.btcrpcpw)
RPCAUTH=$(printf '%s\n' "$PW" | python3 -I /usr/bin/gen_rpcauth.py mynode -)
unset PW
if [ $GEN_BITCOIN_CONFIG_XTRACE = 1 ]; then set -x; fi
#sed -i "s/rpcpassword=.*/rpcpassword=$PW/g" $NEW_BITCOIN_CONF
sed -i "s/rpcauth=.*/$RPCAUTH/g" $NEW_BITCOIN_CONF

# Apps have Bitcoin RPC logins of their own, kept in a file that bitcoin.conf includes (see
# mynode_app_credentials.sh), so the rpcauth line above stays the only one in bitcoin.conf.
# Bitcoin does not start when an included file is missing, so an include line that came in with a
# custom config is taken out first. mynode_startup.sh sources this script and stops on a failed
# command, so neither step may fail.
sed -i '\|^[[:space:]]*includeconf=/var/lib/mynode/bitcoin_app_rpc\.conf[[:space:]]*$|d' $NEW_BITCOIN_CONF || true
/usr/bin/mynode_app_credentials.sh bitcoin_rpc_config $NEW_BITCOIN_CONF || true

/usr/bin/mynode_write_as_user.sh bitcoin 640 /mnt/hdd/mynode/bitcoin/bitcoin.conf < $NEW_BITCOIN_CONF || true

# Run i2pd when Bitcoin uses it or when it was turned on in Settings
if grep -q "^i2psam=" $NEW_BITCOIN_CONF; then
    systemctl enable --now --no-block i2pd || true
elif [ ! -f /mnt/hdd/mynode/settings/i2pd_enabled ]; then
    systemctl disable --now --no-block i2pd || true
fi
rm -f $NEW_BITCOIN_CONF
