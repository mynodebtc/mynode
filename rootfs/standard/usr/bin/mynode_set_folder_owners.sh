#!/bin/bash

# Sets the owners of MyNode's folders. Settings, certificates and installed programs are root's, and
# so are the folders above them. The bitcoin and lnd users have folders of their own in /home/bitcoin
# and /mnt/hdd/mynode, but do not make new ones there.
#
# Runs at every startup, before the drive is mounted (from mynode_initialize_users.sh) and after, and
# during upgrades.

source /usr/share/mynode/mynode_config.sh
source /usr/share/mynode/mynode_functions.sh

BITCOIN_HOME=/home/bitcoin
LND_HOME=/home/lnd

# Only the folder itself, not what is in it
set_top_folder_owner() {
    if [ -d "$1" ]; then
        chown root:root "$1"
        chmod 755 "$1"
    fi
}

set_settings_folder_owner() {
    if [ -d "$1" ]; then
        chown -Rh root:root "$1"
        find "$1" ! -type l -perm /022 -exec chmod go-w {} +
        set_private_settings_owner "$1"
        for name in .btcrpcpw .btcrpc_environment; do
            if [ -f "$1/$name" ]; then
                chmod 600 "$1/$name"
            fi
        done
    fi
}

# The lnd user reads a few settings that other users do not (set_private_settings_owner)
groupadd -r -f $MYNODE_PRIVATE_GROUP
if ! id -nG lnd | tr ' ' '\n' | grep -qx $MYNODE_PRIVATE_GROUP; then
    adduser lnd $MYNODE_PRIVATE_GROUP
fi
if id -nG bitcoin | tr ' ' '\n' | grep -qx $MYNODE_PRIVATE_GROUP; then
    deluser bitcoin $MYNODE_PRIVATE_GROUP
fi

set_top_folder_owner /opt/mynode
set_top_folder_owner $BITCOIN_HOME
mkdir -p $BITCOIN_HOME/.mynode
set_settings_folder_owner $BITCOIN_HOME/.mynode

# Folders the bitcoin user's programs keep files in
for name in .cache .config .local; do
    if [ ! -e "$BITCOIN_HOME/$name" ] && [ ! -L "$BITCOIN_HOME/$name" ]; then
        install -d -m 755 -o bitcoin -g bitcoin "$BITCOIN_HOME/$name"
    fi
done

# Folders of the lnd user that stay in /home/bitcoin: LiT's Taproot Assets data (.tapd) and the
# channel backup (lnd_backup). mynode_startup.sh sets the owner of ones that are already there,
# since LiT can be running during an upgrade.
for name in .tapd lnd_backup; do
    if [ ! -e "$BITCOIN_HOME/$name" ] && [ ! -L "$BITCOIN_HOME/$name" ]; then
        install -d -m 755 -o lnd -g lnd "$BITCOIN_HOME/$name"
    fi
done
if [ ! -L $BITCOIN_HOME/.tapd ]; then
    chmod 700 $BITCOIN_HOME/.tapd
fi

# The lnd user's home folder is root's and only has links to its folders, where LND, Loop, Pool and
# LiT look for their files
mkdir -p $LND_HOME
set_top_folder_owner $LND_HOME
for name in lnd loop pool lit faraday; do
    ln -sfn /mnt/hdd/mynode/$name $LND_HOME/.$name
done
ln -sfn $BITCOIN_HOME/.tapd $LND_HOME/.tapd

set_top_folder_owner /mnt/hdd
if [ -f /mnt/hdd/.mynode ]; then
    mkdir -p /mnt/hdd/mynode/settings
    set_top_folder_owner /mnt/hdd/mynode
    set_settings_folder_owner /mnt/hdd/mynode/settings
fi

exit 0
