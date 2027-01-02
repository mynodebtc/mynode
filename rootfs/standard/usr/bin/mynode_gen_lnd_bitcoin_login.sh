#!/bin/bash

# Makes LND log in to Bitcoin with its own RPC login (see mynode_app_credentials.sh) by adding a
# few lines to the lnd.conf that mynode_gen_lnd_config.sh is making. The password is not one of
# them: LND reads it from BTC_RPC_PASSWORD, which lnd.service loads from the login's environment
# file.
#
# LND does not start with only some of the lines, or with a login Bitcoin refuses. So they are
# added only when Bitcoin accepts the login right now, and a config that has Bitcoin RPC settings
# of its own is left as it is. In every other case LND reads a copy of Bitcoin's cookie, made here
# every time LND starts, since the lnd user cannot open Bitcoin's folder.
#
# Usage: mynode_gen_lnd_bitcoin_login.sh <lnd.conf>

source /usr/share/mynode/mynode_config.sh

LND_CONF="$1"
BITCOIN_DIR=/mnt/hdd/mynode/bitcoin
BITCOIN_CONF=$BITCOIN_DIR/bitcoin.conf
LOGIN_ENV=$APP_CREDENTIALS_DIR/lnd/bitcoin_rpc.env
# Where LND looks for bitcoin.conf and the cookie. It is only there while LND uses the cookie.
LND_BITCOIN_DIR=/home/lnd/.bitcoin
# lightning_info.py has these two lines too
BLOCK_BEGIN="# LND's own Bitcoin RPC login (MyNode adds these lines every time LND starts)"
BLOCK_END="# End of LND's own Bitcoin RPC login"

copy_cookie() {
    local folder
    install -d -m 755 -o root -g root $LND_BITCOIN_DIR $LND_BITCOIN_DIR/testnet3 || return 1
    # Without datadir, LND looks for the cookie next to bitcoin.conf. Read as the bitcoin user, since
    # the folder is not root's
    runuser -u bitcoin -- grep -v '^[[:space:]]*datadir[[:space:]]*=' $BITCOIN_CONF | \
        install -m 640 -o root -g lnd /dev/stdin $LND_BITCOIN_DIR/bitcoin.conf
    for folder in . testnet3; do
        if [ -f $BITCOIN_DIR/$folder/.cookie ]; then
            # Read as the bitcoin user, since the folder is not root's
            runuser -u bitcoin -- cat $BITCOIN_DIR/$folder/.cookie | \
                install -m 600 -o lnd -g lnd /dev/stdin $LND_BITCOIN_DIR/$folder/.cookie
        fi
    done
}

keep_cookie() {
    echo "LND uses Bitcoin's cookie: $1"
    if [ -f "$LND_CONF" ]; then
        # A login of the user's own needs no cookie
        if ! grep -qiE '^[[:space:]]*bitcoind\.rpcpass[[:space:]]*=' "$LND_CONF"; then
            copy_cookie || echo "Could not copy Bitcoin's cookie for LND"
        fi
        # Settings that name Bitcoin's own folder, or files in it
        sed -i -E "s#^([[:space:]]*bitcoind\.(dir|config|rpccookie)[[:space:]]*=[[:space:]]*)($BITCOIN_DIR|/home/bitcoin/\.bitcoin)(/|[[:space:]]|\$)#\1$LND_BITCOIN_DIR\4#I" "$LND_CONF"
    fi
    exit 0
}

rm -rf $LND_BITCOIN_DIR

if [ ! -f "$LND_CONF" ]; then
    keep_cookie "there is no lnd.conf"
fi

# Take out the lines from an earlier start. They are only there when a custom config was saved
# from the running one. Lines are compared without the spaces or carriage returns a browser adds.
TMP_CONF=$(mktemp) || keep_cookie "no temporary file"
trap 'rm -f "$TMP_CONF"' EXIT
MARKERS=$(awk -v b="$BLOCK_BEGIN" -v e="$BLOCK_END" '
    { t = $0; gsub(/^[ \t\r]+|[ \t\r]+$/, "", t) }
    t == b { if (inside) bad = 1; inside = 1; found = 1 }
    t == e { if (!inside) bad = 1; inside = 0; found = 1 }
    END { if (bad || inside) print "unpaired"; else if (found) print "paired"; else print "none" }' "$LND_CONF")
if [ "$MARKERS" = "paired" ]; then
    awk -v b="$BLOCK_BEGIN" -v e="$BLOCK_END" '
        { t = $0; gsub(/^[ \t\r]+|[ \t\r]+$/, "", t) }
        t == b { inside = 1; next }
        t == e { inside = 0; next }
        !inside { print }' "$LND_CONF" > "$TMP_CONF" && cat "$TMP_CONF" > "$LND_CONF"
elif [ "$MARKERS" != "none" ]; then
    keep_cookie "lnd.conf has part of an earlier login block"
fi

if grep -qiE '^[[:space:]]*bitcoind\.(rpcuser|rpcpass|rpccookie|zmqpubrawblock|zmqpubrawtx|dir|config)[[:space:]]*=' "$LND_CONF"; then
    keep_cookie "lnd.conf has Bitcoin RPC settings of its own"
fi

# LND reads a password from the environment since v0.18.0
LND_VERSION_NOW=$(/usr/bin/mynode_run_as_user.sh lnd /usr/local/bin/lnd --version 2> /dev/null | sed -n 's/^lnd version \([0-9][0-9]*\)\.\([0-9][0-9]*\).*/\1 \2/p' | head -n 1)
LND_MAJOR=${LND_VERSION_NOW% *}
LND_MINOR=${LND_VERSION_NOW#* }
if [[ ! "$LND_MAJOR" =~ ^[0-9]+$ ]] || [[ ! "$LND_MINOR" =~ ^[0-9]+$ ]]; then
    keep_cookie "the version of LND is not known"
fi
if [ "$LND_MAJOR" -eq 0 ] && [ "$LND_MINOR" -lt 18 ]; then
    keep_cookie "this version of LND cannot read a password from the environment"
fi

# The ZMQ addresses LND finds in bitcoin.conf by itself when it reads the cookie
zmq_address() {
    sed -n "s/^[[:space:]]*$1[[:space:]]*=[[:space:]]*\([^[:space:]]*\).*/\1/p" "$BITCOIN_CONF" 2> /dev/null | head -n 1
}
ZMQ_BLOCK=$(zmq_address zmqpubrawblock)
ZMQ_TX=$(zmq_address zmqpubrawtx)
ZMQ_ADDRESS='^tcp://[][A-Za-z0-9._:-]+$'
if [[ ! "$ZMQ_BLOCK" =~ $ZMQ_ADDRESS ]] || [[ ! "$ZMQ_TX" =~ $ZMQ_ADDRESS ]] || [ "$ZMQ_BLOCK" = "$ZMQ_TX" ]; then
    keep_cookie "bitcoin.conf does not have two ZMQ addresses"
fi

RPC_HOST=$(sed -n 's/^[[:space:]]*bitcoind\.rpchost[[:space:]]*=[[:space:]]*\([^[:space:]]*\).*/\1/p' "$LND_CONF" | tail -n 1)
HOST_AND_PORT='^[][A-Za-z0-9._:-]+:[0-9]+$'
if [[ ! "$RPC_HOST" =~ $HOST_AND_PORT ]]; then
    keep_cookie "lnd.conf does not name Bitcoin's RPC address with a port"
fi

# Try the login. The password stays out of command lines.
RPC_PASSWORD=""
if [ -f "$LOGIN_ENV" ] && grep -qx 'BTC_RPC_USER=lnd' "$LOGIN_ENV"; then
    RPC_PASSWORD=$(sed -n 's/^BTC_RPC_PASSWORD=//p' "$LOGIN_ENV" | head -n 1)
fi
if [[ ! "$RPC_PASSWORD" =~ ^[A-Za-z0-9]+$ ]]; then
    keep_cookie "LND has no Bitcoin RPC login of its own yet"
fi
STATUS=$(printf 'user = "lnd:%s"\n' "$RPC_PASSWORD" | \
    curl -K - -s -o /dev/null -w '%{http_code}' --max-time 30 \
         --data-binary '{"jsonrpc":"1.0","id":"mynode","method":"getblockchaininfo","params":[]}' \
         "http://$RPC_HOST/") || true
if [ "$STATUS" != "200" ]; then
    keep_cookie "Bitcoin did not accept LND's own login (status: ${STATUS:-none})"
fi

if [ -n "$(tail -c 1 "$LND_CONF")" ]; then
    echo "" >> "$LND_CONF"
fi
{
    echo "$BLOCK_BEGIN"
    echo "[Bitcoind]"
    echo "bitcoind.rpcuser=lnd"
    echo 'bitcoind.rpcpass=$BTC_RPC_PASSWORD'
    echo "bitcoind.zmqpubrawblock=$ZMQ_BLOCK"
    echo "bitcoind.zmqpubrawtx=$ZMQ_TX"
    echo "$BLOCK_END"
} >> "$LND_CONF"
echo "LND uses its own Bitcoin RPC login"
exit 0
