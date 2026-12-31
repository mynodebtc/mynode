#!/bin/bash

set -e
set -x 
shopt -s nullglob

source /usr/share/mynode/mynode_config.sh
source /usr/share/mynode/mynode_functions.sh
source /usr/share/mynode/mynode_app_versions.sh

# Verify FS is mounted as R/W
if [ ! -w / ]; then
    touch /run/mynode/sd_rw_error
    mount -o remount,rw /;
fi

# Improve write times, especially if running off USB flash drive
sudo mount -o remount,noatime /

# Set sticky bit on /tmp
chmod +t /tmp

# Kernel settings
echo "180" > /proc/sys/kernel/hung_task_timeout_secs || true

# Save dmidecode info
dmidecode | grep UUID | cut -d ' ' -f 2 > /run/mynode/dmidecode_serial

# Add some DNS servers to make domain lookup more likely
if settings_file_exists "skip_backup_dns_servers" ; then
    echo '' >> /etc/resolv.conf
    sed -i "s/^.*append domain-name-servers/#append domain-name-servers/g" /etc/dhcp/dhclient.conf || true
else
    needDns=0
    grep "Added at MyNode startup" /etc/resolv.conf || needDns=1
    if [ $needDns = 1 ]; then
        echo '' >> /etc/resolv.conf
        echo '# Added at MyNode startup' >> /etc/resolv.conf
        echo 'nameserver 1.1.1.1' >> /etc/resolv.conf
        echo 'nameserver 208.67.222.222' >> /etc/resolv.conf
        echo 'nameserver 8.8.8.8' >> /etc/resolv.conf
    fi
    sed -i "s/^.*append domain-name-servers .*/append domain-name-servers 1.1.1.1, 208.67.222.222, 8.8.8.8;/g" /etc/dhcp/dhclient.conf || true
fi

# Disable autosuspend for USB drives
if [ -d /sys/bus/usb/devices/ ]; then 
    for dev in /sys/bus/usb/devices/*/power/control; do echo "on" > $dev; done 
fi

# Verify SD card permissions and folders are OK
mkdir -p /home/admin/.config/
chown -R admin:admin /home/admin/.config/


# Expand Root FS
mkdir -p /var/lib/mynode

if [ ! -f /var/lib/mynode/.expanded_rootfs ]; then
    if [ $IS_RASPI -eq 1 ]; then
        raspi-config --expand-rootfs
        touch /var/lib/mynode/.expanded_rootfs 
    fi
    #if [ $IS_ROCK64 = 1 ] || [ $IS_ROCKPRO64 = 1 ] || [ $IS_ROCKPI4 = 1 ]; then
    if [ $IS_ARMBIAN = 1 ]; then
        /usr/lib/armbian/armbian-resize-filesystem start
        touch /var/lib/mynode/.expanded_rootfs 
    fi
    if [ $IS_X86 = 1 ]; then
        X86_ROOT_PARTITION="$(mount | grep ' / ' | cut -d ' ' -f1)"
        X86_DEVICE="$(lsblk -no pkname $X86_ROOT_PARTITION)"
        X86_DEVICE_PATH="/dev/$X86_DEVICE"
        case "$X86_DEVICE" in
            sd* | hd* | vd*)
                # SATA
                X86_PARTITION_NUMBER=$(cat /proc/partitions | grep -c "${X86_DEVICE}[0-9]")
                ;;
            nvme*)
                # NVMe
                X86_PARTITION_NUMBER=$(cat /proc/partitions | grep -c "${X86_DEVICE}p[0-9]")
                ;;            
        esac    
        X86_FDISK_TYPE=$(fdisk -l "$X86_DEVICE_PATH" | grep "Disklabel")
        echo "Root Partition:   $X86_ROOT_PARTITION"
        echo "Root Device:      $X86_DEVICE"
        echo "Root Dev Path:    $X86_DEVICE_PATH"
        echo "Root Partition #: $X86_PARTITION_NUMBER"
        if [[ "$X86_FDISK_TYPE" = *"Disklabel type: gpt"* ]]; then
            if [ "$X86_PARTITION_NUMBER" = "2" ]; then
                sgdisk -e $X86_DEVICE_PATH
                sgdisk -d $X86_PARTITION_NUMBER $X86_DEVICE_PATH
                sgdisk -N $X86_PARTITION_NUMBER $X86_DEVICE_PATH
                partprobe $X86_DEVICE_PATH
                resize2fs $X86_ROOT_PARTITION
                touch /var/lib/mynode/.expanded_rootfs
            else
                echo "Not resizing - Expected 2 partitions, found $X86_PARTITION_NUMBER"
            fi
        else
            echo "Not resizing - Expected GPT partition"
            echo "$X86_FDISK"
        fi
    fi
fi

# Check for USB driver updates early, so a reboot to apply them happens before the web UI is in use.
# The web UI waits for this before asking to change the default password. Checked again once the
# drive is mounted.
/usr/bin/mynode-python /usr/bin/mynode_usb_driver_check.py
touch /run/mynode/.usb_driver_checked

# Memory tests. Save the result of the kernel's test if it ran on this boot. Then run the manual test
# if one was asked for, before the drive mounts and before any service starts. If it found new bad
# RAM, reboot so Linux stays off it.
if [ $IS_X86 = 1 ]; then
    /usr/bin/mynode-python /usr/bin/mynode_memtest.py collect || true
    MEMTEST_RESULT=0
    /usr/bin/mynode-python /usr/bin/mynode_memtest.py manual || MEMTEST_RESULT=$?
    if [ $MEMTEST_RESULT -eq 3 ]; then
        echo "Memory test found bad RAM, rebooting to keep Linux off it"
        sync
        /usr/bin/systemctl reboot
        sleep 600
        exit 1
    fi
fi


# Setup SD Card (if necessary)
mkdir -p /run/tor
mkdir -p /var/run/tor
mkdir -p /home/bitcoin/.mynode/
mkdir -p /home/admin/.bitcoin/
mkdir -p /etc/torrc.d
chown admin:admin /home/admin/.bitcoin/
rm -rf /etc/motd # Remove simple motd for update-motd.d

mkdir -p /mnt/hdd
mkdir -p /mnt/usb_extras

# Add to python path
[ -d /usr/local/lib/python2.7/dist-packages ] && echo "/var/pynode" > /usr/local/lib/python2.7/dist-packages/pynode.pth
[ -d /usr/local/lib/python3.7/site-packages ] && echo "/var/pynode" > /usr/local/lib/python3.7/site-packages/pynode.pth
[ -d /usr/local/lib/python3.8/site-packages ] && echo "/var/pynode" > /usr/local/lib/python3.8/site-packages/pynode.pth

# Remove what upgrades replaced but left for the processes still using it
remove_unused_root_venvs || true
remove_old_app_pythons || true

# Customize logo for resellers
if [ -f /opt/mynode/custom/logo_custom.png ]; then
    cp -f /opt/mynode/custom/logo_custom.png /var/www/mynode/static/images/logo_custom.png 
fi
if [ -f /opt/mynode/custom/logo_dark_custom.png ]; then
    cp -f /opt/mynode/custom/logo_dark_custom.png /var/www/mynode/static/images/logo_dark_custom.png
fi


# Verify we are in a clean state
if [ $IS_X86 = 1 ]; then
    swapoff -a || true
fi
dphys-swapfile swapoff || true
dphys-swapfile uninstall || true
umount /mnt/hdd || true

# Initialize Users (before waiting on the drive, which can take indefinitely)
/usr/bin/mynode_initialize_users.sh

# Regen machine ID and NetworkManager key on fresh installs only (the SSH keys have not been
# made yet), so existing devices keep theirs
if [ ! -f /home/bitcoin/.mynode/.genmachineid ]; then
    if [ ! -f /home/bitcoin/.mynode/.gensshkeys ]; then
        OLD_MACHINE_ID=$(cat /etc/machine-id || true)
        tr -d '-' < /proc/sys/kernel/random/uuid > /etc/machine-id.new
        chmod 444 /etc/machine-id.new
        mv -f /etc/machine-id.new /etc/machine-id
        NEW_MACHINE_ID=$(cat /etc/machine-id)
        rm -f /var/lib/NetworkManager/secret_key

        # journalctl reads the folder named after the machine ID, so move this boot's logs over
        for d in /var/log/journal /run/log/journal; do
            if [ -n "$OLD_MACHINE_ID" ] && [ -d $d/$OLD_MACHINE_ID ] && [ ! -e $d/$NEW_MACHINE_ID ]; then
                mv $d/$OLD_MACHINE_ID $d/$NEW_MACHINE_ID
            fi
        done
        systemctl restart systemd-journald || true
    fi
    touch /home/bitcoin/.mynode/.genmachineid
    sync
fi

# Regen SSH keys (check if force regen or keys are missing / empty)
while [ ! -f /home/bitcoin/.mynode/.gensshkeys ] || 
      [ ! -f /etc/ssh/ssh_host_ecdsa_key.pub ] ||
      [ ! -s /etc/ssh/ssh_host_ecdsa_key.pub ] ||
      [ ! -f /etc/ssh/ssh_host_ed25519_key.pub ] ||
      [ ! -s /etc/ssh/ssh_host_ed25519_key.pub ] ||
      [ ! -f /etc/ssh/ssh_host_rsa_key.pub ] ||
      [ ! -s /etc/ssh/ssh_host_rsa_key.pub ]
do
    sleep 10s
    rm -rf /etc/ssh/ssh_host_*
    dpkg-reconfigure openssh-server
    systemctl restart ssh

    touch /home/bitcoin/.mynode/.gensshkeys
    sync
    sleep 5s
done

# Regen i2pd keys (once per device)
if [ ! -f /home/bitcoin/.mynode/.geni2pdkeys ]; then
    I2PD_ACTIVE=0
    systemctl is-active --quiet i2pd && I2PD_ACTIVE=1
    systemctl stop i2pd || true
    rm -f /var/lib/i2pd/router.keys /var/lib/i2pd/router.info /var/lib/i2pd/ntcp2.keys /var/lib/i2pd/ssu2.keys /var/lib/i2pd/irc-keys.dat
    if [ $I2PD_ACTIVE = 1 ]; then
        systemctl start i2pd || true
    fi
    touch /home/bitcoin/.mynode/.geni2pdkeys
    sync
fi


# Generate MyNode serial number
while [ ! -f /home/bitcoin/.mynode/mynode_serial ] || [ ! -s /home/bitcoin/.mynode/mynode_serial ]
do
    # Generate random serial for backup devices that don't have serial numbers
    sleep 10s
    < /dev/urandom tr -dc a-f0-9 | head -c${1:-16} > /home/bitcoin/.mynode/mynode_serial
    chmod 644 /home/bitcoin/.mynode/mynode_serial
done

# Clone tool was opened
if [ -f /home/bitcoin/open_clone_tool ]; then
    rm -f /home/bitcoin/open_clone_tool
    echo "drive_clone" > $MYNODE_STATUS_FILE
    sync
    while [ 1 ]; do
        /usr/bin/mynode-python /usr/bin/clone_drive.py || true
    done
fi


# Check data drive (only unmounted partitions labeled MyNode, so OS and other drives are left alone)
set +e
FULL_FSCK=0
if [ -f /home/bitcoin/.mynode/full_fsck ]; then
    # Requested from settings - clear first so an interrupted check doesn't repeat every boot
    FULL_FSCK=1
    rm -f /home/bitcoin/.mynode/full_fsck
    sync
fi
if [ ! -f /home/bitcoin/.mynode/skip_fsck ] || [ $FULL_FSCK = 1 ]; then
    touch /run/mynode/repairing_drive
    rm -f /run/mynode/fsck_results
    FSCK_ARGS="-y"
    if [ $FULL_FSCK = 1 ]; then
        FSCK_ARGS="-f -y"
    fi
    for d in /dev/sd*1 /dev/hd*1 /dev/vd*1 /dev/nvme*p1; do
        label=$(blkid -o value -s LABEL $d)
        if [ "${label,,}" != "mynode" ]; then
            continue
        fi
        if findmnt -rn -S $d > /dev/null; then
            echo "Skipping drive $d - mounted"
            continue
        fi
        echo "Repairing drive $d ...";
        echo "Drive: $d" >> /run/mynode/fsck_results
        fsck $FSCK_ARGS $d >> /run/mynode/fsck_results 2>&1
        RC=$?
        echo "" >> /run/mynode/fsck_results
        echo "Code: $RC" >> /run/mynode/fsck_results
        if [ "$RC" -ne 0 ] && [ "$RC" -ne 8 ] ; then
            touch /run/mynode/fsck_error
        fi
    done
    if [ $FULL_FSCK = 1 ]; then
        if [ ! -f /run/mynode/fsck_results ]; then
            echo "No unmounted MyNode drive was found to check." > /run/mynode/fsck_results
        fi
        cp -f /run/mynode/fsck_results /home/bitcoin/.mynode/full_fsck_results
        touch /home/bitcoin/.mynode/full_fsck_notice
        sync
    fi
fi
rm -f /run/mynode/repairing_drive
set -e

# Delay startup for checking drives, etc..
while [ -f /home/bitcoin/.mynode/delay_startup ]; do
    sleep 5s
done

# Custom startup hook - pre-startup
if [ -f /usr/local/bin/mynode_hook_pre_startup.sh ]; then
    /bin/bash /usr/local/bin/mynode_hook_pre_startup.sh || true
fi

# Mount HDD (normal boot, format if necessary)
while [ ! -f /mnt/hdd/.mynode ]
do
    # Normal boot - find drive 
    rm -f $MYNODE_STATUS_FILE # Clear status
    mount_drive.tcl || true
    sleep 5s
done

# Use a small readahead on the data drive. Bitcoin reads its chainstate in small random pieces, and
# the default 128 KB readahead makes the drive read many times more than is used. Files keep the
# value they were opened with, so this must run before Bitcoin starts. Losing the drive reboots
# the device, so this also runs again after the drive is reconnected.
DATA_DRIVE_READAHEAD_KB=16
DATA_PARTITION=$(findmnt -no SOURCE /mnt/hdd | sed 's/\[.*//')
DATA_DISK=$(lsblk -no PKNAME "$DATA_PARTITION" 2>/dev/null | head -n 1)
if [ -n "$DATA_DISK" ] && [ -f /sys/block/$DATA_DISK/queue/read_ahead_kb ]; then
    echo $DATA_DRIVE_READAHEAD_KB > /sys/block/$DATA_DISK/queue/read_ahead_kb || true
fi
# btrfs reads files through a device of its own, with a 4 MB readahead
if [ "$(findmnt -no FSTYPE /mnt/hdd)" = "btrfs" ]; then
    BTRFS_READAHEAD=/sys/fs/btrfs/$(findmnt -no UUID /mnt/hdd)/bdi/read_ahead_kb
    if [ -f "$BTRFS_READAHEAD" ]; then
        echo $DATA_DRIVE_READAHEAD_KB > "$BTRFS_READAHEAD" || true
    fi
fi

# The drive can come from another device or an older version
/usr/bin/mynode_set_folder_owners.sh

# Check USB drivers again now that the drive's settings can be read. A reboot here comes before the
# network choice and the rest of setup.
/usr/bin/mynode-python /usr/bin/mynode_usb_driver_check.py

# Keep Linux off bad RAM pages found by memory tests (the list is also on the drive, for reflashes),
# and keep the boot test in line with its setting
if [ $IS_X86 = 1 ]; then
    /usr/bin/mynode-python /usr/bin/mynode_memtest.py apply || true
fi


# Check for docker reset
if [ -f /home/bitcoin/reset_docker ]; then
    # Show status
    echo "docker_reset" > $MYNODE_STATUS_FILE

    # Delete docker data
    rm -rf /mnt/hdd/mynode/docker
    rm -rf /mnt/hdd/mynode/containerd
    rm /home/bitcoin/reset_docker
    sync
    reboot
    sleep 60s
    exit 0
fi


# Remove an old transaction index. This can free the space that the check below needs.
/usr/bin/mynode_check_txindex.sh || true


# Check drive usage
mb_available=$(df --block-size=M /mnt/hdd | grep /dev | awk '{print $4}' | cut -d'M' -f1)
while [ $mb_available -le 2000 ]; do
    echo "drive_full" > $MYNODE_STATUS_FILE
    sleep 60s
    mb_available=$(df --block-size=M /mnt/hdd | grep /dev | awk '{print $4}' | cut -d'M' -f1)
done


# Setup Drive
mkdir -p /mnt/hdd/mynode
mkdir -p /mnt/hdd/mynode/settings
mkdir -p /mnt/hdd/mynode/.config
mkdir -p /mnt/hdd/mynode/bitcoin
mkdir -p /mnt/hdd/mynode/lnd
mkdir -p /mnt/hdd/mynode/loop
mkdir -p /mnt/hdd/mynode/pool
mkdir -p /mnt/hdd/mynode/faraday
mkdir -p /mnt/hdd/mynode/lit
mkdir -p /mnt/hdd/mynode/tapd
mkdir -p /mnt/hdd/mynode/redis
mkdir -p /mnt/hdd/mynode/mongodb
mkdir -p /mnt/hdd/mynode/electrs
mkdir -p /mnt/hdd/mynode/docker
mkdir -p /mnt/hdd/mynode/containerd
mkdir -p /mnt/hdd/mynode/whirlpool
mkdir -p /mnt/hdd/mynode/joinmarket
mkdir -p /mnt/hdd/mynode/tor_backup
mkdir -p /run/mynode/flask_uploads

# The bitcoin user's folders
for FOLDER in .config bitcoin whirlpool; do
    if [ "$(stat -c '%U' /mnt/hdd/mynode/$FOLDER)" != "bitcoin" ]; then
        chown -R bitcoin:bitcoin /mnt/hdd/mynode/$FOLDER
    fi
done
# The lnd user's folders. A folder can be a link to another drive, LND's data folder too.
/usr/bin/mynode_move_tapd.sh || true
for FOLDER in /mnt/hdd/mynode/{lnd,lnd/data,loop,pool,faraday,lit,tapd} /home/bitcoin/.tapd* /home/bitcoin/lnd_backup; do
    set_lnd_folder_owner $FOLDER
done
# Loop, Pool, Faraday, LiT and LiT's tapd keep their macaroons and databases here, for the lnd user only
chmod 700 /mnt/hdd/mynode/loop /mnt/hdd/mynode/pool /mnt/hdd/mynode/faraday /mnt/hdd/mynode/lit /mnt/hdd/mynode/tapd

# Migrate any containerd data left on the OS drive to the external drive
# (config.toml now points containerd's root at /mnt/hdd/mynode/containerd, but
# older installs may still have data sitting at the default /var/lib/containerd)
# A drive that already has a containerd store keeps it: a newly flashed OS drive
# carries an empty one that would replace the drive's image database.
if [ -d /var/lib/containerd ] && [ ! -L /var/lib/containerd ] && [ -n "$(ls -A /var/lib/containerd 2>/dev/null)" ] &&
   [ ! -f /mnt/hdd/mynode/containerd/io.containerd.metadata.v1.bolt/meta.db ]; then
    rsync -a --remove-source-files /var/lib/containerd/ /mnt/hdd/mynode/containerd/ || true
    find /var/lib/containerd -depth -type d -empty -delete 2>/dev/null || true
fi

echo "drive_mounted" > $MYNODE_STATUS_FILE
rm -rf $MYNODE_DIR/.mynode_bitcoin_synced


# Sync product key (SD preferred)
for f in /home/bitcoin/.mynode/.product_key*; do cp -f "$f" /mnt/hdd/mynode/settings/ || true; done
for f in /mnt/hdd/mynode/settings/.product_key*; do cp -f "$f" /home/bitcoin/.mynode/ || true; done
set_private_settings_owner /home/bitcoin/.mynode
set_private_settings_owner /mnt/hdd/mynode/settings
# Upgrade logs written by older versions hold the product key
if [ -d /home/admin/upgrade_logs ]; then
    chmod 700 /home/admin/upgrade_logs
    grep -lE "(product_key|PRODUCT_KEY)=[0-9A-Za-z]" /home/admin/upgrade_logs/* 2>/dev/null | \
        xargs -r sed -i -E "s/(product_key|PRODUCT_KEY)=[0-9A-Za-z]+/\1=<hidden>/g" || true
fi

# Gen RSA keys
sudo -u admin mkdir -p /home/admin/.ssh
chown -R admin:admin /home/admin/.ssh
if [ ! -f /home/admin/.ssh/id_rsa ]; then
    sudo -u admin ssh-keygen -t rsa -f /home/admin/.ssh/id_rsa -N ""
fi
sudo -u admin touch /home/admin/.ssh/authorized_keys || true
# Remove old BTCPay Server SSH key (no longer used)
if [ -f /root/.ssh/id_rsa_btcpay.pub ] && [ -f /root/.ssh/authorized_keys ]; then
    BTCPAY_KEY=$(awk '{print $2}' /root/.ssh/id_rsa_btcpay.pub)
    if [ -n "$BTCPAY_KEY" ]; then
        KEYS_TMP=$(mktemp /root/.ssh/authorized_keys.XXXXXX)
        grep -vF -e "$BTCPAY_KEY" -e "# Key used by BTCPay Server" /root/.ssh/authorized_keys > $KEYS_TMP || true
        cat $KEYS_TMP > /root/.ssh/authorized_keys
        rm -f $KEYS_TMP
    fi
fi
rm -f /root/.ssh/id_rsa_btcpay /root/.ssh/id_rsa_btcpay.pub


# Randomize RPC password
while [ ! -f /mnt/hdd/mynode/settings/.btcrpcpw ] || [ ! -s /mnt/hdd/mynode/settings/.btcrpcpw ]
do
    # Write random pw to .btcrpcpw
    sleep 10s
    install -m 600 -o root -g root /dev/null /mnt/hdd/mynode/settings/.btcrpcpw
    < /dev/urandom tr -dc A-Za-z0-9 | head -c${1:-24} > /mnt/hdd/mynode/settings/.btcrpcpw
done


# Migrate from version file to version+install combo
/usr/bin/mynode_migrate_version_files.sh

# Choose Network Prompt if no defaults are set (should happen only on first setup)
if [ ! -f /mnt/hdd/mynode/settings/btc_network_settings_defaulted ] && 
   [ ! -f /home/bitcoin/.mynode/btc_network_settings_defaulted ] &&
   [ ! -f /mnt/hdd/mynode/settings/.btc_lnd_tor_enabled_defaulted ] && 
   [ ! -f /home/bitcoin/.mynode/.btc_lnd_tor_enabled_defaulted ]; then
    echo "choose_network" > $MYNODE_STATUS_FILE
    while [ ! -f /mnt/hdd/mynode/settings/btc_network_settings_defaulted ]; do
        sleep .25s
    done
fi
echo "drive_mounted" > $MYNODE_STATUS_FILE

# BTC Config
source /usr/bin/mynode_gen_bitcoin_config.sh

# LND Config
source /usr/bin/mynode_gen_lnd_config.sh

# Loop Config
source /usr/bin/mynode_gen_loop_config.sh

# Pool Config
source /usr/bin/mynode_gen_pool_config.sh

# Lightning Terminal Config
source /usr/bin/mynode_gen_lit_config.sh

# Setup symlinks for bitcoin user so they have access to commands
users="bitcoin"
services="bitcoin lnd lit loop pool faraday"
for u in $users; do
    for s in $services; do
        if [ ! -L /home/$u/.$s ]; then
            if [ -d /home/$u/.$s ]; then
                mv /home/$u/.$s /home/$u/.${s}_backup || true # Backup just in case
            fi
            ln -s /mnt/hdd/mynode/$s /home/$u/.$s
        fi
    done
done

# Admin gets copies of the LND, Loop and Pool files it needs from mynode_lnd_admin_files.sh


# Dojo - move to HDD
if [ -d /opt/mynode/dojo ] && [ ! -d /mnt/hdd/mynode/dojo ] ; then
    mv /opt/mynode/dojo /mnt/hdd/mynode/dojo
fi


# Setup electrs
# Moved to pre_electrs.sh

# BTCPay Server Setup
# Now in mynode_docker_images.sh (any new setup should go into pre_btcpayserver.sh)

# Setup JoinMarket
if [ ! -L /home/joinmarket/.joinmarket ]; then
    rm -rf /home/joinmarket/.joinmarket
    sudo -u joinmarket ln -s /mnt/hdd/mynode/joinmarket /home/joinmarket/.joinmarket
fi
# Migrate data from bitcoin user? - Might be confusing later if an old copy of wallet is used
# if [ -f /home/bitcoin/.joinmarket/joinmarket.cfg ] && [ ! -f /mnt/hdd/mynode/joinmarket/joinmarket.cfg ]; then
#     cp /home/bitcoin/.joinmarket/joinmarket.cfg /mnt/hdd/mynode/joinmarket/joinmarket.cfg
# fi
# for f in wallets logs cmtdata; do
#     if [ -d /home/bitcoin/.joinmarket/$f ] && [ ! -d /mnt/hdd/mynode/joinmarket/$f ]; then
#         cp -r /home/bitcoin/.joinmarket/$f /home/joinmarket/.joinmarket/
#     fi
# done
# The folder is joinmarket's, so its files are written as that user. A new folder is still root's here.
chown -R joinmarket:joinmarket /mnt/hdd/mynode/joinmarket
chmod 700 /mnt/hdd/mynode/joinmarket
sudo -u joinmarket /bin/bash -e <<'EOF' || echo "WARNING: could not update JoinMarket's config"
cd /mnt/hdd/mynode/joinmarket
if [ ! -f joinmarket.cfg ]; then
    cp /usr/share/mynode/joinmarket.cfg joinmarket.cfg
fi
JOINMARKET_CONFIG_UPDATE_NUM=1
if [ ! -f update_settings_$JOINMARKET_CONFIG_UPDATE_NUM ]; then
    cp /usr/share/mynode/joinmarket.cfg joinmarket.cfg
    touch update_settings_$JOINMARKET_CONFIG_UPDATE_NUM
fi
sed -i "s/#max_cj_fee_abs = x/max_cj_fee_abs = 2000/g" joinmarket.cfg
sed -i "s/#max_cj_fee_rel = x/max_cj_fee_rel = 0.001/g" joinmarket.cfg
sed -i "s/directory_nodes =.*/directory_nodes = coinjointovy3eq5fjygdwpkbcdx63d7vd4g32mw7y553uj3kjjzkiqd.onion:5222,odpwaf67rs5226uabcamvypg3y4bngzmfk7255flcdodesqhsvkptaid.onion:5222,jmarketxf5wc4aldf3slm5u6726zsky52bqnfv6qyxe5hnafgly6yuyd.onion:5222,nakamotourflxwjnjpnrk7yc2nhkf6r62ed4gdfxmmn5f4saw5q5qoyd.onion:5222,jmrust7bgdbdl6skkvuzhqost4jkikrluj6alemspeifm5hvgqz2qaad.onion:5222,nok55gjlqw6h76zi6gigukoztpx7xgo5r3w5csu362nys5yukzrxpgad.onion:5222,satoshi2vcg5e2ept7tjkzlkpomkobqmgtsjzegg6wipnoajadissead.onion:5222/g" joinmarket.cfg
EOF
if [ -f /home/joinmarket/install.selfsignedcert.sh ]; then
    sudo -u joinmarket /home/joinmarket/install.selfsignedcert.sh || true
fi

# Lily Wallet no longer runs. An upgrade does not delete its old files, so remove them before the
# apps are set up. Its data stays, also after it is uninstalled.
systemctl stop lilywallet || true
systemctl disable lilywallet || true
rm -f /etc/systemd/system/lilywallet.service || true
rm -f /usr/share/mynode_apps/lilywallet/lilywallet.service || true
rm -rf /usr/share/mynode_apps/lilywallet/app_data /usr/share/mynode_apps/lilywallet/nginx || true
rm -f /usr/share/mynode_apps/lilywallet/scripts/pre_lilywallet.sh /usr/share/mynode_apps/lilywallet/scripts/post_lilywallet.sh || true
rm -f /usr/bin/service_scripts/pre_lilywallet.sh /usr/bin/service_scripts/post_lilywallet.sh || true
rm -f /etc/nginx/sites-enabled/https_lilywallet.conf /etc/torrc.d/lilywallet || true
rm -f /mnt/hdd/mynode/settings/lilywallet_enabled /home/bitcoin/.mynode/.lilywallet_stopped || true
# A config that was never set up is plain JSON. It no longer keeps the node's Lightning wallet.
LILY_CONFIG=/mnt/hdd/mynode/lilywallet/lily-config-encrypted.txt
if [ -s $LILY_CONFIG ] && jq -e '.lightning | length > 0' $LILY_CONFIG > /dev/null 2>&1; then
    sudo -u bitcoin bash -c "umask 077; jq '.lightning = []' $LILY_CONFIG > $LILY_CONFIG.tmp && \
        jq -e '.lightning == []' $LILY_CONFIG.tmp > /dev/null && mv -f $LILY_CONFIG.tmp $LILY_CONFIG" || true
    rm -f $LILY_CONFIG.tmp || true
fi

# Warden Terminal no longer runs either
rm -f /usr/bin/mynode-warden-terminal /etc/nginx/sites-enabled/https_wardenterminal.conf || true
rm -f /usr/share/mynode/venvs/wardenterminal.in /usr/share/mynode/venvs/wardenterminal.lock || true
rm -rf /usr/share/mynode_apps/wardenterminal/app_data /usr/share/mynode_apps/wardenterminal/screenshots || true
rm -f /usr/share/mynode/wardenterminal.ini /var/www/mynode/wardenterminal.py /var/www/mynode/templates/wardenterminal.html || true

# Initialize Dynamic Apps
mynode-manage-apps init --startup || true
mynode-manage-apps openports || true

# Backup Tor files, as the Tor user, since both folders are its own
USER=$(stat -c '%U' /mnt/hdd/mynode/tor_backup)
if [ "$USER" != "debian-tor" ]; then
    chown -R debian-tor:debian-tor /mnt/hdd/mynode/tor_backup
fi
for f in /var/lib/tor/mynode*; do
    runuser -u debian-tor -- rsync --ignore-existing -r -avh "$f" /mnt/hdd/mynode/tor_backup/ || true
done
runuser -u debian-tor -- cp -a -f /mnt/hdd/mynode/tor_backup/. /var/lib/tor/ || true
chown -R debian-tor:debian-tor /var/lib/tor
systemctl restart tor || true

# Setup udev
chown root:root /etc/udev/rules.d/* || true
udevadm trigger
udevadm control --reload-rules
groupadd plugdev || true
sudo usermod -aG plugdev bitcoin

# Debian 10's NUT (2.7.4) starts its services without a UPS set up (MODE=none), and they fail. Keep
# them off until a UPS is set up in /etc/nut/nut.conf. Debian 12's NUT skips them by itself.
if [ "$DEBIAN_VERSION" -lt "12" ] && [ -f /etc/nut/nut.conf ]; then
    if grep -qE '^[[:space:]]*MODE[[:space:]]*=[[:space:]]*"?(none)?"?[[:space:]]*$' /etc/nut/nut.conf || \
       ! grep -qE '^[[:space:]]*MODE[[:space:]]*=' /etc/nut/nut.conf; then
        systemctl disable nut-server nut-monitor || true
        systemctl stop nut-monitor nut-server nut-driver || true
        systemctl reset-failed nut-driver nut-monitor nut-server || true
    elif ! systemctl is-enabled nut-monitor > /dev/null 2>&1; then
        systemctl enable --now nut-server nut-monitor || true
    fi
fi

# JoinMarket has its own Bitcoin RPC login, made above with Bitcoin's config. JoininBox reads
# joinmarket.cfg without a service starting, so the login is written here.
# The password goes to sed on stdin, since command lines are visible to every user, and the config
# is written as joinmarket, which owns it.
set +x
JOINMARKET_RPC_PASSWORD_FILE=/var/lib/mynode/app_credentials/joinmarket/bitcoin_rpc_password
if /usr/bin/mynode_app_credentials.sh prepare joinmarket && [ -s $JOINMARKET_RPC_PASSWORD_FILE ]; then
    {
        echo 's/^rpc_user = .*/rpc_user = joinmarket/'
        printf 's/^rpc_password = .*/rpc_password = %s/\n' "$(head -n 1 $JOINMARKET_RPC_PASSWORD_FILE)"
    } | sudo -u joinmarket /bin/bash -c 'cd /mnt/hdd/mynode/joinmarket && chmod 600 joinmarket.cfg && sed -i -f - joinmarket.cfg' || \
        echo "WARNING: could not write JoinMarket's Bitcoin login"
fi

BTCRPCPW=$(cat /mnt/hdd/mynode/settings/.btcrpcpw)
# Services installed before no longer read the password from this file, but may still load it
install -m 600 -o root -g root /dev/null /mnt/hdd/mynode/settings/.btcrpc_environment
# Upgrade logs written by older versions can hold the RPC password
if [ -n "$BTCRPCPW" ] && [ -d /home/admin/upgrade_logs ]; then
    # The password is passed on stdin, never in a command line
    grep -lFf <(printf '%s\n' "$BTCRPCPW") /home/admin/upgrade_logs/* 2>/dev/null | while read -r f; do
        printf 's/%s/<hidden>/g\n' "$BTCRPCPW" | sed -i -f - "$f"
    done || true
fi
# Dojo no longer runs, so its config no longer gets the RPC password
for DOJO_CONF in docker-bitcoind.conf docker-bitcoind.conf.tpl; do
    if [ -f /mnt/hdd/mynode/dojo/docker/my-dojo/conf/$DOJO_CONF ]; then
        sed -i 's/^BITCOIND_RPC_PASSWORD=.*/BITCOIND_RPC_PASSWORD=/' /mnt/hdd/mynode/dojo/docker/my-dojo/conf/$DOJO_CONF
    fi
done
set -x


# Append bitcoin UID and GID to btcrpc_environment
BITCOIN_UID=$(id -u bitcoin)
BITCOIN_GID=$(id -g bitcoin)
echo "BITCOIN_UID=$BITCOIN_UID" >> /mnt/hdd/mynode/settings/.btcrpc_environment
echo "BITCOIN_GID=$BITCOIN_GID" >> /mnt/hdd/mynode/settings/.btcrpc_environment


# Bitcoin has no environment file any more, and Loop's and Pool's are in /run/mynode
rm -f /mnt/hdd/mynode/bitcoin/env /mnt/hdd/mynode/loop/env /mnt/hdd/mynode/pool/env


# Set proper permissions on drive (the folders of the bitcoin and lnd users are done above)
# RTL's channel backups are in its data folder. The folder they had before becomes a link to them.
if id -u rtl > /dev/null 2>&1 && [ -d /mnt/hdd/mynode/rtl ] && [ -d /mnt/hdd/mynode/rtl_backup ] && \
   [ ! -L /mnt/hdd/mynode/rtl_backup ] && [ ! -e /mnt/hdd/mynode/rtl/channel_backup ] && [ ! -L /mnt/hdd/mynode/rtl/channel_backup ]; then
    chown -R rtl:rtl /mnt/hdd/mynode/rtl_backup
    mv -T /mnt/hdd/mynode/rtl_backup /mnt/hdd/mynode/rtl/channel_backup && \
        ln -s rtl/channel_backup /mnt/hdd/mynode/rtl_backup || true
fi
# These apps keep their logins here, so only their own user opens them. The folders stay when an
# app is uninstalled or disabled.
for APP_FOLDER in lnbits rtl albyhub lndg sphinxrelay thunderhub specter ckbunker; do
    if [ -d /mnt/hdd/mynode/$APP_FOLDER ] && [ ! -L /mnt/hdd/mynode/$APP_FOLDER ]; then
        chmod 700 /mnt/hdd/mynode/$APP_FOLDER
    fi
done
# Setting LndBoss's password used to give its login file to the bitcoin user
if [ "$(stat -c '%U' /mnt/hdd/mynode/lndboss 2> /dev/null)" = "lndboss" ] && \
   [ "$(stat -c '%U' /mnt/hdd/mynode/lndboss/auth.json 2> /dev/null)" = "bitcoin" ]; then
    chown -h lndboss:lndboss /mnt/hdd/mynode/lndboss/auth.json || true
fi
# Sphinx Relay kept its connection string with its program files before
if [ -d /opt/mynode/sphinxrelay ]; then
    chmod 700 /opt/mynode/sphinxrelay
fi
USER=$(stat -c '%U' /mnt/hdd/mynode/joinmarket)
if [ "$USER" != "joinmarket" ]; then
    chown -R joinmarket:joinmarket /mnt/hdd/mynode/joinmarket
fi
USER=$(stat -c '%U' /mnt/hdd/mynode/redis)
if [ "$USER" != "redis" ]; then
    chown -R redis:redis /mnt/hdd/mynode/redis
fi
chmod 700 /mnt/hdd/mynode/redis
find /mnt/hdd/mynode/redis -type f -exec chmod 600 {} +
#USER=$(stat -c '%U' /mnt/hdd/mynode/mongodb)
#if [ "$USER" != "mongodb" ]; then
#    chown -R mongodb:mongodb /mnt/hdd/mynode/mongodb
#fi
# The owners in /mnt/hdd/mynode/electrs are set by pre_electrs.sh


# Setup swap on new HDD
if [ ! -f /mnt/hdd/mynode/settings/swap_size ]; then
    # Set defaults. Devices with 8 GB of RAM or more get no swap: the swap file is on the data
    # drive, and swapping there slows the Bitcoin sync down badly.
    if [ "$TOTAL_RAM_GB" -ge 8 ]; then
        echo "0" > /mnt/hdd/mynode/settings/swap_size
        sed -i "s|CONF_SWAPSIZE=.*|CONF_SWAPSIZE=0|" /etc/dphys-swapfile
    else
        echo "2" > /mnt/hdd/mynode/settings/swap_size
        sed -i "s|CONF_SWAPSIZE=.*|CONF_SWAPSIZE=2048|" /etc/dphys-swapfile
    fi
else
    # Update swap config file in case upgrade overwrote file
    SWAP=$(cat /mnt/hdd/mynode/settings/swap_size)
    SWAP_MB=$(($SWAP * 1024))
    sed -i "s|CONF_SWAPSIZE=.*|CONF_SWAPSIZE=$SWAP_MB|" /etc/dphys-swapfile
fi

SWAP=$(cat /mnt/hdd/mynode/settings/swap_size)
if [ "$SWAP" -ne "0" ]; then
    dphys-swapfile install || true
    dphys-swapfile swapon || true
fi

# Apply the IPv6 setting. The settings file is on the drive, but the sysctl file is on the
# OS disk, so it can be missing (for example after a new SD card).
if settings_file_exists "ipv6_disabled" ; then
    cp -f /usr/share/mynode/sysctl_noipv6.conf /etc/sysctl.d/10-disableipv6.conf
    sysctl -p /etc/sysctl.d/10-disableipv6.conf || true
else
    rm -f /etc/sysctl.d/10-disableipv6.conf
fi

# Apply the automatic OS security updates setting. Like IPv6, the setting is on the drive
# but the apt config is on the OS disk.
/usr/bin/mynode_unattended_upgrades.sh || true


# Make sure every enabled service is really enabled
#   This can happen from full-SD card upgrades
# FUTURE: Loop over service names with enable / disable possibility like
# services=electrs lndhub btcrpcexplorer mempool btcpayserver vpn ...
# for s in services; do
#   if [ -f /mnt/hdd/mynode/settings/${s}_enabled ]; then
#     if systemctl status $s | grep "disabled;"; then
#       systemctl enable $s
#       STARTUP_MODIFIED=1
#     fi
#   fi
# done


# Generate certificates
echo "Generating certificates..."
/usr/bin/mynode_gen_cert.sh https
/usr/bin/mynode_gen_cert_electrs.sh

# Setup nginx HTTPS proxy
install -d -m 750 -o root -g www-data /var/log/nginx || true
# An update of the nginx package keeps that owner and mode
dpkg-statoverride --list /var/log/nginx > /dev/null || dpkg-statoverride --add root www-data 750 /var/log/nginx || true
mkdir -p /etc/nginx || true
rm -f /etc/nginx/modules-enabled/50-mod-* || true # Remove unnecessary files
cp -f /usr/share/mynode/nginx.conf /etc/nginx/nginx.conf
systemctl restart nginx || true


# Update latest version files
/usr/bin/mynode_update_latest_version_files.sh
touch /run/mynode/need_application_refresh

# Mark some internal app versions
echo "v1.0" > /home/bitcoin/.mynode/tor_version
echo "v1.0" > /home/bitcoin/.mynode/vpn_version
echo "v1.0" > /home/bitcoin/.mynode/premium_plus_version

# Weird hacks
chmod +x /usr/bin/electrs || true # Once, a device didn't have the execute bit set for electrs
timedatectl set-ntp True || true # Make sure NTP is enabled for Tor and Bitcoin

# Timezone: re-apply the one saved in MyNode, or let the next home page load set it from the
# browser if none was ever chosen
SAVED_TZ=""
if [ -f /mnt/hdd/mynode/settings/timezone ]; then
    SAVED_TZ=$(cat /mnt/hdd/mynode/settings/timezone)
elif [ -f /home/bitcoin/.mynode/timezone ]; then
    SAVED_TZ=$(cat /home/bitcoin/.mynode/timezone)
fi
if [ "$SAVED_TZ" = "" ]; then
    touch /run/mynode/timezone_from_browser
elif [ "$SAVED_TZ" != "$(timedatectl show -p Timezone --value || echo '')" ]; then
    if timedatectl list-timezones | grep -qxF "$SAVED_TZ"; then
        timedatectl set-timezone "$SAVED_TZ" || true
    fi
fi
rm -f /var/swap || true # Remove old swap file to save SD card space
systemctl enable check_in || true
systemctl enable mynode_auto_upgrade.timer || true
systemctl start mynode_auto_upgrade.timer || true
systemctl enable premium_plus_connect || true
systemctl enable bitcoin || true                # Make sure new bitcoin service is used
systemctl disable bitcoind || true              # Make sure new bitcoin service is used
rm /etc/systemd/system/bitcoind.service || true # Make sure new bitcoin service is used
# QuickSync has been removed - stop seeding / downloading and clean up its data
for QS_SERVICE in quicksync bandwidth torrent_check; do
    systemctl stop $QS_SERVICE || true
    systemctl disable $QS_SERVICE || true
    rm -f /etc/systemd/system/$QS_SERVICE.service || true
done
rm -rf /mnt/hdd/mynode/quicksync || true
rm -rf /mnt/hdd/mynode/.config/transmission || true
rm -rf /home/bitcoin/.config/transmission || true
rm -f /mnt/hdd/mynode/settings/uploader || true
rm -f /mnt/hdd/mynode/settings/quicksync_disabled || true
rm -f /mnt/hdd/mynode/settings/.setquicksyncdefault || true
rm -f /mnt/hdd/mynode/settings/quicksync_upload_rate || true
rm -f /mnt/hdd/mynode/settings/quicksync_background_download_rate || true
rm -f /etc/rsyslog.d/mynode_quicksync.conf || true
rm -f /var/log/mynode_quicksync.log || true
rm -rf /usr/share/quicksync || true
rm -f /usr/bin/mynode_quicksync.sh /usr/bin/mynode_quicksync_complete.sh || true
rm -f /usr/bin/mynode-get-quicksync-status /usr/bin/mynode_torrent_check.sh || true
rm -f /usr/bin/mynode_bandwidth.sh /usr/bin/wait_on_uploader.sh || true
# Dojo and Whirlpool no longer run: Samourai's services shut down in 2024. Their data stays
# until the app is uninstalled.
for OLD_SERVICE in dojo whirlpool; do
    systemctl stop $OLD_SERVICE || true
    systemctl disable $OLD_SERVICE || true
    rm -f /etc/systemd/system/$OLD_SERVICE.service || true
    rm -f /mnt/hdd/mynode/settings/${OLD_SERVICE}_enabled || true
done
rm -f /usr/bin/mynode_gen_dojo_config.sh /usr/bin/service_scripts/post_dojo.sh || true
rm -f /usr/bin/service_scripts/pre_whirlpool.sh || true
# BTCPay Server needs a 64-bit device on Debian 11 or newer, and Mempool a 64-bit device. On any
# other device they stay installed but do not run, and their data stays until they are
# uninstalled. The file tells the service and the web interface why.
mkdir -p /var/lib/mynode/blocked_apps || true
for APP in btcpayserver mempool; do
    BLOCK_REASON=$(get_${APP}_block_reason) || true
    if [ -n "$BLOCK_REASON" ]; then
        echo "$BLOCK_REASON" > /var/lib/mynode/blocked_apps/$APP || true
        systemctl stop $APP || true
        systemctl disable $APP || true
        rm -f /mnt/hdd/mynode/settings/${APP}_enabled || true
    else
        rm -f /var/lib/mynode/blocked_apps/$APP || true
    fi
done
# BTCPay Server is run with docker-compose.yml in /usr/share/btcpayserver now
rm -rf /usr/local/bin/btcpay-* /usr/local/bin/changedomain.sh || true
rm -f /etc/profile.d/btcpay-env.sh /usr/share/btcpayserver/bitcoin.custom.yml /usr/share/btcpayserver/lnd.custom.yml || true
# These apps are in /usr/share/mynode_apps now
rm -f /var/www/mynode/caravan.py /var/www/mynode/templates/caravan.html /etc/rsyslog.d/caravan.conf || true
rm -f /etc/rsyslog.d/lndhub.conf /usr/share/mynode/lndhub-config.js || true
rm -f /var/www/mynode/sphinxrelay.py /var/www/mynode/templates/sphinxrelay.html /etc/nginx/sites-enabled/http_sphinxrelay.conf || true
rm -f /usr/share/mynode/sphinxrelay_app.json /usr/share/mynode/sphinxrelay_config.json || true
rm -f /etc/rsyslog.d/rtl.conf /usr/share/mynode/RTL-Config.json /usr/share/mynode/thunderhub.env /usr/share/mynode/thub_config.yaml || true
rm -f /etc/rsyslog.d/btc_rpc_explorer.conf /usr/share/mynode/btcrpcexplorer_env || true
rm -f /usr/share/mynode/specter.conf /usr/share/mynode/venvs/specter.in /usr/share/mynode/venvs/specter.lock /usr/share/mynode/patches/specter-v2.3.0.patch || true
rm -f /usr/share/mynode/ckbunker_settings.yaml /usr/share/mynode/venvs/ckbunker.in /usr/share/mynode/venvs/ckbunker.lock || true
rm -f /usr/share/mynode/venvs/pyblock.in /usr/share/mynode/venvs/pyblock.lock /usr/share/mynode/venvs/pyblock.uv.toml || true
rm -f /usr/share/mynode_apps/pyblock/app_data/*.conf || true
rm -f /usr/share/mynode/lnbits.env /usr/share/mynode/lnbits_password.py || true
rm -f /usr/share/mynode/netdata.conf /usr/share/mynode/netdata-compose.yml || true
rm -f /usr/share/mynode/mempool.env /usr/share/mynode/mempool-docker-compose.yml /usr/bin/service_scripts/post_mempool.sh || true
rm -f /etc/nginx/sites-enabled/https_mempoolspace.conf || true
rm -rf /opt/download/mempool || true
# Public apps (rathole) have been removed
systemctl stop rathole || true
systemctl disable rathole || true
rm -f /etc/systemd/system/rathole.service /usr/bin/service_scripts/pre_rathole.sh || true
rm -f /usr/local/bin/rathole /home/bitcoin/.mynode/rathole_version /home/bitcoin/.mynode/rathole_version_latest || true
rm -rf /opt/mynode/rathole || true
rm -f /etc/nginx/sites-enabled/https_public_apps.conf || true
rm -f /home/bitcoin/.mynode/https/public_apps.crt /home/bitcoin/.mynode/https/public_apps.key || true
rm -f /var/pynode/public_apps.py || true
systemctl daemon-reload || true
if [ -f /usr/share/joininbox/menu.update.sh ] && [ -f /home/joinmarket/menu.update.sh ]; then
    sudo -u joinmarket cp -f /usr/share/joininbox/menu.update.sh /home/joinmarket/menu.update.sh
fi

# Custom startup hook - post-startup
if [ -f /usr/local/bin/mynode_hook_post_startup.sh ]; then
    /bin/bash /usr/local/bin/mynode_hook_post_startup.sh || true
fi

# Update current state
echo "stable" > $MYNODE_STATUS_FILE
