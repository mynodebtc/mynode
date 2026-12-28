#!/bin/bash

# Keeps the data of Lightning Terminal's Taproot Assets daemon (tapd) on the data drive, with a link
# in /home/bitcoin. Older versions had it on the OS drive. Runs at every startup, after the drive is
# mounted and before LiT starts. When the data can't be copied, it stays where it is and LiT uses it
# from there.

OS_FOLDER=/home/bitcoin/.tapd
DRIVE_FOLDER=/mnt/hdd/mynode/tapd

has_files() {
    [ -n "$(find "$1/" ! -type d -print -quit 2>/dev/null)" ]
}

if [ -d $OS_FOLDER ] && [ ! -L $OS_FOLDER ]; then
    chmod 700 $OS_FOLDER
    if pgrep -x litd > /dev/null; then
        echo "LiT is running. Its Taproot Assets data is moved at the next startup."
        exit 0
    fi
    if ! has_files $OS_FOLDER; then
        rm -rf $OS_FOLDER
    else
        if has_files $DRIVE_FOLDER; then
            # An older version made new data on a reinstalled OS drive
            echo "Taproot Assets data is on both drives. Using the data drive's."
        else
            echo "Moving Taproot Assets data to the data drive..."
            rm -rf $DRIVE_FOLDER.new
            if ! cp -a $OS_FOLDER $DRIVE_FOLDER.new || ! sync || ! diff -r $OS_FOLDER $DRIVE_FOLDER.new; then
                echo "ERROR: Taproot Assets data could not be copied. It stays on the OS drive."
                rm -rf $DRIVE_FOLDER.new
                exit 1
            fi
            rm -rf $DRIVE_FOLDER
            mv -T $DRIVE_FOLDER.new $DRIVE_FOLDER || exit 1
            sync
        fi

        # Keep the OS drive's folder too
        OLD_FOLDER=${OS_FOLDER}_old
        if [ -e $OLD_FOLDER ]; then
            OLD_FOLDER=${OLD_FOLDER}_$(date +%Y%m%d_%H%M%S)
        fi
        mv -T $OS_FOLDER $OLD_FOLDER || exit 1
    fi
fi

# A link to another folder stays
if [ ! -L $OS_FOLDER ]; then
    ln -s $DRIVE_FOLDER $OS_FOLDER
fi
