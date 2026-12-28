#!/bin/sh

# Runs in the container and starts Netdata.
#
# debugfs.plugin draws the temperature, fan and voltage charts. It reads files that anyone may
# read, but it only starts as root or when it can open this file. The folder is a temporary one
# of the container ("tmpfs" in netdata.json).
D=/host/sys/kernel/debug/extfrag
mkdir -p $D && : > $D/extfrag_index || echo "No temperature, fan and voltage charts"

exec /usr/sbin/netdata -D -s /host -p 19999
