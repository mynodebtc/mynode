from utilities import *
from application_nginx import get_app_tcp_ports
import fcntl
import glob
import hashlib
import os
import pwd
import re
import shlex
import subprocess

# Each service gets a ufw app profile in this file. A service is allowed from the local network
# ranges below, or from anywhere when it is public.
FIREWALL_PROFILE_FILE = "/etc/ufw/applications.d/mynode"
# ufw can lose rules when two ufw commands change them at the same time, so MyNode's firewall
# changes (mynode_firewall.sh, startup, Settings) take this lock and run one at a time
FIREWALL_LOCK_FILE = "/run/mynode_firewall.lock"
FIREWALL_PUBLIC_SETTINGS_FILES = ["/mnt/hdd/mynode/settings/firewall_public_services.json",
                                  "/home/bitcoin/.mynode/firewall_public_services.json"]

# Private ranges, plus Tailscale's 100.64.0.0/10. VPN clients (10.6.0.0/24, 10.8.0.0/24) and Docker
# networks fall inside these.
FIREWALL_LOCAL_SOURCES = ["10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "100.64.0.0/10"]

# ufw allows at most 15 ports per rule; a range counts as 2
FIREWALL_MAX_PORTS_PER_PROFILE = 15

# Ports that are not in an app's JSON. Entries whose id is an app's short_name are merged with that
# app's ports, and are listed in Settings only while it is installed; "app" names a different app
# whose install state an entry follows. Ports are in ufw profile syntax; a port without a protocol
# is opened for TCP and UDP.
FIREWALL_CORE_SERVICES = [
    {"id": "ssh",             "name": "SSH",                         "ports": ["22/tcp"]},
    {"id": "www",             "name": "MyNode Web UI",               "ports": ["80/tcp", "443/tcp"]},
    {"id": "local_discovery", "name": "UPnP and Local Discovery",    "ports": ["1900", "2189", "5351", "5353"]},
    {"id": "bitcoin_p2p",     "name": "Bitcoin P2P",                 "ports": ["8333/tcp", "18333/tcp"]},
    {"id": "bitcoin_rpc",     "name": "Bitcoin RPC",                 "ports": ["8332/tcp", "8336/tcp"]},
    {"id": "lightning_p2p",   "name": "Lightning P2P",               "ports": ["9735/tcp"]},
    {"id": "lnd_watchtower",  "name": "Lightning Watchtower",        "ports": ["9911/tcp"]},
    {"id": "lnd_rpc",         "name": "LND gRPC and REST",           "ports": ["10009/tcp", "10080/tcp"]},
    {"id": "lit",             "name": "Lightning Terminal",          "ports": ["8443/tcp"]},
    {"id": "nut",             "name": "Network UPS Tools",           "ports": ["3493/tcp"]},
    {"id": "usb_extras",      "name": "USB Extras",                  "ports": ["8010:8019/tcp"]},
    {"id": "electrs",         "name": "Electrum Server",             "ports": ["50001/tcp", "50002/tcp"]},
    {"id": "btcpayserver",    "name": "BTCPay Server",               "ports": ["49392/tcp"]},
    {"id": "vpn",             "name": "VPN",                         "ports": ["51194"]},
    {"id": "glances",         "name": "Glances",                     "ports": ["61208/tcp", "61209/tcp"]},
    {"id": "joinmarket",      "name": "JoinMarket Orderbook",        "ports": ["62601/tcp", "62602/tcp"], "app": "joininbox"},
    {"id": "datum",           "name": "DATUM",                       "ports": ["23334/tcp"]},
]

# Services reachable from anywhere unless the owner changes it in Settings
FIREWALL_DEFAULT_PUBLIC_SERVICES = ["bitcoin_p2p", "lightning_p2p", "lnd_watchtower", "vpn",
                                    "electrs", "btcpayserver", "lnbits", "lndhub", "nostrrsrelay",
                                    "sphinxrelay", "publicpool"]

# Ports earlier versions opened to any source with a bare "ufw allow <port>", besides the ports of
# the services above. Those rules are deleted.
FIREWALL_LEGACY_PORTS = ["6001", "6002", "6003", "8899", "8010:8019/tcp", "50194"]

# Apps are opened through nginx. On the device itself, these accounts and the app's own connect to an
# app's internal_port and to the network of its containers: nginx runs as www-data, and Docker passes
# connections on to containers as root. The chain is not ufw's, so it stays through a ufw reload.
APP_PORT_CHAIN = "MYNODE_APPS"
APP_PORT_ACCOUNTS = ["root", "www-data", "admin"]

# The accounts of apps, and the ones below, answer TCP connections on their own ports only. These are
# the ports that are not in an app's JSON. JoinMarket's daemon takes one of the next 100 ports when its
# own is in use, and the ones for SNICKER and PayJoin are 1000 and 2000 lower; 8080 and 8082 are where
# Tor reaches its onion services. TunnelSats' is its proxy for LND (see mynode_firewall.sh). The chain is
# in the raw table, which ufw leaves alone for IPv6 too.
ANSWER_CHAIN = "MYNODE_ANSWERS"
ANSWER_PORTS = {
    "datum":      ["23334"],
    "electrs":    ["4224", "50001"],
    "joinmarket": ["8080", "8082", "25183:25283", "26183:26283", "26601", "27183:27283", "28183", "28283"],
    "lndg":       ["9001"],
    "redis":      ["6379"],
    "tunnelsats": ["9055"],
}
# Not limited. The owner can give Bitcoin and LND other ports in their config files.
ANSWER_UNLIMITED_ACCOUNTS = APP_PORT_ACCOUNTS + ["bitcoin", "lnd"]

# The same accounts connect only from the ports Linux picks for connections, without those of services
SOURCE_CHAIN = "MYNODE_SOURCES"
SOURCE_PORT_RANGE_FILE = "/proc/sys/net/ipv4/ip_local_port_range"
# Ports in here are not picked. The files are for IPv6 too.
RESERVED_PORTS_FILE = "/proc/sys/net/ipv4/ip_local_reserved_ports"

# Connections of apps' containers do not pass the chains for accounts, as the device forwards them. They too
# come only from the ports Linux picks. This range is Linux's default, which each container has. The chain is
# in the mangle table, which ufw and Docker leave alone. mynode-app-docker uses it for image builds too.
CONTAINER_CHAIN = "MYNODE_CONTAINERS"
CONTAINER_PORT_RANGE = (32768, 60999)

# Apps send UDP to the ports of DNS, NTP and HTTPS. Answers to other devices, such as for names on the local
# network (mDNS and LLMNR), are avahi's to give. Bitcoin and LND can also ask the router to open their port.
UDP_CHAIN = "MYNODE_UDP"
UDP_PORTS = ["53", "123", "443"]
UDP_ROUTER_PORTS = ["1900", "5351"]
UDP_ROUTER_ACCOUNTS = ["bitcoin", "lnd"]
UDP_MATCH = "-p udp -m multiport ! --dports "

# Web pages that apps and the services above do not open, neither from their accounts nor from the
# containers of apps: those of apps with the MyNode login, and these. 81 is for the web UI's onion service.
WEB_PAGE_CHAIN = "MYNODE_PAGES"
WEB_PAGE_PORTS = ["80", "81", "443",         # MyNode's web UI
                  "8010:8019",               # USB extras
                  "8443",                    # Lightning Terminal
                  "49392", "49393",          # BTCPay Server
                  "61208", "61209"]          # Glances


def get_app_bridge_name(short_name):
    # The network of an app's containers, named as get_bridge_name() in mynode-app-docker does
    name = "mn-{}".format(short_name)
    return name if len(name) <= 15 else "mn-" + hashlib.sha256(short_name.encode()).hexdigest()[:12]

def get_account_id(name):
    try:
        return pwd.getpwnam(name).pw_uid
    except KeyError:
        return None

def get_app_port_rules(apps):
    # An account that does not exist is left out, as one unknown name would refuse all the rules
    rules = []
    def allow(account, match=""):
        uid = get_account_id(account)
        if uid != None:
            rules.append("{}-m owner --uid-owner {} -j RETURN".format(match, uid))
    def refuse(match):
        rules.append("{}-j REJECT --reject-with tcp-reset".format(match))

    for account in APP_PORT_ACCOUNTS:
        allow(account)
    for app in apps:
        # Such as DATUM's /NOTIFY, for Bitcoin's blocknotify
        if (app.get("nginx") or {}).get("local_paths") and app.get("http_port") and not app.get("package_errors"):
            allow("bitcoin", "-o lo -p tcp --dport {} ".format(app["http_port"]))
    app_accounts = [app.get("linux_user") or "bitcoin" for app in apps if not app.get("package_errors")]
    for account in sorted(set(app_accounts + list(ANSWER_PORTS) + ["bitcoin", "lnd"]) - set(APP_PORT_ACCOUNTS)):
        uid = get_account_id(account)
        if uid != None:
            rules.append("-o lo -m owner --uid-owner {} -j {}".format(uid, WEB_PAGE_CHAIN))
    for app in apps:
        # An app that cannot be used has no say in who connects to a port
        if app.get("package_errors"):
            continue
        account = app.get("linux_user") or "bitcoin"
        port = str(app.get("internal_port") or "")
        # An app of static files has no port of its own
        if port.isdigit() and not (app.get("nginx") or {}).get("root"):
            allow(account, "-o lo -p tcp --dport {} ".format(port))
            refuse("-o lo -p tcp --dport {} ".format(port))
        if app.get("docker"):
            # The setup of some apps runs on their container before its port is published
            allow(account, "-o {} ".format(get_app_bridge_name(app["short_name"])))
    refuse("-o mn-+ -p tcp ")
    return rules

def get_web_page_rules(apps):
    ports = list(WEB_PAGE_PORTS)
    for app in apps:
        if not app.get("package_errors") and (app.get("nginx") or {}).get("login", True):
            ports += [str(app.get(key)) for key in ["http_port", "https_port"] if str(app.get(key)).isdigit()]
    ports = list(dict.fromkeys(ports))
    # iptables allows at most 15 ports per rule; a range counts as 2, and there is one
    return ["-p tcp -m multiport --dports {} -j REJECT --reject-with tcp-reset".format(",".join(ports[i:i + 14]))
            for i in range(0, len(ports), 14)]

def get_answer_ports(apps):
    ports = {account: list(account_ports) for account, account_ports in ANSWER_PORTS.items()}
    for app in apps:
        account = app.get("linux_user") or "bitcoin"
        if app.get("package_errors") or account in ANSWER_UNLIMITED_ACCOUNTS:
            continue
        app_ports = ports.setdefault(account, [])
        # Docker answers for containers, and nginx for static files and on the ports it serves
        if app.get("docker") or (app.get("nginx") or {}).get("root"):
            continue
        web_ports = [str(app.get("http_port")), str(app.get("https_port"))]
        for port in [app.get("internal_port")] + list(app.get("extra_ports") or []):
            if str(port).isdigit() and str(port) not in web_ports + app_ports:
                app_ports.append(str(port))
    return ports

def get_answer_rules(ports):
    rules = []
    for account in sorted(ports):
        uid = get_account_id(account)
        if uid != None:
            for port in ports[account]:
                rules.append("-p tcp --sport {} -m owner --uid-owner {} -j RETURN".format(port, uid))
            rules.append("-m owner --uid-owner {} -j DROP".format(uid))
    # With many connections waiting, Linux answers without naming an account (SYN cookies). That is for
    # other devices only, not for connections on the device and from the containers of apps.
    rules += ["-o {} -m owner ! --socket-exists -j DROP".format(interface) for interface in ["lo", "mn-+"]]
    return rules

def get_service_ports_in_range(apps, first, last):
    # Ports of MyNode's services and apps that Linux could pick for a connection
    ports = list(WEB_PAGE_PORTS)
    for service in FIREWALL_CORE_SERVICES:
        ports += [port.replace("/tcp", "") for port in service["ports"]]
    for account_ports in ANSWER_PORTS.values():
        ports += account_ports
    for app in apps:
        if not app.get("package_errors"):
            ports += [app.get("http_port"), app.get("https_port"), app.get("internal_port")] + list(app.get("extra_ports") or [])
            ports += get_app_tcp_ports(app).values()
    return sorted({int(port) for port in ports if str(port).isdigit() and first <= int(port) <= last})

def get_source_port_matches(first, last, service_ports):
    # Connections from a port Linux does not pick
    matches = ["-p tcp ! --sport {}:{}".format(first, last)]
    for i in range(0, len(service_ports), 15):
        matches.append("-p tcp -m multiport --sports {}".format(",".join(map(str, service_ports[i:i + 15]))))
    return matches

def get_account_drop_rules(accounts, matches):
    rules = []
    for account in sorted(accounts):
        uid = get_account_id(account)
        if uid != None:
            rules += ["{} -m owner --uid-owner {} -j DROP".format(match, uid) for match in matches]
    return rules

def reserve_ports(ports):
    # Adds to the ports that are reserved already, such as by the owner
    try:
        with open(RESERVED_PORTS_FILE) as f:
            reserved = f.read().strip()
        with open(RESERVED_PORTS_FILE, "w") as f:
            f.write(",".join(([reserved] if reserved else []) + [str(port) for port in ports]))
    except Exception as e:
        log_message("ERROR: Reserving the ports of services failed - {}".format(str(e)))

def update_firewall_chain(command, table, chain, rules, match, direction="OUTPUT", protocol="tcp"):
    # Replaces the whole chain at once, then makes sure the matching packets go through it
    hook = [direction, "-p", protocol] + match + ["-j", chain]
    lines = ["*" + table, ":{} - [0:0]".format(chain)] + ["-A {} {}".format(chain, rule) for rule in rules] + ["COMMIT", ""]
    try:
        subprocess.run([command + "-restore", "-w", "--noflush"], input="\n".join(lines).encode(), check=True)
        if subprocess.call([command, "-w", "-t", table, "-C"] + hook, stderr=subprocess.DEVNULL) != 0:
            subprocess.check_call([command, "-w", "-t", table, "-I"] + hook)
    except Exception as e:
        log_message("ERROR: Updating the {} rules of {} failed - {}".format(command, chain, str(e)))

def update_app_port_rules(apps):
    # The first chain is for containers, and the second one uses it for accounts
    update_firewall_chain("iptables", "filter", WEB_PAGE_CHAIN, get_web_page_rules(apps), ["-i", "mn-+", "--syn"], "INPUT")
    update_firewall_chain("iptables", "filter", APP_PORT_CHAIN, get_app_port_rules(apps), ["--syn"])
    answer_ports = get_answer_ports(apps)
    answer_rules = get_answer_rules(answer_ports)
    with open(SOURCE_PORT_RANGE_FILE) as f:
        first, last = map(int, f.read().split())
    service_ports = get_service_ports_in_range(apps, first, last)
    container_ports = get_service_ports_in_range(apps, *CONTAINER_PORT_RANGE)
    # mynode-app-docker reserves the same ports in containers
    reserve_ports(sorted(set(service_ports + container_ports)))
    source_rules = get_account_drop_rules(answer_ports, get_source_port_matches(first, last, service_ports))
    app_udp_match = UDP_MATCH + ",".join(UDP_PORTS)
    udp_rules = get_account_drop_rules(set(answer_ports) - set(UDP_ROUTER_ACCOUNTS), [app_udp_match])
    udp_rules += get_account_drop_rules(UDP_ROUTER_ACCOUNTS, [UDP_MATCH + ",".join(UDP_PORTS + UDP_ROUTER_PORTS)])
    container_matches = get_source_port_matches(*CONTAINER_PORT_RANGE, container_ports) + [app_udp_match]
    container_rules = [match + " -j DROP" for match in container_matches]
    for command in ["iptables", "ip6tables"]:
        update_firewall_chain(command, "raw", ANSWER_CHAIN, answer_rules, ["--tcp-flags", "SYN,ACK", "SYN,ACK"])
        update_firewall_chain(command, "raw", SOURCE_CHAIN, source_rules, ["--tcp-flags", "SYN,ACK", "SYN"])
        update_firewall_chain(command, "raw", UDP_CHAIN, udp_rules, [], protocol="udp")
        update_firewall_chain(command, "mangle", CONTAINER_CHAIN, container_rules,
                              ["-i", "mn-+", "!", "-o", "mn-+", "-m", "conntrack", "--ctstate", "NEW"], "FORWARD", "all")

def get_firewall_public_overrides():
    for path in FIREWALL_PUBLIC_SETTINGS_FILES:
        if os.path.isfile(path):
            data = get_dictionary_file_cache(path)
            if isinstance(data, dict):
                return {k: v for k, v in data.items() if isinstance(k, str) and isinstance(v, bool)}
    return {}

def set_firewall_public_overrides(overrides):
    for path in FIREWALL_PUBLIC_SETTINGS_FILES:
        if os.path.isdir(os.path.dirname(path)):
            set_dictionary_file_cache(overrides, path)

def get_other_firewall_profile_names():
    # Profiles installed by other packages (ufw itself ships "SSH", "WWW", ...)
    names = []
    for path in glob.glob(os.path.join(os.path.dirname(FIREWALL_PROFILE_FILE), "*")):
        if path != FIREWALL_PROFILE_FILE:
            contents = to_string(get_file_contents(path))
            names += re.findall(r"^\[(.+)\]\s*$", contents, re.MULTILINE)
    return names

def get_firewall_profile_name(name, other_names):
    name = re.sub(r"[^A-Za-z0-9 ._-]", "", name).strip()
    if name == "" or not name[0].isalnum() or name.isdigit() or name in other_names:
        name = "MyNode " + name
    return name

def get_firewall_services(apps):
    services = []
    by_id = {}
    apps_by_name = {app["short_name"]: app for app in apps}
    for s in FIREWALL_CORE_SERVICES:
        app = apps_by_name.get(s.get("app", s["id"]))
        installed = app.get("is_installed", True) if app != None else True
        service = {"id": s["id"], "name": s["name"], "ports": list(s["ports"]), "installed": installed}
        services.append(service)
        by_id[s["id"]] = service

    for app in apps:
        app_ports = [app.get("http_port"), app.get("https_port")] + list(app.get("extra_ports") or [])
        ports = []
        for p in app_ports:
            if p in [None, ""]:
                continue
            if not str(p).isdigit():
                log_message("ERROR: Invalid port {} for application {}".format(p, app["short_name"]))
                continue
            if "{}/tcp".format(p) not in ports:
                ports.append("{}/tcp".format(p))
        if app["short_name"] in by_id:
            service = by_id[app["short_name"]]
            service["ports"] += [p for p in ports if p not in service["ports"]]
        elif len(ports) > 0:
            service = {"id": app["short_name"], "name": app["name"], "ports": ports,
                       "installed": app.get("is_installed", True)}
            services.append(service)
            by_id[app["short_name"]] = service

    overrides = get_firewall_public_overrides()
    other_names = get_other_firewall_profile_names()
    used_names = []
    for service in services:
        service["default_public"] = service["id"] in FIREWALL_DEFAULT_PUBLIC_SERVICES
        # Apps that are not installed are not listed in Settings, so they stay local-only
        service["public"] = service["installed"] and overrides.get(service["id"], service["default_public"])
        name = get_firewall_profile_name(service["name"], other_names)
        if name in used_names:
            name = get_firewall_profile_name("{} {}".format(service["name"], service["id"]), other_names)
        used_names.append(name)
        service["profile_name"] = name
        service["port_text"] = ", ".join(p.replace("/tcp", "").replace(":", "-") for p in service["ports"])
    return services

def get_firewall_profiles(service):
    # Split into profiles of at most 15 ports, grouped by protocol
    profiles = []
    current = []
    count = 0
    for port in service["ports"]:
        size = 2 if ":" in port else 1
        if count + size > FIREWALL_MAX_PORTS_PER_PROFILE:
            profiles.append(current)
            current = []
            count = 0
        current.append(port)
        count += size
    if len(current) > 0:
        profiles.append(current)

    result = []
    for i, ports in enumerate(profiles):
        name = service["profile_name"] if i == 0 else "{} {}".format(service["profile_name"], i + 1)
        tcp = [p.replace("/tcp", "") for p in ports if p.endswith("/tcp")]
        entries = []
        if len(tcp) > 0:
            entries.append(",".join(tcp) + "/tcp")
        entries += [p for p in ports if not p.endswith("/tcp")]
        result.append({"name": name, "ports": "|".join(entries)})
    return result

def get_firewall_profile_text(services):
    text = "# Generated by MyNode, do not edit\n"
    for service in services:
        for profile in get_firewall_profiles(service):
            text += "\n[{}]\ntitle={}\ndescription=MyNode service {}\nports={}\n".format(
                profile["name"], service["name"].replace("\n", " "), service["id"], profile["ports"])
    return text

def get_firewall_profile_names_in_file():
    names = []
    contents = to_string(get_file_contents(FIREWALL_PROFILE_FILE))
    if contents != "ERROR":
        for line in contents.splitlines():
            m = re.match(r"^\[(.+)\]$", line.strip())
            if m:
                names.append(m.group(1))
    return names

def get_ufw_added_rules():
    output = to_string(subprocess.check_output(["ufw", "show", "added"]))
    rules = []
    for line in output.splitlines():
        line = line.strip()
        if line.startswith("ufw "):
            rules.append(tuple(shlex.split(line)[1:]))
    return rules

def run_ufw(args):
    print("  ufw {}".format(" ".join(args)))
    try:
        subprocess.check_call(["ufw"] + list(args))
    except Exception as e:
        log_message("ERROR: ufw {} failed - {}".format(" ".join(args), str(e)))

def get_firewall_rule_app(rule):
    # Profile name used by a rule, or None
    if len(rule) == 2 and rule[0] == "allow":
        return rule[1]
    if len(rule) >= 2 and rule[-2] == "app":
        return rule[-1]
    return None

def update_firewall_rules(apps):
    with open(FIREWALL_LOCK_FILE, "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        update_firewall_rules_locked(apps)

def update_firewall_rules_locked(apps):
    print("Updating firewall rules...")
    services = get_firewall_services(apps)

    desired = []
    for service in services:
        for profile in get_firewall_profiles(service):
            if service["public"]:
                desired.append(("allow", profile["name"]))
            else:
                for source in FIREWALL_LOCAL_SOURCES:
                    desired.append(("allow", "from", source, "to", "any", "app", profile["name"]))

    managed_names = set(get_firewall_profile_names_in_file())
    text = get_firewall_profile_text(services)
    if to_string(get_file_contents(FIREWALL_PROFILE_FILE)) != text.strip():
        set_file_contents(FIREWALL_PROFILE_FILE, text)
        run_ufw(["app", "update", "all"])
    managed_names.update(get_firewall_profile_names_in_file())

    current = get_ufw_added_rules()

    # Add new rules before deleting old ones, so nothing that stays open closes in between
    for rule in desired:
        if rule not in current:
            run_ufw(rule)

    for rule in current:
        if rule not in desired and get_firewall_rule_app(rule) in managed_names:
            run_ufw(("delete",) + rule)

    # Delete the "ufw allow <port>" rules (any source) earlier versions added: the ports above, and
    # any such rule with MyNode's "allow ..." comment, which covers removed features and old app
    # ports. Rules without a comment that are not MyNode ports (PiVPN's, the owner's) are kept.
    legacy_ports = set(FIREWALL_LEGACY_PORTS)
    for service in services:
        for port in service["ports"]:
            legacy_ports.add(port.replace("/tcp", ""))
    for rule in current:
        if len(rule) < 2 or rule[0] != "allow" or not re.match(r"^\d+(:\d+)?(/(tcp|udp))?$", rule[1]):
            continue
        has_mynode_comment = len(rule) == 4 and rule[2] == "comment" and rule[3].startswith("allow ")
        if rule[1] in legacy_ports or has_mynode_comment:
            run_ufw(("delete", "allow", rule[1]))
