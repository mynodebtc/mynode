#!/bin/bash

set -e
set -x

if ! command -v ufw > /dev/null; then
    echo "ERROR: ufw is not installed - the firewall is not running"
    exit 1
fi

# Make sure we are using legacy iptables
update-alternatives --set iptables /usr/sbin/iptables-legacy || true
update-alternatives --set ip6tables /usr/sbin/ip6tables-legacy || true

# Drop TCP packets with IPv4 options, which normal traffic doesn't use. The raw table also sees
# traffic to Docker containers, and ufw leaves it alone, so the rule stays through a ufw reload.
IP_OPTIONS_RULE=(PREROUTING -p tcp -m u32 --u32 "0>>24&0xF=6:15" -j DROP)
iptables -w -t raw -C "${IP_OPTIONS_RULE[@]}" || iptables -w -t raw -I "${IP_OPTIONS_RULE[@]}" || true

# Local ports that only some accounts connect to, besides those of apps (see APP_PORT_CHAIN in
# /var/pynode/firewall_info.py). nginx (www-data) serves Opendime's files. The JoinMarket daemon takes
# one of the next ports when its own is in use. Its API is for Jam, whose container does not connect
# through this chain, and for admin. 9055 is the proxy of the TunnelSats app, which LND connects through.
# ufw leaves the chain alone, so it stays through a ufw reload.
function local_port_rules()
{
    local ports=$1
    local account
    shift
    for account in "$@"; do
        echo "-A MYNODE_LOCAL -p tcp --dport $ports -m owner --uid-owner $account -j RETURN"
    done
    echo "-A MYNODE_LOCAL -p tcp --dport $ports -j REJECT --reject-with tcp-reset"
}
{
    echo "*filter"
    echo ":MYNODE_LOCAL - [0:0]"
    local_port_rules 18010:18014 root www-data
    if id joinmarket > /dev/null 2>&1; then
        local_port_rules 27183:27283 joinmarket
        local_port_rules 28183 root joinmarket admin
        local_port_rules 28283 root joinmarket admin
    fi
    if id lnd > /dev/null 2>&1; then
        local_port_rules 9055 root lnd admin
    fi
    echo "COMMIT"
} | iptables-restore -w --noflush || true
LOCAL_PORTS_RULE=(OUTPUT -o lo -p tcp --syn -j MYNODE_LOCAL)
iptables -w -C "${LOCAL_PORTS_RULE[@]}" || iptables -w -I "${LOCAL_PORTS_RULE[@]}" || true

# Loop's REST API is for this device and for RTL's container, whose network has the bridge mn-rtl
# (mynode-app-docker names it), also when Settings allows all local traffic
{
    echo "*filter"
    echo ":MYNODE_LOOP - [0:0]"
    echo "-A MYNODE_LOOP -i lo -j RETURN"
    echo "-A MYNODE_LOOP -i mn-rtl -j ACCEPT"
    echo "-A MYNODE_LOOP -p tcp -j REJECT --reject-with tcp-reset"
    echo "COMMIT"
} | iptables-restore -w --noflush || true
LOOP_RULE=(INPUT -p tcp --syn --dport 8081 -j MYNODE_LOOP)
iptables -w -C "${LOOP_RULE[@]}" || iptables -w -I "${LOOP_RULE[@]}" || true

# Only the bitcoin user serves Bitcoin's RPC port, on testnet too. In the raw table, as
# ufw clears the usual IPv6 table when it reloads.
BITCOIN_RPC_RULE=(OUTPUT -p tcp --sport 8332 --tcp-flags SYN SYN -m owner ! --uid-owner bitcoin -j DROP)
for command in iptables ip6tables; do
    $command -w -t raw -C "${BITCOIN_RPC_RULE[@]}" || $command -w -t raw -I "${BITCOIN_RPC_RULE[@]}" || true
done

# ufw can lose rules when two ufw commands change them at the same time, so MyNode's firewall
# changes take this lock and run one at a time ("mynode-manage-apps openports" takes it itself)
exec 9> /run/mynode_firewall.lock
flock -x 9

# Add default rules
ufw default deny incoming
ufw default allow outgoing

# Add firewall rules
# Service ports are opened by "mynode-manage-apps openports" below: from the local network only,
# or from anywhere for the services selected in Settings (see /var/pynode/firewall_info.py)
# UPnP answers are UDP. The rules of earlier versions were for TCP too.
for network in 10.0.0.0/8 192.168.0.0/16 172.16.0.0/12; do
    ufw allow proto udp from $network port 1900 to any comment 'allow UPnP from router'
    ufw --force delete allow from $network port 1900 to any || true
done
ufw allow from 172.17.0.0/16 to any port 28332 comment 'allow Dojo zmqrawblock'
ufw allow from 172.28.0.0/16 to any port 28332 comment 'allow Dojo zmqrawblock'
ufw allow from 172.17.0.0/16 to any port 28333 comment 'allow Dojo zmqrawtx'
ufw allow from 172.28.0.0/16 to any port 28333 comment 'allow Dojo zmqrawtx'
ufw allow from 172.17.0.0/16 to any port 28334 comment 'allow Dojo zmqhashblock'
ufw allow from 172.28.0.0/16 to any port 28334 comment 'allow Dojo zmqhashblock'
# Public Pool's container learns of new blocks there (mynode-app-docker names its bridge)
ufw allow in on mn-publicpool to any port 28332 proto tcp comment 'allow Public Pool zmqrawblock'
# WeTTY is reached through nginx on 2225
ufw --force delete allow 2224 || true
# The JoinMarket API is used by Jam, whose container is on the Docker network with the bridge
# mn-jam (mynode-app-docker names it); localhost is allowed below
ufw --force delete allow 27183 || true
ufw --force delete allow 28183 || true
ufw --force delete allow 28283 || true
ufw --force delete allow from 172.17.0.0/16 to any port 27183 || true
ufw --force delete allow from 172.17.0.0/16 to any port 28183 || true
ufw --force delete allow from 172.17.0.0/16 to any port 28283 || true
ufw allow in on mn-jam to any port 27183 proto tcp comment 'allow JoinMarket API (Jam)'
ufw allow in on mn-jam to any port 28183 proto tcp comment 'allow JoinMarket API (Jam)'
ufw allow in on mn-jam to any port 28283 proto tcp comment 'allow JoinMarket API (Jam)'
ufw allow from 127.0.0.1 comment 'allow from localhost'
#ufw allow from ::1 comment 'allow from localhost'

# Open service and app ports, and remove rules from earlier versions
flock -u 9
mynode-manage-apps openports
flock -x 9

# Enable UFW
ufw --force enable

# Make sure ufw is enabled at boot
systemctl enable ufw

# Check UFW status
ufw status
flock -u 9

# Allow all local traffic. The setting is on the data drive, which mounts after this service starts,
# so wait for it. The rules from the last boot stay in place until then.
while [ ! -f /mnt/hdd/.mynode ]; do
    sleep 10s
done
flock -x 9
if [ -f /mnt/hdd/mynode/settings/local_traffic_allowed ]; then
    ufw allow from 10.0.0.0/8
    ufw allow from 192.168.0.0/16
    ufw allow from 172.16.0.0/12
else
    ufw delete allow from 10.0.0.0/8
    ufw delete allow from 192.168.0.0/16
    ufw delete allow from 172.16.0.0/12
fi
flock -u 9

# Reload firewall after some time to reset (fixes VPN)
sleep 120s
flock -x 9
ufw reload
flock -u 9

# We don't really want to exit
sleep 999d
exit 0
