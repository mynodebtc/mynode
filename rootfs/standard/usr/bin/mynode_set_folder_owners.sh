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

# Links that were not made by root become files, with what the bitcoin user can read. That user had
# the settings folders up to v0.3.57.
replace_links() {
    local link
    local copy
    find "$1" -type l ! -user root -print0 | while IFS= read -r -d '' link; do
        copy=$(mktemp)
        if [ -f "$link" ] && runuser -u bitcoin -- cat "$link" > "$copy"; then
            install -m 644 -o root -g root "$copy" "$link"
        else
            rm -f "$link"
        fi
        rm -f "$copy"
    done
}

set_settings_folder_owner() {
    if [ -d "$1" ]; then
        replace_links "$1"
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

# The channel backup is the lnd user's. mynode_startup.sh sets the owner of a folder that is already
# there, since LND can be running during an upgrade.
if [ ! -e $BITCOIN_HOME/lnd_backup ] && [ ! -L $BITCOIN_HOME/lnd_backup ]; then
    install -d -m 755 -o lnd -g lnd $BITCOIN_HOME/lnd_backup
fi

# The lnd user's home folder is root's and only has links to its folders, where LND, Loop, Pool and
# LiT look for their files. mynode_move_tapd.sh makes /home/bitcoin/.tapd.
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
