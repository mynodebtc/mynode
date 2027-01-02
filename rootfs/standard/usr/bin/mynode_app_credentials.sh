#!/bin/bash

# Credentials MyNode makes for an app, for the access its app JSON asks for:
#   bitcoin_rpc_methods  A Bitcoin RPC login limited to these methods. The RPC user is the
#                        app's short name. ["*"] is every method, for built-in apps and the
#                        apps in ALL_RPC_METHODS_APPS only.
#   lnd_permissions      An LND macaroon limited to these permissions, each one either
#                        "uri:/lnrpc.Lightning/GetInfo" or "entity:action" (as lncli bakemacaroon)
#   loop_macaroon        true for an app that controls Loop: a copy of Loop's macaroon
#
# They are kept in $APP_CREDENTIALS_DIR/<app>/, where the app's user can read them:
#   bitcoin_rpc_password  Made when Bitcoin starts, since bitcoind only reads logins then
#   bitcoin_rpc.env       The same login as BTC_RPC_USER, BTC_RPC_PASSWORD, BTC_RPC_HOST,
#                         BTC_RPC_PORT and BTC_RPC_PROTOCOL, for EnvironmentFile= in a service.
#                         This one is root's: systemd reads it, and the app gets the variables.
#   lnd.macaroon          Baked every time the app starts, which revokes the one before
#   loop.macaroon         Copied every time the app starts, if Loop has made one
# LND's TLS certificate is /mnt/hdd/mynode/lnd/tls.cert, which every user can read.
#
# Usage, as root:
#   mynode_app_credentials.sh prepare <app>       Before the app starts (ExecStartPre=+ in its service)
#   mynode_app_credentials.sh remove <app>        When the app is uninstalled
#   mynode_app_credentials.sh bitcoin_rpc_config <file>  When Bitcoin starts: writes every app's
#                                                 login to a file and makes <file>, the new
#                                                 bitcoin.conf, include it

source /usr/share/mynode/mynode_config.sh

# New files are root's alone, until they get their owner and mode
umask 077

APPS_DIR=/usr/share/mynode_apps
BUILTIN_APPS_FILE=/usr/share/mynode/application_info.json
# The Bitcoin RPC logins of apps (mynode_gen_bitcoin_config.sh has this path too)
BITCOIN_APP_RPC_CONF=/var/lib/mynode/bitcoin_app_rpc.conf
# Apps outside the built-in list that may ask for every Bitcoin RPC method
ALL_RPC_METHODS_APPS="specter"

# Prints the JSON of a built-in app. Built-in apps share one list.
builtin_app_json() {
    jq -c --arg app "$1" '.[] | select(.short_name == $app)' "$BUILTIN_APPS_FILE"
}

# Prints the JSON of an app. Other apps have their own file, and a name a built-in app has
# stays the built-in app's.
app_json() {
    local json
    json=$(builtin_app_json "$1")
    if [ -z "$json" ] && [ -f "$APPS_DIR/$1/$1.json" ]; then
        jq -c '.' "$APPS_DIR/$1/$1.json"
    else
        echo "$json"
    fi
}

# Whether an app may ask for every Bitcoin RPC method
may_ask_for_every_method() {
    [ -n "$(builtin_app_json "$1")" ] || [[ " $ALL_RPC_METHODS_APPS " == *" $1 "* ]]
}

# Sets LINUX_USER, MACAROON_FOR_ROOT, RPC_METHODS, RPC_ALL_METHODS, LND_PERMISSIONS and LOOP_MACAROON
# for an app.
# Each value is checked before it is used as a user name, written to Bitcoin's config or passed
# to lncli.
load_app() {
    local app="$1" json value
    RPC_ALL_METHODS=0
    if [[ ! "$app" =~ ^[a-z0-9_]+$ ]]; then
        echo "Invalid app name: $app" >&2
        return 1
    fi
    json=$(app_json "$app")
    if [ -z "$json" ]; then
        echo "Unknown app: $app" >&2
        return 1
    fi
    LINUX_USER=$(jq -r '.linux_user // "bitcoin"' <<< "$json")
    MACAROON_FOR_ROOT=$(jq -r '(.access_account // "") != ""' <<< "$json")
    mapfile -t RPC_METHODS < <(jq -r '(.bitcoin_rpc_methods // [])[]' <<< "$json")
    mapfile -t LND_PERMISSIONS < <(jq -r '(.lnd_permissions // [])[]' <<< "$json")
    LOOP_MACAROON=$(jq -r '.loop_macaroon // false' <<< "$json")

    if [[ ! "$LINUX_USER" =~ ^[a-z_][a-z0-9_-]*$ ]]; then
        echo "Invalid linux_user for $app: $LINUX_USER" >&2
        return 1
    fi
    if [ "${#RPC_METHODS[@]}" = "1" ] && [ "${RPC_METHODS[0]}" = "*" ]; then
        if ! may_ask_for_every_method "$app"; then
            echo "$app cannot ask for every Bitcoin RPC method: only built-in apps can" >&2
            return 1
        fi
        RPC_ALL_METHODS=1
    else
        for value in "${RPC_METHODS[@]}"; do
            if [[ ! "$value" =~ ^[a-z0-9]+$ ]]; then
                echo "Invalid Bitcoin RPC method for $app: $value" >&2
                return 1
            fi
        done
    fi
    for value in "${LND_PERMISSIONS[@]}"; do
        if [[ ! "$value" =~ ^(uri:/[A-Za-z0-9_.]+/[A-Za-z0-9_]+|[a-z]+:[a-z]+)$ ]]; then
            echo "Invalid LND permission for $app: $value" >&2
            return 1
        fi
    done
}

app_dir() {
    echo "$APP_CREDENTIALS_DIR/$1"
}

# The folder is root's, so only root adds, replaces or removes the files in it. Each file
# belongs to the app's user, or to root until that user exists.
make_app_dir() {
    local dir
    dir=$(app_dir "$1")
    install -d -m 755 -o root -g root "$(dirname "$APP_CREDENTIALS_DIR")" "$APP_CREDENTIALS_DIR" || return 1
    if [ -L "$dir" ] || { [ -e "$dir" ] && [ "$(stat -c %u "$dir")" != "0" ]; }; then
        rm -rf "$dir"
    fi
    install -d -m 755 -o root -g root "$dir"
}

file_owner() {
    if id -u "$LINUX_USER" > /dev/null 2>&1; then
        echo "$LINUX_USER"
    else
        echo root
    fi
}

set_file_owner() {
    local owner
    owner=$(file_owner)
    chown "$owner:$owner" "$1"
    chmod 600 "$1"
}

# The start script of an app with access_account (BTCPay Server) runs as root and gives it its macaroon
set_lnd_macaroon_owner() {
    if [ "$MACAROON_FOR_ROOT" = "true" ]; then
        chown root:root "$1"
        chmod 600 "$1"
    else
        set_file_owner "$1"
    fi
}

# Names of the apps that ask for a Bitcoin RPC login, installed or not
bitcoin_rpc_apps() {
    local dir name
    {
        jq -r '.[] | select((.bitcoin_rpc_methods // []) != []) | .short_name' "$BUILTIN_APPS_FILE"
        for dir in "$APPS_DIR"/*/; do
            name=$(basename "$dir")
            if [ -f "$dir$name.json" ]; then
                jq -r --arg app "$name" 'select((.bitcoin_rpc_methods // []) != []) | $app' "$dir$name.json"
            fi
        done
    } | sort -u
}

# Makes the app's Bitcoin RPC password. One that belongs to the app's user is kept, so a running
# app keeps working when Bitcoin restarts. Any other is replaced: it is root's, from before the
# app's first start or since it was uninstalled, or it was made for another user.
make_bitcoin_rpc_password() {
    local file tmp
    file="$(app_dir "$1")/bitcoin_rpc_password"
    if [ -s "$file" ] && [ ! -L "$file" ] && [ "$(stat -c %U "$file")" = "$LINUX_USER" ]; then
        return 0
    fi
    tmp="$file.tmp"
    rm -f "$tmp"
    install -m 600 -o root -g root /dev/null "$tmp" || return 1
    < /dev/urandom tr -dc A-Za-z0-9 | head -c 32 > "$tmp"
    echo "" >> "$tmp"
    if [ "$(wc -c < "$tmp")" != "33" ]; then
        rm -f "$tmp"
        return 1
    fi
    mv -f "$tmp" "$file"
}

# Writes the app's Bitcoin RPC login as environment variables, from its password file. The file
# is root's, like every file a service loads with EnvironmentFile=.
write_bitcoin_rpc_env() {
    local app="$1" dir password tmp
    dir=$(app_dir "$app")
    password=$(head -n 1 "$dir/bitcoin_rpc_password")
    tmp="$dir/bitcoin_rpc.env.tmp"
    rm -rf "$tmp"
    if [[ ! "$password" =~ ^[A-Za-z0-9]+$ ]] || ! install -m 600 -o root -g root /dev/null "$tmp"; then
        rm -f "$dir/bitcoin_rpc.env"
        return 1
    fi
    {
        echo "BTC_RPC_USER=$app"
        echo "BTC_RPC_PASSWORD=$password"
        echo "BTC_RPC_HOST=127.0.0.1"
        echo "BTC_RPC_PORT=8332"
        echo "BTC_RPC_PROTOCOL=http"
    } > "$tmp"
    mv -fT "$tmp" "$dir/bitcoin_rpc.env"
}

# Prints the line that limits an app's Bitcoin RPC login to its methods. An app that asks for
# every method has none. load_app comes first.
bitcoin_rpc_whitelist_line() {
    if [ "$RPC_ALL_METHODS" != "1" ]; then
        echo "rpcwhitelist=$1:$(IFS=,; echo "${RPC_METHODS[*]}")"
    fi
}

# Prints the config lines of an app's Bitcoin RPC login: the login, then its list of methods
# unless the app asks for every method. Prints nothing when either is not as expected, since a
# login without its list could call every method.
bitcoin_rpc_lines() {
    local app="$1" auth whitelist
    load_app "$app" || return 1
    # A method list applies to every login with the same name, so the app's name cannot be
    # one that is taken: MyNode's login, Bitcoin's cookie, or a login in the user's own config
    if [ "$app" = "mynode" ] || [ "$app" = "__cookie__" ] || grep -qE "^[[:space:]]*(rpcauth=$app:|rpcuser=$app[[:space:]]*\$)" "$BITCOIN_CONF"; then
        echo "$app cannot have a Bitcoin RPC login: bitcoin.conf has a login with that name" >&2
        return 1
    fi
    if [ ${#RPC_METHODS[@]} -eq 0 ]; then
        return 1
    fi
    make_app_dir "$app" || return 1
    # Older versions gave it to another user, and the app may be off now
    if [ "$MACAROON_FOR_ROOT" = "true" ] && [ -f "$(app_dir "$app")/lnd.macaroon" ]; then
        set_lnd_macaroon_owner "$(app_dir "$app")/lnd.macaroon"
    fi
    make_bitcoin_rpc_password "$app" || return 1
    # The password is read from stdin, never from the command line
    auth=$(python3 -I /usr/bin/gen_rpcauth.py "$app" - < "$(app_dir "$app")/bitcoin_rpc_password")
    if [[ ! "$auth" =~ ^rpcauth=$app:[0-9a-f]{32}\$[0-9a-f]{64}$ ]]; then
        return 1
    fi
    if [ "$RPC_ALL_METHODS" = "1" ]; then
        echo "$auth"
        return 0
    fi
    whitelist=$(bitcoin_rpc_whitelist_line "$app")
    if [[ ! "$whitelist" =~ ^rpcwhitelist=$app:[a-z0-9]+(,[a-z0-9]+)*$ ]]; then
        return 1
    fi
    echo "$auth"
    echo "$whitelist"
}

# Checks the file of app logins before it is used: every login has its list of methods, and
# only the apps that ask for every method, and may, have none
bitcoin_rpc_file_ok() {
    local file="$1" all_methods_apps name lists
    [ -f "$file" ] && [ ! -L "$file" ] || return 1
    [ "$(grep -cx 'rpcwhitelistdefault=0' "$file")" = "1" ] || return 1
    [ "$(grep -cvE '^(#.*|rpcwhitelistdefault=0|rpcauth=[a-z0-9_]+:[0-9a-f]{32}\$[0-9a-f]{64}|rpcwhitelist=[a-z0-9_]+:[a-z0-9]+(,[a-z0-9]+)*)$' "$file")" = "0" ] || return 1
    [ -z "$(sed -n 's/^rpc\(auth\|whitelist\)=\([a-z0-9_]*\):.*/\1 \2/p' "$file" | sort | uniq -d)" ] || return 1
    all_methods_apps=$(jq -r '.[] | select(.bitcoin_rpc_methods == ["*"]) | .short_name' "$BUILTIN_APPS_FILE") || return 1
    for name in $ALL_RPC_METHODS_APPS; do
        if [ "$(jq -c '.bitcoin_rpc_methods' "$APPS_DIR/$name/$name.json" 2> /dev/null)" = '["*"]' ]; then
            all_methods_apps+=$'\n'"$name"
        fi
    done
    while read -r name; do
        lists=$(grep -c "^rpcwhitelist=$name:" "$file")
        if grep -qxF "$name" <<< "$all_methods_apps"; then
            [ "$lists" = "0" ] || return 1
        else
            [ "$lists" = "1" ] || return 1
        fi
    done < <(sed -n 's/^rpcauth=\([a-z0-9_]*\):.*/\1/p' "$file")
    while read -r name; do
        grep -q "^rpcauth=$name:" "$file" || return 1
    done < <(sed -n 's/^rpcwhitelist=\([a-z0-9_]*\):.*/\1/p' "$file")
    return 0
}

# Writes the Bitcoin RPC logins of every app to their own file and makes BITCOIN_CONF include
# it. Every app that asks for a login gets one, installed or not, since bitcoind only reads
# logins when it starts. bitcoind does not start when an included file is missing or has a
# login it cannot read, so the file is checked before it replaces the one before, and the
# include line is only added when the file is there.
bitcoin_rpc_config() {
    local app lines work tmp
    if [ ! -f "$BITCOIN_CONF" ]; then
        echo "$BITCOIN_CONF is missing" >&2
        return 1
    fi
    work=$(mktemp -d) || return 1

    # An environment file that is not root's was written by an older MyNode. The app's next
    # start writes it again.
    find "$APP_CREDENTIALS_DIR" -mindepth 2 -maxdepth 2 -name bitcoin_rpc.env ! -user root -delete 2> /dev/null

    # Take out an include line from before. One can also come from a custom config that was
    # saved from the running one, where a browser ends each line with a carriage return.
    awk -v line="includeconf=$BITCOIN_APP_RPC_CONF" \
        '{ t = $0; gsub(/^[ \t\r]+|[ \t\r]+$/, "", t); if (t != line) print }' "$BITCOIN_CONF" > "$work/bitcoin.conf"
    if ! cmp -s "$work/bitcoin.conf" "$BITCOIN_CONF"; then
        cat "$work/bitcoin.conf" > "$BITCOIN_CONF"
    fi

    tmp="$BITCOIN_APP_RPC_CONF.tmp"
    rm -rf "$tmp"
    if install -d -m 755 -o root -g root "$(dirname "$BITCOIN_APP_RPC_CONF")" && install -m 600 -o root -g root /dev/null "$tmp"; then
        {
            echo "# Bitcoin RPC logins for apps, each limited to the methods in bitcoin_rpc_methods of its app JSON."
            echo "# A login without a list of methods belongs to one of the few apps that may ask for every method."
            echo "# MyNode writes this file every time Bitcoin starts. Changes made here are lost."
            # Logins that are not listed here, like MyNode's own, keep every method
            echo "rpcwhitelistdefault=0"
            while read -r app; do
                if lines=$(bitcoin_rpc_lines "$app") && [ -n "$lines" ]; then
                    echo "$lines"
                else
                    echo "No Bitcoin RPC login was made for $app" >&2
                fi
            done < <(bitcoin_rpc_apps)
        } > "$tmp"
        # It has no passwords, only what bitcoind checks them with
        if bitcoin_rpc_file_ok "$tmp" && chmod 644 "$tmp"; then
            mv -fT "$tmp" "$BITCOIN_APP_RPC_CONF"
        else
            echo "The Bitcoin RPC logins of apps could not be written" >&2
            rm -rf "$tmp"
        fi
    fi

    # First in the file, ahead of any [section] header of a custom config
    if [ -f "$BITCOIN_APP_RPC_CONF" ] && [ ! -L "$BITCOIN_APP_RPC_CONF" ]; then
        { echo "includeconf=$BITCOIN_APP_RPC_CONF"; cat "$work/bitcoin.conf"; } > "$work/bitcoin.conf.new"
        cat "$work/bitcoin.conf.new" > "$BITCOIN_CONF"
    fi
    rm -rf "$work"
}

# Each app's macaroons have their own root key ID: 0x6d796e6f00000000 ("myno"), well away from
# IDs a user might pick, plus a number made from the app's name
lnd_root_key_id() {
    case "$1" in
        # The IDs these apps had before
        lnbits)      echo 7888457645336559617 ;;
        sphinxrelay) echo 7888457645336559618 ;;
        albyhub)     echo 7888457645336559619 ;;
        *)           echo $(( 7888457645336559616 + $(printf '%s' "$1" | cksum | cut -d' ' -f1) )) ;;
    esac
}

lncli_cmd() {
    local network=mainnet
    if [ -f $IS_TESTNET_ENABLED_FILE ]; then
        network=testnet
    fi
    /usr/bin/mynode_run_as_user.sh lnd lncli --network=$network --lnddir /mnt/hdd/mynode/lnd "$@"
}

# Bakes the app's macaroon. The old root key is deleted first, which revokes every macaroon
# baked for the app before, including ones baked with an older permission list. LND must be
# running with its wallet unlocked.
bake_lnd_macaroon() {
    local app="$1" id file tmp
    id=$(lnd_root_key_id "$app")
    file="$(app_dir "$app")/lnd.macaroon"
    tmp="$file.tmp"
    rm -f "$tmp"
    if ! lncli_cmd deletemacaroonid "$id" > /dev/null; then
        echo "Failed to revoke the old $app macaroon" >&2
        return 1
    fi
    # Without --save_to it is printed in hex
    lncli_cmd bakemacaroon --root_key_id "$id" "${LND_PERMISSIONS[@]}" | \
        python3 -I -c 'import sys; sys.stdout.buffer.write(bytes.fromhex(sys.stdin.read()))' > "$tmp"
    if [ ! -s "$tmp" ]; then
        rm -f "$tmp"
        echo "Failed to create $app macaroon" >&2
        return 1
    fi
    set_lnd_macaroon_owner "$tmp"
    mv -f "$tmp" "$file"
}

copy_loop_macaroon() {
    local file network=mainnet
    file="$(app_dir "$1")/loop.macaroon"
    if [ -f $IS_TESTNET_ENABLED_FILE ]; then
        network=testnet
    fi
    rm -f "$file" "$file.tmp"
    # The folder is not root's, so only a file of a sensible size counts
    if dd if="/mnt/hdd/mynode/loop/$network/loop.macaroon" iflag=nofollow,nonblock bs=64k count=1 status=none \
          > "$file.tmp" 2> /dev/null && [ -s "$file.tmp" ]; then
        set_file_owner "$file.tmp"
        mv -f "$file.tmp" "$file"
    else
        rm -f "$file.tmp"
        echo "Loop has no macaroon yet, so $1 starts without it" >&2
    fi
}

prepare() {
    local app="$1" dir
    load_app "$app" || return 1
    make_app_dir "$app" || return 1
    dir=$(app_dir "$app")

    if [ ${#RPC_METHODS[@]} -gt 0 ]; then
        if [ ! -s "$dir/bitcoin_rpc_password" ] || ! grep -q "^rpcauth=$app:" "$BITCOIN_APP_RPC_CONF" 2> /dev/null; then
            echo "$app has no Bitcoin RPC login yet. Logins are made when Bitcoin starts: restart the device." >&2
            return 1
        fi
        # Made for the user the app ran as before. Bitcoin's next start replaces it.
        if [ "$(stat -c %u "$dir/bitcoin_rpc_password")" != "0" ] && \
           [ "$(stat -c %U "$dir/bitcoin_rpc_password")" != "$LINUX_USER" ]; then
            echo "$app runs as another user now and gets a new Bitcoin RPC login: restart the device." >&2
            return 1
        fi
        if [ "$(grep "^rpcwhitelist=$app:" "$BITCOIN_APP_RPC_CONF")" != "$(bitcoin_rpc_whitelist_line "$app")" ]; then
            echo "The Bitcoin RPC methods of $app have changed. Its login gets the new list when the device restarts." >&2
        fi
        set_file_owner "$dir/bitcoin_rpc_password"
        write_bitcoin_rpc_env "$app" || return 1
    else
        rm -f "$dir/bitcoin_rpc_password" "$dir/bitcoin_rpc.env"
    fi

    if [ ${#LND_PERMISSIONS[@]} -gt 0 ]; then
        bake_lnd_macaroon "$app" || return 1
        # Macaroons were kept in LND's folder before
        rm -f "/mnt/hdd/mynode/lnd/$app.macaroon"
    else
        rm -f "$dir/lnd.macaroon"
    fi

    if [ "$LOOP_MACAROON" = "true" ]; then
        copy_loop_macaroon "$app"
    else
        rm -f "$dir/loop.macaroon"
    fi
}

remove() {
    local app="$1" dir
    load_app "$app" || return 1
    dir=$(app_dir "$app")
    if [ ${#LND_PERMISSIONS[@]} -gt 0 ]; then
        lncli_cmd deletemacaroonid "$(lnd_root_key_id "$app")" > /dev/null || \
            echo "Could not revoke the $app macaroon; LND may not be running" >&2
        rm -f "/mnt/hdd/mynode/lnd/$app.macaroon"
    fi
    if [ ${#RPC_METHODS[@]} -gt 0 ] && [ -f "$dir/bitcoin_rpc_password" ] && [ ! -L "$dir/bitcoin_rpc_password" ]; then
        # Bitcoin keeps the login until it restarts, so the password goes back to root: the app
        # works straight away if it is installed again, and Bitcoin's next start replaces it
        rm -f "$dir/lnd.macaroon" "$dir/loop.macaroon" "$dir/bitcoin_rpc.env"
        chown root:root "$dir/bitcoin_rpc_password"
        chmod 600 "$dir/bitcoin_rpc_password"
    else
        rm -rf "$dir"
    fi
}

if [ "$(id -u)" != "0" ]; then
    echo "mynode_app_credentials.sh must run as root" >&2
    exit 1
fi
# Folders are made and removed under this path, so it has to be a full one
if [[ "$APP_CREDENTIALS_DIR" != /*/* ]]; then
    echo "APP_CREDENTIALS_DIR is not set in mynode_config.sh" >&2
    exit 1
fi

# One run at a time. Bitcoin's start replaces a password that is not yet the app user's, and an
# app starting at the same moment could be handed the old one. The lock is in a folder only root
# can write to, and a run goes on without it rather than hold up Bitcoin or an app.
if { exec 9> "$MYNODE_RUN_DIR/app_credentials.lock"; } 2> /dev/null; then
    flock -w 120 9 || echo "mynode_app_credentials.sh: went on without its lock" >&2
fi

case "$1" in
    prepare)
        prepare "$2" || exit 1
        ;;
    remove)
        remove "$2" || exit 1
        ;;
    bitcoin_rpc_config)
        BITCOIN_CONF="$2"
        bitcoin_rpc_config || exit 1
        ;;
    *)
        echo "Usage: mynode_app_credentials.sh prepare <app> | remove <app> | bitcoin_rpc_config <file>" >&2
        exit 1
        ;;
esac

exit 0
