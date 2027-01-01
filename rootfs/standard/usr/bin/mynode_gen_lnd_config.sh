#!/bin/bash

# Setup default settings (new - 2022)
if [ ! -f /mnt/hdd/mynode/settings/lnd_network_settings_defaulted ] && [ ! -f /home/bitcoin/.mynode/lnd_network_settings_defaulted ]; then

    # based on old settings, set ipv4 or tor
    if [ -f /mnt/hdd/mynode/settings/.btc_lnd_tor_enabled_defaulted ] || [ -f /home/bitcoin/.mynode/.btc_lnd_tor_enabled_defaulted ]; then
        if [ -f /home/bitcoin/.mynode/btc_lnd_tor_enabled ] || [ -f /mnt/hdd/mynode/settings/btc_lnd_tor_enabled ]; then
            # Old settings indicate tor only
            touch /home/bitcoin/.mynode/lnd_tor_enabled
            touch /mnt/hdd/mynode/settings/lnd_tor_enabled
        else
            # Old settings indicate ipv4 only
            touch /home/bitcoin/.mynode/lnd_ipv4_enabled
            touch /mnt/hdd/mynode/settings/lnd_ipv4_enabled
        fi
    else
        # Set new defaults
        touch /home/bitcoin/.mynode/lnd_tor_enabled
        touch /mnt/hdd/mynode/settings/lnd_tor_enabled
    fi

    touch /mnt/hdd/mynode/settings/lnd_network_settings_defaulted
    touch /home/bitcoin/.mynode/lnd_network_settings_defaulted
    sync
fi

# Setup Initial LND Node Name
if [ ! -f /mnt/hdd/mynode/settings/.lndalias ]; then
    echo "mynodebtc.com [MyNode]" > /mnt/hdd/mynode/settings/.lndalias
fi

# Generate LND Config. It is put in place at the end.
NEW_LND_CONF=$(mktemp -p /run/mynode)
if [ -f /mnt/hdd/mynode/settings/lnd_custom.conf ]; then
    # Use Custom Config
    cp -f /mnt/hdd/mynode/settings/lnd_custom.conf $NEW_LND_CONF
else
    # Generate a default config
    cp -f /usr/share/mynode/lnd.conf $NEW_LND_CONF

    # Append Watchtower Server Section
    if [ -f /mnt/hdd/mynode/settings/watchtower_enabled ]; then
        cat /usr/share/mynode/lnd_watchtower.conf >> $NEW_LND_CONF
    fi

    # Append Watchtower Client Section
    if [ -f /mnt/hdd/mynode/settings/watchtower_client_enabled ]; then
        cat /usr/share/mynode/lnd_watchtower_client.conf >> $NEW_LND_CONF
    fi

    IPV4_ENABLED=0
    if [ -f /mnt/hdd/mynode/settings/lnd_ipv4_enabled ] || [ -f /home/bitcoin/.mynode/lnd_ipv4_enabled ]; then
        IPV4_ENABLED=1
    fi
    TOR_ENABLED=0
    if [ -f /mnt/hdd/mynode/settings/lnd_tor_enabled ] || [ -f /home/bitcoin/.mynode/lnd_tor_enabled ]; then
        TOR_ENABLED=1
    fi

    # TunnelSats replaces the other network choices while its app is enabled
    TUNNELSATS_ENABLED=0
    if [ -f /mnt/hdd/mynode/settings/lnd_tunnelsats_enabled ] || [ -f /home/bitcoin/.mynode/lnd_tunnelsats_enabled ]; then
        if systemctl is-enabled --quiet tunnelsats 2> /dev/null; then
            TUNNELSATS_ENABLED=1
            IPV4_ENABLED=0
            TOR_ENABLED=1
        fi
    fi

    # Append Network Config (IPv4 / Tor)
    if [ $IPV4_ENABLED = 1 ]; then
        cat /usr/share/mynode/lnd_ipv4.conf >> $NEW_LND_CONF
    else
        cat /usr/share/mynode/lnd_no_ipv4.conf >> $NEW_LND_CONF
    fi
    if [ $TOR_ENABLED = 1 ]; then
        cat /usr/share/mynode/lnd_tor.conf >> $NEW_LND_CONF
    else
        cat /usr/share/mynode/lnd_no_tor.conf >> $NEW_LND_CONF
    fi


    # Update LND Tor stream isolation (true is default) (also disabled if hybrid mode)
    if [ -f /mnt/hdd/mynode/settings/streamisolation_tor_disabled ]; then
        sed -i "s/tor.streamisolation=.*/tor.streamisolation=false/g" $NEW_LND_CONF || true
    fi
    if [ $IPV4_ENABLED = 1 ] && [ $TOR_ENABLED = 1 ]; then
        sed -i "s/tor.streamisolation=.*/tor.streamisolation=false/g" $NEW_LND_CONF || true
    fi

    # Append Mainnet/Testnet section
    if [ -f /mnt/hdd/mynode/settings/.testnet_enabled ]; then
        sed -i "s/bitcoin.mainnet=.*/bitcoin.mainnet=0/g" $NEW_LND_CONF
        sed -i "s/bitcoin.testnet=.*/bitcoin.testnet=1/g" $NEW_LND_CONF
        cat /usr/share/mynode/lnd_testnet.conf >> $NEW_LND_CONF
    fi

    # Append "extra" config
    if [ -f /mnt/hdd/mynode/settings/lnd_extra_config.conf ]; then
        echo "" >> $NEW_LND_CONF
        echo "# Extra LND Config" >> $NEW_LND_CONF
        echo "[Application Options]" >> $NEW_LND_CONF
        echo "" >> $NEW_LND_CONF
        if [ $TUNNELSATS_ENABLED = 1 ]; then
            # LND announces the address of the tunnel instead of the user's own
            sed -E "/^\s*(externalip|externalhosts)\s*=/Id" /mnt/hdd/mynode/settings/lnd_extra_config.conf >> $NEW_LND_CONF
        else
            cat /mnt/hdd/mynode/settings/lnd_extra_config.conf >> $NEW_LND_CONF
        fi
        echo "" >> $NEW_LND_CONF
    fi

    # Append TunnelSats last, so the extra config can't send LND around it
    if [ $TUNNELSATS_ENABLED = 1 ]; then
        cat /usr/share/mynode/lnd_tunnelsats.conf >> $NEW_LND_CONF
        TUNNELSATS_ADDRESS=$(/usr/bin/mynode_get_tunnelsats_address.sh || true)
        if [ -n "$TUNNELSATS_ADDRESS" ]; then
            # LND then also drops the addresses it saved, such as the router's
            echo "" >> $NEW_LND_CONF
            echo "[Application Options]" >> $NEW_LND_CONF
            echo "externalip=$TUNNELSATS_ADDRESS" >> $NEW_LND_CONF
        fi
    fi
fi

# Until a wallet exists, only listen for RPC on this device
LND_WALLET_FILE=/mnt/hdd/mynode/lnd/data/chain/bitcoin/mainnet/wallet.db
if [ -f /mnt/hdd/mynode/settings/.testnet_enabled ]; then
    LND_WALLET_FILE=/mnt/hdd/mynode/lnd/data/chain/bitcoin/testnet/wallet.db
fi
if [ ! -f $LND_WALLET_FILE ]; then
    sed -i -E "/^(rpclisten|restlisten)=\[::\]:/d" $NEW_LND_CONF
    sed -i -E "s/^(rpclisten|restlisten)=0\.0\.0\.0:/\1=127.0.0.1:/" $NEW_LND_CONF
fi

# Append tor domain
if [ -f /var/lib/tor/mynode_lnd/hostname ]; then
    echo "" >> $NEW_LND_CONF
    echo "[Application Options]" >> $NEW_LND_CONF
    ONION_URL=$(cat /var/lib/tor/mynode_lnd/hostname)
    echo "tlsextradomain=$ONION_URL" >> $NEW_LND_CONF
    echo "tlsextradomain=host.docker.internal" >> $NEW_LND_CONF
    echo "" >> $NEW_LND_CONF
fi

# LND only announces the router's address again if it is given another address to announce, so give
# it the last ones (see update_lnd_announced_addresses in lightning_info.py). The router's last
# address, or the Tor one with Tor off, is only given when there is no other.
LND_ADDRESSES_FILE=$(dirname $LND_WALLET_FILE)/announced_addresses
if [ "$IPV4_ENABLED" = 1 ] && [ -f $LND_ADDRESSES_FILE ] && \
   ! grep -qiE "^\s*(externalip|externalhosts)\s*=" $NEW_LND_CONF && \
   grep -iE "^\s*nat\s*=" $NEW_LND_CONF | tail -n 1 | grep -qiE "=\s*(true|1)\b"; then
    # mynode_startup.sh stops at the first command that fails, and grep fails without a match
    TOR_ADDRESSES=$(grep -E "^[a-z2-7]{56}\.onion:[0-9]{1,5}$" $LND_ADDRESSES_FILE || true)
    ROUTER_ADDRESSES=$(grep -E "^[0-9]{1,3}(\.[0-9]{1,3}){3}:9735$" $LND_ADDRESSES_FILE || true)
    LAST_ADDRESSES=$(grep -E "^([0-9]{1,3}(\.[0-9]{1,3}){3}|\[[0-9a-fA-F:]+\]):[0-9]{1,5}$" $LND_ADDRESSES_FILE | \
        grep -vE "^[0-9.]+:9735$" || true)
    if [ $TOR_ENABLED = 1 ] && [ -n "$TOR_ADDRESSES" ]; then
        LAST_ADDRESSES=$(printf "%s\n%s" "$TOR_ADDRESSES" "$LAST_ADDRESSES")
    fi
    LAST_ADDRESSES=${LAST_ADDRESSES:-${ROUTER_ADDRESSES:-$TOR_ADDRESSES}}
    if [ -n "$LAST_ADDRESSES" ]; then
        # lightning_info.py has the first and last line too
        echo "" >> $NEW_LND_CONF
        echo "# LND's last addresses (MyNode adds these lines every time LND starts)" >> $NEW_LND_CONF
        echo "[Application Options]" >> $NEW_LND_CONF
        echo "$LAST_ADDRESSES" | sed "s/^/externalip=/" >> $NEW_LND_CONF
        echo "# End of LND's last addresses" >> $NEW_LND_CONF
    fi
fi

# Set Alias
# LND refuses to start with an alias over 32 bytes or with invalid UTF-8, which earlier
# versions of the alias form allowed. Cut it to whole characters within 32 bytes.
ALIAS=$(head -n 1 /mnt/hdd/mynode/settings/.lndalias | tr -d '\000-\037\177' | \
    python3 -I -c 'import sys; a = sys.stdin.buffer.read().decode("utf-8", "ignore"); sys.stdout.buffer.write(a.encode("utf-8")[:32].decode("utf-8", "ignore").encode("utf-8"))')
LND_CONF_TMP=$(mktemp)
ALIAS="$ALIAS" awk '/^alias=/ { print "alias=" ENVIRON["ALIAS"]; next } { print }' $NEW_LND_CONF > $LND_CONF_TMP && \
    cat $LND_CONF_TMP > $NEW_LND_CONF
rm -f $LND_CONF_TMP

# LND's own Bitcoin RPC login, when Bitcoin has it
/usr/bin/mynode_gen_lnd_bitcoin_login.sh $NEW_LND_CONF || true

/usr/bin/mynode_write_as_user.sh lnd 644 /mnt/hdd/mynode/lnd/lnd.conf < $NEW_LND_CONF || true
rm -f $NEW_LND_CONF

# The wallet may have changed, so ask LND for the deposit address again
rm -f /run/mynode/lnd_deposit_address
