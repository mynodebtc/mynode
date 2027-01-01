#!/bin/bash

function should_install_app {
    if [ -f /home/bitcoin/.mynode/install_${1} ]; then
       return 0
    fi
    if [ -f /mnt/hdd/mynode/settings/install_${1} ]; then
       return 0
    fi
    return 1
}

function settings_file_exists {
    if [ -f /home/bitcoin/.mynode/${1} ]; then
       return 0
    fi
    if [ -f /mnt/hdd/mynode/settings/${1} ]; then
       return 0
    fi
    return 1
}

# Settings that services running as the lnd user read, and other users do not. Takes the settings
# folder they are in.
function set_private_settings_owner {
    local name
    for name in .product_key .premium_plus_token .lndpw .litpw; do
        if [ -f "$1/$name" ]; then
            chown root:$MYNODE_PRIVATE_GROUP "$1/$name"
            chmod 640 "$1/$name"
        fi
    done
    # The owner's own configs, which only root reads
    for name in bitcoin_custom.conf bitcoin_pre_config.conf bitcoin_post_config.conf bitcoin_extra_config.conf \
                lnd_custom.conf lnd_extra_config.conf lit_custom.conf; do
        if [ -f "$1/$name" ]; then
            chmod 600 "$1/$name"
        fi
    done
}

# Gives a folder and everything in it to the lnd user, unless it already has all of it. A link is
# only followed to a folder of that user, or of the bitcoin user, who had these folders before.
function set_lnd_folder_owner {
    local folder
    folder=$(readlink -f "$1") || return 0
    if [ ! -d "$folder" ]; then
        return 0
    fi
    if [ -L "$1" ] && [[ ! "$(stat -c %U "$folder")" =~ ^(bitcoin|lnd)$ ]]; then
        return 0
    fi
    if [ -n "$(find "$folder" \( ! -user lnd -o ! -group lnd \) -print -quit)" ]; then
        chown -Rh lnd:lnd "$folder" || true
    fi
    return 0
}

# Selects the version of iptables that MyNode, ufw and Docker use. Debian 13 uses nftables, and so do
# older releases on a kernel without the legacy tables (Raspberry Pi kernels from 6.18 have none).
function select_iptables_version {
    local version=legacy
    if [ "${DEBIAN_VERSION%%.*}" -ge 13 ] || ! iptables-legacy -w -t filter -S > /dev/null 2>&1; then
        version=nft
    fi
    update-alternatives --set iptables /usr/sbin/iptables-$version || true
    update-alternatives --set ip6tables /usr/sbin/ip6tables-$version || true
}

function is_service_enabled {
    systemctl is-enabled "$1" > /dev/null 2>&1
}

# Prints why BTCPay Server can't run on this device, or nothing when it can: it needs a 64-bit
# device on Debian 11 or newer. A Debian version that can't be read counts as new enough.
# Uses IS_32_BIT and DEBIAN_VERSION from mynode_device_info.sh.
function get_btcpayserver_block_reason {
    local debian_major="${DEBIAN_VERSION%%.*}"
    if [ "$IS_32_BIT" = "1" ]; then
        echo "Requires a 64-bit device"
    elif [[ "$debian_major" =~ ^[0-9]+$ ]] && [ "$debian_major" -lt 11 ]; then
        echo "Requires Debian 11+"
    fi
    return 0
}

# The same for Mempool, which needs a 64-bit device
function get_mempool_block_reason {
    if [ "$IS_32_BIT" = "1" ]; then
        echo "Requires a 64-bit device"
    fi
    return 0
}

# Stops Tailscale's own service when the app is turned off. It is left alone while it is connected,
# or its state can't be read: someone may use Tailscale without the app.
function stop_unused_tailscaled {
    local state
    if is_service_enabled tailscale || ! is_service_enabled tailscaled; then
        return 0
    fi
    for _ in $(seq 1 10); do
        state=$(timeout 5 tailscale status --json 2> /dev/null | jq -r '.BackendState' 2> /dev/null) || true
        if [ "$state" = "Stopped" ] || [ "$state" = "NeedsLogin" ]; then
            systemctl disable --now tailscaled || true
            return 0
        elif [ "$state" = "Running" ]; then
            return 0
        fi
        sleep 1
    done
    return 0
}

# Keep the daily apt jobs (automatic OS security updates) from starting while MyNode
# uses apt, and wait for a run that already started to finish. The timers start again
# on the next boot (see mynode_unattended_upgrades.sh).
function pause_automatic_os_updates {
    systemctl stop apt-daily.timer apt-daily-upgrade.timer > /dev/null 2>&1 || true
    for i in $(seq 1 120); do
        # These are oneshot services, so they are "activating" (not "active") while running
        if ! systemctl show -p ActiveState --value apt-daily.service apt-daily-upgrade.service 2>/dev/null | grep -qxE "activating|active|deactivating"; then
            return 0
        fi
        echo "Waiting for automatic OS updates to finish..."
        sleep 10
    done
    return 0
}

# Runs "apt-get <options> update", trying twice. A single broken third-party repo (one that moved,
# was removed or changed its signing key) makes apt-get update fail even though the other package
# lists were updated, so a failure is not fatal: the errors are saved to APT_UPDATE_ERROR_FILE for the
# Status and Settings pages, and the file is removed after a clean update.
APT_UPDATE_ERROR_FILE="/mnt/hdd/mynode/settings/apt_update_error"
function apt_get_update {
    local output_file
    local rc=0
    local attempt
    output_file=$(mktemp)
    for attempt in 1 2; do
        apt-get "$@" update --allow-releaseinfo-change > "$output_file" 2>&1 && rc=0 || rc=$?
        cat "$output_file"
        if [ $rc -eq 0 ]; then
            rm -f "$APT_UPDATE_ERROR_FILE" "$output_file"
            return 0
        fi
    done

    # Keep the errors (and the lines under them, like "404  Not Found"), not the full output
    mkdir -p "$(dirname "$APT_UPDATE_ERROR_FILE")"
    if ! grep -E "^(E:|Err:)|^ +[0-9]{3} " "$output_file" > "$APT_UPDATE_ERROR_FILE"; then
        tail -n 20 "$output_file" > "$APT_UPDATE_ERROR_FILE"
    fi
    rm -f "$output_file"
    echo "WARNING: apt-get update failed (exit $rc). Continuing with the package lists that did update."
    return 0
}

function skip_base_upgrades {
    if [ -f /run/mynode/skip_base_upgrades ]; then
        return 0
    fi
    return 1
}

function has_app_python() {
    [ "$IS_64_BIT" = "1" ] && mynode-uv python find $APP_PYTHON_MINOR_VERSION > /dev/null 2>&1
}

function venv_uses_app_python() {
    grep -q "^home = /usr/local/lib/mynode/python/" "$1/pyvenv.cfg" 2>/dev/null
}

function build_root_venv() {
    # Build the venv /usr/local/lib/mynode/venv/<name> on the Python for apps, from
    # /usr/share/mynode/venvs/<name>.lock (and <name>.pth when there is one), and check it by
    # running the Python in $2. Root-owned, for tools that run as root or admin.
    # Each build gets its own folder, named after its files, and venv/<name> is a link switched to
    # it only after the check passes: a failed build changes nothing, and running processes keep
    # their files. remove_unused_root_venvs removes the old folders at startup.
    local name="$1"
    local root=/usr/local/lib/mynode/venv
    local lock="/usr/share/mynode/venvs/$name.lock"
    local pth="/usr/share/mynode/venvs/$name.pth"
    local hash=$(cat "$lock" "$pth" 2>/dev/null | sha256sum | cut -c1-12)
    local dir="$name-$hash-py$APP_PYTHON_MINOR_VERSION"
    local check="$2"
    if [ -f "$pth" ]; then
        check="$check; import sys; assert all(p in sys.path for p in open('$pth').read().split())"
    fi

    install -d -m 0755 -o root -g root $root
    if ! (cd / && "$root/$dir/bin/python" -I -c "$check") > /dev/null 2>&1; then
        rm -rf "$root/$dir"
        if ! mynode-uv venv --python $APP_PYTHON_MINOR_VERSION "$root/$dir" || \
           ! mynode-uv pip install --require-hashes --python "$root/$dir/bin/python" -r "$lock"; then
            rm -rf "$root/$dir"
            return 1
        fi
        if [ -f "$pth" ]; then
            cp "$pth" "$root/$dir/lib/python$APP_PYTHON_MINOR_VERSION/site-packages/"
        fi
        if ! (cd / && "$root/$dir/bin/python" -I -c "$check"); then
            echo "ERROR: The $name venv failed its check"
            rm -rf "$root/$dir"
            return 1
        fi
    fi

    # Venvs built before they had their own folders are real folders here
    if [ -d "$root/$name" ] && [ ! -L "$root/$name" ]; then
        rm -rf "$root/$name-legacy"
        mv -T "$root/$name" "$root/$name-legacy"
    fi
    ln -sfn "$dir" "$root/.$name.new"
    mv -T "$root/.$name.new" "$root/$name"
}

function build_www_venv() {
    # The venv for the web UI and MyNode's own scripts (see mynode-python)
    build_root_venv www "import flask, pam, bcrypt, qrcode, PIL, psutil, pyudev, inotify_simple, prometheus_client, bitcoinrpc, requests, socks; from systemd import journal"
}

function remove_unused_root_venvs() {
    # Remove the venv folders build_root_venv left behind, keeping the ones the links point at.
    # Run at startup, when nothing still runs from them.
    local root=/usr/local/lib/mynode/venv
    local link
    local dir
    for link in $root/*; do
        [ -L "$link" ] && [ -e "$link" ] || continue
        local name=$(basename "$link")
        local current=$(readlink "$link")
        for dir in "$link"-*; do
            [ -d "$dir" ] && [ ! -L "$dir" ] || continue
            [ "$(basename "$dir")" != "$current" ] || continue
            if [[ "$(basename "$dir")" =~ ^$name-([0-9a-f]{12}-py[0-9.]+|legacy)$ ]]; then
                rm -rf "$dir"
            fi
        done
    done
}

function remove_old_app_pythons() {
    # Remove other patch versions of the Python for apps, once APP_PYTHON_VERSION is installed.
    # Run at startup: running processes use the patch version they started with.
    local dir
    local ver
    ls -d /usr/local/lib/mynode/python/cpython-$APP_PYTHON_VERSION-linux-* > /dev/null 2>&1 || return 0
    for dir in /usr/local/lib/mynode/python/cpython-$APP_PYTHON_MINOR_VERSION.*-linux-*; do
        [ -d "$dir" ] || continue
        ver=$(basename $dir | cut -d- -f2)
        if [ "$ver" != "$APP_PYTHON_VERSION" ]; then
            mynode-uv python uninstall $ver || true
        fi
    done
}

function generate_app_password() {
    # Letters and digits only, so the password copies with a double-click
    /usr/bin/mynode-python -I -c 'import secrets, string; a = string.ascii_letters + string.digits; print("".join(secrets.choice(a) for i in range(24)))'
}

function has_app_password() {
    [ -s "/mnt/hdd/mynode/${1}/.app_password" ]
}

# Firewall rules the VPN needs: NAT for its clients and forwarding from its interface.
# Run every time the VPN starts, since /etc/ufw is on the OS disk but the VPN config can be
# restored from the drive, and the network device can change.
function configure_vpn_firewall() {
    local vpn_net="10.8.0.0/24"
    local rules_changed=0
    local dev

    if ! command -v ufw > /dev/null; then
        echo "ERROR: ufw is not installed, cannot set up the VPN firewall rules"
        return 1
    fi

    dev=$(ip route get 8.8.8.8 | awk '{for(i=1;i<=NF;i++)if($i~/dev/)print $(i+1)}')
    if [ -z "$dev" ]; then
        echo "ERROR: no default route, cannot set up the VPN firewall rules"
        return 1
    fi

    # NAT for VPN clients, in ufw's before.rules. Update the device in an existing rule
    # (including one added by an older VPN setup), or add a new block.
    if grep -q -E -- "-s ${vpn_net} -o [^ ]+ -j MASQUERADE" /etc/ufw/before.rules; then
        if ! grep -q -- "-s ${vpn_net} -o ${dev} -j MASQUERADE" /etc/ufw/before.rules; then
            sed -i -E "s#(-s ${vpn_net} -o )[^ ]+( -j MASQUERADE)#\1${dev}\2#" /etc/ufw/before.rules
            rules_changed=1
        fi
    else
        sed -i "/delete these required/i # MyNode VPN NAT\n*nat\n:POSTROUTING ACCEPT [0:0]\n-A POSTROUTING -s ${vpn_net} -o ${dev} -j MASQUERADE\nCOMMIT\n" /etc/ufw/before.rules
        rules_changed=1
    fi

    # Forwarding for VPN clients (ufw's default forward policy is to drop)
    if ! grep -q -- "-i tun0" /etc/ufw/user.rules; then
        ufw route allow in on tun0 from ${vpn_net} comment 'allow VPN clients'
    fi

    sysctl -q -w net.ipv4.ip_forward=1

    if [ $rules_changed = 1 ] && ufw status | grep -q "Status: active"; then
        ufw reload
    fi
}

function save_app_default_password() {
    # Record the login password MyNode set for an app, so the app page can show it.
    # Stored in the app's storage folder, which is owned by the app's user.
    # Always a new file: noclobber does not write to one that is there.
    local file="/mnt/hdd/mynode/${1}/.app_password"
    rm -f "$file"
    (umask 077; set -o noclobber; printf '%s\n' "$2" > "$file")
    # When written as root, keep it readable by pre-start scripts that run as the app's user
    if [ "$(id -u)" = "0" ]; then
        chown -h --reference="/mnt/hdd/mynode/${1}" "$file"
    fi
}

# Saved in place of the password once the user has set their own, so MyNode stops managing
# it. Must match APP_PASSWORD_USER_SET in application_info.py.
APP_PASSWORD_USER_SET="User configured (not managed by MyNode)"

function save_app_password_user_set() {
    save_app_default_password "$1" "$APP_PASSWORD_USER_SET"
}

function is_app_password_user_set() {
    # Keep the saved password out of traced logs
    grep -qsxF -- "$APP_PASSWORD_USER_SET" "/mnt/hdd/mynode/${1}/.app_password"
}

function remove_docker_images_by_name() {
    local name="$1"
    local images

    # Capture matches safely; no-match should not be treated as an error.
    images="$(docker images --format '{{.Repository}}:{{.Tag}}' | grep "$name" || true)"

    # Nothing to remove.
    [ -z "$images" ] && return 0

    # Remove all matched images.
    printf '%s\n' "$images" | xargs --no-run-if-empty docker rmi
}