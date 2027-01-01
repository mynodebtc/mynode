#!/bin/bash

source /usr/share/mynode/mynode_device_info.sh

LND_HOME=/home/lnd

# Create any necessary users
useradd -m -s /bin/bash bitcoin || true
useradd -m -s /bin/bash pivpn || true
useradd -m -s /bin/bash joinmarket || true
# Electrum Server's user has no home folder: it only uses /mnt/hdd/mynode/electrs
id -u electrs > /dev/null 2>&1 || useradd -s /bin/bash electrs || true
# BTCPay Server's containers run as this user
id -u btcpayserver > /dev/null 2>&1 || useradd -M -s /usr/sbin/nologin btcpayserver || true
# LND, Loop, Pool and Lightning Terminal share a user. Its home folder is made by
# mynode_set_folder_owners.sh.
id -u lnd > /dev/null 2>&1 || useradd -d $LND_HOME -s /usr/sbin/nologin lnd || true
if [ "$(getent passwd lnd | cut -d: -f6)" != "$LND_HOME" ]; then
    usermod -d $LND_HOME lnd || true
fi

# Setup user folders
"$(dirname "$0")/mynode_set_folder_owners.sh"

# Add users to groups
bitcoin_users="admin"
for bitcoin_user in $bitcoin_users; do
    adduser $bitcoin_user bitcoin
done
lnd_users="admin"
for lnd_user in $lnd_users; do
    adduser $lnd_user lnd
done
# JoinMarket has its own Bitcoin login and starts its own Tor. Only old JoinInBox installs (32-bit
# devices, which MyNode no longer updates) stay in the bitcoin and debian-tor groups.
for group in bitcoin debian-tor; do
    if [ "$IS_32_BIT" = "1" ]; then
        adduser joinmarket $group
    elif id -nG joinmarket 2> /dev/null | tr ' ' '\n' | grep -qx $group; then
        deluser joinmarket $group
    fi
done
docker_users="admin"
for docker_user in $docker_users; do
    adduser $docker_user docker
done
# Older versions also had these in the docker group. Root starts the containers of apps.
old_docker_users="bitcoin mempool"
for old_docker_user in $old_docker_users; do
    if id -nG $old_docker_user 2> /dev/null | tr ' ' '\n' | grep -qx docker; then
        deluser $old_docker_user docker
    fi
done
sudo_users="admin"
for sudo_user in $sudo_users; do
    adduser $sudo_user sudo
done
tor_users="admin lnd"
for tor_user in $tor_users; do
    adduser $tor_user debian-tor
done

# User updates and settings
# Only old JoinInBox installs (32-bit devices, which MyNode no longer updates) still use it
if [ "$IS_32_BIT" = "1" ]; then
    grep "joinmarket" /etc/sudoers || (echo 'joinmarket ALL=(ALL) NOPASSWD:ALL' | EDITOR='tee -a' visudo)
elif grep -q "^joinmarket ALL=(ALL) NOPASSWD:ALL$" /etc/sudoers; then
    SUDOERS_TMP=$(mktemp)
    sed '/^joinmarket ALL=(ALL) NOPASSWD:ALL$/d' /etc/sudoers > $SUDOERS_TMP
    if visudo -c -f $SUDOERS_TMP; then
        install -m 0440 -o root -g root $SUDOERS_TMP /etc/sudoers
    fi
    rm -f $SUDOERS_TMP
fi
# Programs run with sudo get a terminal of their own, as by default since Debian 12. admin starts the apps
# that are used in a terminal without a password, also from scripts. What is typed after an app's command
# can be a key, so it is not in the log.
(umask 337; cat > /etc/sudoers.d/mynode << EOF
Defaults use_pty
Defaults!/usr/bin/mynode-app-docker !syslog
admin ALL=(root) NOPASSWD: /usr/bin/mynode-app-docker terminal *
EOF
)
passwd -l root

# SSH password check (only once the script is installed)
PAM_LINE="auth requisite pam_exec.so quiet expose_authtok /usr/bin/mynode_ssh_check_password.sh"
if [ -x /usr/bin/mynode_ssh_check_password.sh ] && ! grep -qF "$PAM_LINE" /etc/pam.d/sshd; then
    sed -i "0,/^@include common-auth/s||$PAM_LINE\n@include common-auth|" /etc/pam.d/sshd
fi
