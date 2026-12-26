#!/bin/bash

source /usr/share/mynode/mynode_config.sh
source /usr/share/mynode/mynode_functions.sh

umask 077

# Make sure we have wallet pw
mkdir -p -m 755 /mnt/hdd/mynode/settings
if [ ! -f /mnt/hdd/mynode/settings/.lndpw ]; then
    < /dev/urandom tr -dc A-Za-z0-9 | head -c${1:-24} > /mnt/hdd/mynode/settings/.lndpw
fi
if [ ! -f /mnt/hdd/mynode/settings/.litpw ]; then
    < /dev/urandom tr -dc A-Za-z0-9 | head -c${1:-12} > /mnt/hdd/mynode/settings/.litpw
fi
set_private_settings_owner /mnt/hdd/mynode/settings

exit 0