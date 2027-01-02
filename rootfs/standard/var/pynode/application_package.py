# Checks an app's folder before MyNode loads the app: its files, the settings in its JSON file and its
# service file. An app that does not pass is not loaded, and its Marketplace page shows why.
# app_sdk/create.py uses the same checks.
import json
import os
import pwd
import re
import stat

from application_access import is_docker_app_without_root
from application_nginx import get_app_nginx_errors, get_app_tcp_ports, to_port
from application_sandbox import get_app_sandbox_errors, get_app_sandbox_settings, uses_docker

ENV_NAME_REGEX = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
APP_NAME_REGEX = re.compile(r"[a-z][a-z0-9_]{0,31}")
TOR_NAME_REGEX = re.compile(r"[a-z0-9_]+")
# What each entry of these settings can be, as in mynode_app_credentials.sh
ACCESS_SETTINGS = {
    "bitcoin_rpc_methods": (re.compile(r"[a-z0-9]+"), "Bitcoin RPC method names, such as getblockchaininfo"),
    "lnd_permissions": (re.compile(r"uri:/[A-Za-z0-9_.]+/[A-Za-z0-9_]+|[a-z]+:[a-z]+"),
                        "LND permissions, such as uri:/lnrpc.Lightning/GetInfo or info:read"),
}

# The apps that come with MyNode, one name on each line. make_rootfs.sh writes it.
SHIPPED_APPS_FILE = "/usr/share/mynode/shipped_apps"

# Names an app cannot have, besides those of other apps and those that start with "mynode". An app's
# account, service, folders and other files are named after it, and these are taken.
RESERVED_NAMES = set((
    # MyNode's services
    "background bitcoin btcpayserver check_in docker docker_images drive_check electrs "
    "fan_control firewall glances lit lnd lnd_admin_files lnd_backup lnd_unlock lndconnect loop pool "
    "premium_plus_connect rotate_logs seed_bitcoin_peers usb_extras vpn www "
    # nginx and Tor files
    "corsproxy_btcrpc http_tor_www joinmarket_orderbook btc btcpay obwatcher ssh "
    # Folders on the data drive and in /opt/mynode
    "containerd corsproxy custom dojo faraday https_ca joininbox joinmarket mongodb quicksync rathole redis rtl_backup "
    "settings tapd tor_backup whirlpool "
    # Accounts and groups
    "adm admin backup bin daemon dialout disk games gnats i2psvc irc kmem list lp mail man messagebus mysql news "
    "nobody nogroup ntp nut pi pivpn postgres proxy root shadow src sshd staff sudo sync sys tty users utmp uucp uuidd "
    # Debian's services
    "avahi cron dbus getty i2pd networking nginx ntpsec openvpn rsyslog smartd systemd tor udev ufw"
).split())

# Ports an app cannot have, besides those of other apps
RESERVED_PORTS = set([
    22, 53, 80, 81, 443,                                # SSH, DNS, the web interface
    1900, 2189, 5351, 5353, 3493,                       # Local discovery, UPS
    3306, 5432, 6379, 27017, 27018,                     # Databases
    7656, 9040, 9050, 9051,                             # I2P, Tor
    8332, 8333, 8334, 8335, 8336, 18332, 18333, 28332, 28333, 28334, 28335, 38333,  # Bitcoin
    8081, 8281, 8443, 8444, 9735, 9911, 10009, 10080, 11010, 12010,                 # LND, Loop, Pool, LiT
    4224, 50001, 50002, 49392, 49393, 61392,            # Electrum Server, BTCPay Server
    51194, 61208, 61209, 61210, 26601, 27183, 28183, 28283, 62601, 62602,           # VPN, Glances, JoinMarket
] + list(range(8010, 8020)) + list(range(18010, 18020)))                            # USB Extras

# The settings an app can have, by the kind of value they hold. Any other name in the JSON file is left
# out: MyNode fills in the rest itself, and services, access_account and access_from are for built-in apps.
SETTING_KINDS = {
    "text on one line": """access_note access_type app_tile_button_text app_tile_default_status_text app_tile_name
        app_tile_running_status_text app_type category deprecated_reason download_source_sha256
        download_source_url download_type homepage_section journalctl_log_name latest_version linux_user log_file
        login_optional_since login_username name previous_install_folder short_description short_name tor_service_name""",
    "a link": "app_tile_button_href",
    "true or false": """always_open_with_https app_page_show_open_button app_tile_button_always_shown
        app_tile_button_open_app_directly
        can_enable_disable can_reinstall can_uninstall data_manageable download_skip hide_status_icon is_beta
        is_deprecated is_premium linux_user_in_bitcoin_group loop_macaroon requires_bitcoin
        requires_docker_image_installation requires_electrs requires_lightning show_on_application_page
        show_on_homepage show_on_marketplace_page show_on_status_page supports_app_page supports_testnet""",
    "a number": "homepage_order minimum_debian_version sdk_version",
    "a list of text": """access_uses bitcoin_rpc_methods installed_app_dependencies linux_user_groups lnd_permissions
        supported_archs""",
    "a list": "extra_ports",
    "a list of objects": "app_page_additional_buttons app_page_content version_overrides",
    "an object": "app_page_secret docker nginx",
    "an object with text": "author download_binary_url install_env_vars website",
    "text or a list of text": "description",
    "an object or false": "sandbox",
    "a port": "http_port https_port internal_port",
}
SETTINGS = {name: kind for kind, names in SETTING_KINDS.items() for name in names.split()}
# The settings an entry of version_overrides can have
OVERRIDE_SETTINGS = {"maximum_debian_version": "a number", "archs": "a list of text"}
OVERRIDE_SETTINGS.update({name: SETTINGS[name] for name in ["latest_version", "download_source_url", "download_source_sha256",
                                                            "download_binary_url", "install_env_vars"]})
# A link leads to a website, an app's page or the Bitcoin or Lightning page. A website has a public name: no
# address, and no name for devices on the local network (see LOCAL_HOST_SUFFIXES in device_info.py).
LINK_REGEX = re.compile(r"(#.*|/app/[a-z0-9_-]+/info|/bitcoin|/lnd|"
                        r"https?://([a-z0-9_-]+\.)+(?!(local|lan|home|arpa|localdomain|localhost|internal|onion)([:/?#]|$))"
                        r"[a-z][a-z0-9-]*(:[0-9]+)?([/?#].*)?)?", re.IGNORECASE | re.ASCII)
# plugdev: USB hardware wallets (see /etc/udev/rules.d). debian-tor: Tor's control port.
LINUX_USER_GROUPS = ["plugdev", "debian-tor"]
# Control characters and the other characters that can end a line
CONTROL_CHARACTER_REGEX = re.compile(r"[\x00-\x1f\x7f-\x9f\u2028\u2029]")

# Reads the JSON file of the app in this folder. Everything that belongs to an app is named after
# its short_name, so that has to be the name of the folder.
def load_app_definition(app_dir):
    name = os.path.basename(app_dir)
    with open("{}/{}.json".format(app_dir, name), "r") as f:
        app = json.load(f)
    if not isinstance(app, dict) or app.get("short_name") != name:
        raise ValueError("short_name in {}.json must be \"{}\"".format(name, name))
    # A setting that is null is as good as left out, except for internal_port, where it means none
    return {name: value for name, value in app.items() if name in SETTINGS and (value != None or name == "internal_port")}

def is_list_of(value, kind):
    return isinstance(value, list) and all(isinstance(v, kind) for v in value)

def is_setting_kind(value, kind):
    if kind == "text on one line":
        return isinstance(value, str) and CONTROL_CHARACTER_REGEX.search(value) == None
    if kind == "a link":
        return isinstance(value, str) and LINK_REGEX.fullmatch(value) != None
    if kind == "true or false":
        return isinstance(value, bool)
    if kind == "a number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if kind == "a list of text":
        return is_list_of(value, str)
    if kind == "a list":
        return isinstance(value, list)
    if kind == "a list of objects":
        return is_list_of(value, dict)
    if kind == "an object":
        return isinstance(value, dict)
    if kind == "an object with text":
        return isinstance(value, dict) and is_list_of(list(value.values()), str)
    if kind == "text or a list of text":
        return isinstance(value, str) or is_list_of(value, str)
    if kind == "an object or false":
        return isinstance(value, dict) or value is False
    return True     # Ports have their own check

# For the page of an app that cannot be used: it shows the app's links, but none that an app may not have
def remove_refused_links(app):
    for name in ["author", "website", "app_tile_button_href", "app_page_additional_buttons"]:
        if name in app and get_app_setting_kind_errors({name: app[name]}):
            del app[name]

# Returns the settings that hold another kind of value than they should, or an empty list
def get_app_setting_kind_errors(app):
    errors = []
    for name, value in app.items():
        if name in SETTINGS and value != None and not is_setting_kind(value, SETTINGS[name]):
            errors.append("{} must be {}".format(name, SETTINGS[name]))
    if errors:
        return errors

    for name in ["author", "website"]:
        if not is_setting_kind((app.get(name) or {}).get("link", ""), "a link"):
            errors.append("The link of {} must lead to a website, with https:// or http://".format(name))
    for button in app.get("app_page_additional_buttons") or []:
        if not is_setting_kind(button.get("title"), "text on one line") or not is_setting_kind(button.get("href"), "a link"):
            errors.append("app_page_additional_buttons needs a title and an href for each button, which leads to a website, /app/<name>/info, /bitcoin or /lnd")
    for section in app.get("app_page_content") or []:
        if not is_setting_kind(section.get("heading"), "text on one line") or not is_setting_kind(section.get("content"), "a list of text"):
            errors.append("app_page_content needs a heading and a content list for each part")
    for override in app.get("version_overrides") or []:
        for name, value in override.items():
            if name not in OVERRIDE_SETTINGS or not is_setting_kind(value, OVERRIDE_SETTINGS[name]):
                errors.append("version_overrides cannot have this {}".format(name))
    for name, (regex, text) in ACCESS_SETTINGS.items():
        # ["*"] is every Bitcoin RPC method
        all_methods = name == "bitcoin_rpc_methods" and app.get(name) == ["*"]
        if not all_methods and not all(regex.fullmatch(value) for value in app.get(name) or []):
            errors.append("{} must be a list of {}".format(name, text))
    for group in app.get("linux_user_groups") or []:
        if group not in LINUX_USER_GROUPS:
            errors.append("linux_user_groups can only have {}".format(" and ".join(LINUX_USER_GROUPS)))
    return errors

# The names of the apps that come with MyNode, or None when there is no list (the mocked web interface)
def get_shipped_app_names():
    try:
        with open(SHIPPED_APPS_FILE, "r") as f:
            return f.read().split()
    except IOError:
        return None

# Whether MyNode uses this name itself, so there cannot be an app with it
def is_reserved_app_name(name):
    return name in RESERVED_NAMES or name.startswith("mynode")

# Whether there cannot be an app with this name. An app that does not come with MyNode cannot have the
# name of one of the system's accounts either: those have numbers below 1000, unlike accounts of apps.
def is_taken_app_name(name, shipped):
    if is_reserved_app_name(name):
        return True
    try:
        return not shipped and pwd.getpwnam(name).pw_uid < 1000
    except KeyError:
        return False

# Returns the reasons the files in the app's folder cannot be used, or an empty list
def get_app_folder_errors(app_dir):
    errors = []
    for root, dirs, files in os.walk(app_dir):
        for name in dirs + files:
            path = os.path.join(root, name)
            mode = os.lstat(path).st_mode
            if not stat.S_ISREG(mode) and not stat.S_ISDIR(mode):
                errors.append("{} is a link or a special file, not a plain one".format(os.path.relpath(path, app_dir)))
    return errors

# Returns the variables for the app's install and uninstall scripts, as NAME=value
def get_app_script_variables(app):
    variables = {"VERSION": app["latest_version"], "INSTALL_FOLDER": app["install_folder"], "STORAGE_FOLDER": app["storage_folder"]}
    variables.update(app["install_env_vars"] or {})
    for name in variables:
        if not ENV_NAME_REGEX.fullmatch(name):
            raise ValueError("install_env_vars has a name that cannot be used: {}".format(name))
    return ["{}={}".format(name, value) for name, value in variables.items()]

# A port has one spelling, without a zero in front
def is_app_port(value):
    return re.fullmatch(r"[1-9][0-9]{0,4}", str(value)) != None and int(value) < 65536 and not isinstance(value, bool)

# The ports the app uses: the ones it can be opened at, then the ones only the device itself reaches
def get_app_ports(app):
    ports = [app.get("http_port"), app.get("https_port")] + list(app.get("extra_ports") or [])
    ports.append(app["internal_port"] if "internal_port" in app else get_app_internal_port(app))
    ports += get_app_tcp_ports(app).values()
    return [int(p) if is_app_port(p) else p for p in ports if p not in [None, ""]]

# The port the app listens on, behind nginx
def get_app_internal_port(app):
    if "internal_port" in app:
        return to_port(app["internal_port"])
    http_port = to_port(app.get("http_port"))
    return http_port + 10000 if http_port != None else None     # See get_default_internal_port()

# Returns the reasons the nginx setting cannot be used, or an empty list
def get_app_nginx_setting_errors(app, other_apps):
    if app.get("nginx") == None:
        if app.get("http_port") in [None, ""] and app.get("https_port") in [None, ""]:
            return []
        return ["http_port and https_port need the nginx setting, such as \"nginx\": {}"]
    errors = get_app_nginx_errors(dict(app, internal_port=get_app_internal_port(app)))
    if errors:
        return errors
    # A path can go to a port of the app, or to one that an app it depends on opens itself
    for path, port in app["nginx"].get("paths", {}).items():
        port = to_port(port)
        users = [other for other in other_apps if port in get_app_ports(other)]
        if port in get_app_ports(app) and not users:
            continue
        if len(users) == 1 and users[0]["short_name"] in (app.get("installed_app_dependencies") or []) and port in (users[0].get("extra_ports") or []) \
                and port not in [to_port(users[0].get("http_port")), to_port(users[0].get("https_port"))]:
            continue
        errors.append("nginx path {} goes to port {}, which is not a port of the app or one an app it depends on has in extra_ports".format(path, port))
    return errors

# Returns the reasons the app's settings cannot be used, or an empty list. other_apps has the settings
# of the apps whose names and ports are taken. shipped is whether the app comes with MyNode.
def get_app_settings_errors(app, other_apps, shipped):
    errors = get_app_setting_kind_errors(app)
    if errors:
        return errors
    name = app["short_name"]
    if not APP_NAME_REGEX.fullmatch(name):
        errors.append("short_name must be lowercase letters, digits and underscores, and start with a letter")
    if is_taken_app_name(name, shipped) or any(other["short_name"] == name for other in other_apps):
        errors.append("The name {} is taken".format(name))

    # The account decides what App Permissions says
    linux_user = app.get("linux_user", "bitcoin")
    if linux_user not in [name, "bitcoin", "root"]:
        errors.append("linux_user is {}, but an app can only have its own account ({}), bitcoin or root".format(linux_user, name))
    access_type = app.get("access_type", "")
    if linux_user == "root" and access_type not in ["", "exception"]:
        errors.append("linux_user cannot be root when access_type is {}".format(access_type))
    if is_docker_app_without_root(app):
        errors.append("It starts Docker itself. MyNode starts the container of an app that has the docker setting")
    errors += get_app_sandbox_errors(app)

    ports = get_app_ports(app)
    for port in ports:
        if not is_app_port(port):
            errors.append("{} is not a port".format(str(port)[0:40]))
        elif port in RESERVED_PORTS:
            errors.append("Port {} is used by MyNode".format(port))
        for other in other_apps:
            if port in get_app_ports(other):
                errors.append("Port {} is used by {}".format(port, other.get("name", other["short_name"])))

    if app.get("http_port") not in [None, ""] and str(app["http_port"]) == str(app.get("https_port")):
        errors.append("http_port and https_port are the same")

    tor_name = app.get("tor_service_name", name)
    if not isinstance(tor_name, str) or not TOR_NAME_REGEX.fullmatch(tor_name):
        errors.append("tor_service_name must be lowercase letters, digits and underscores")
    elif (tor_name != name and is_reserved_app_name(tor_name)) or \
            any(tor_name in [other["short_name"], other.get("tor_service_name")] for other in other_apps):
        errors.append("The tor_service_name {} is taken".format(tor_name))

    errors += get_app_nginx_setting_errors(app, other_apps)

    # Installing the app takes this folder over
    if app.get("previous_install_folder") != None and not shipped:
        errors.append("previous_install_folder is only for apps that come with MyNode")
    return list(dict.fromkeys(errors))

# What a service file can have. Any other setting could give the app more than its JSON file says.
SERVICE_SETTINGS = {
    "Unit": ["Description", "Wants", "After", "ConditionPathExists"],
    "Service": ["User", "Group", "WorkingDirectory", "EnvironmentFile", "UMask", "Type", "KillMode", "Restart", "RestartSec",
                "TimeoutSec", "SuccessExitStatus", "LimitNOFILE", "StandardOutput", "StandardError", "SyslogIdentifier",
                "ExecStartPre", "ExecStart", "ExecStartPost", "ExecStop", "ExecStopPost"],
    "Install": ["WantedBy"],
}
SERVICE_UNITS = ["bitcoin.service", "lnd.service", "loop.service", "electrs.service", "mynode.service",
                 "www.service", "docker_images.service", "network-online.target"]

# The commands a service can run as root, with a + in front
def get_app_root_steps(app):
    name = app["short_name"]
    steps = ["/usr/bin/wait_on_bitcoin.sh", "/usr/bin/wait_on_lnd.sh", "/usr/bin/mynode_app_credentials.sh prepare " + name,
             "/usr/bin/mynode_app_address.sh " + name]
    if name == "lndhub":
        steps.append("/usr/bin/mynode_copy_redis_data.sh")
    # In the sandbox, a step has to leave it first
    if get_app_sandbox_settings(app) != None:
        return ["/usr/bin/mynode_root_step.sh " + step for step in steps]
    if uses_docker(app):
        steps += ["/usr/bin/mynode-app-docker {} {}".format(action, name) for action in ["setup", "setup-stop", "run", "stop"]]
    return steps

# Returns the reason one line of the service file cannot be used, or None
def get_service_line_error(app, key, value):
    name = app["short_name"]
    linux_user = app.get("linux_user", "bitcoin")
    if key in ["User", "Group"]:
        if value != linux_user:
            return "{}={}, but linux_user is {}".format(key, value, linux_user)
    elif key in ["Wants", "After"]:
        units = SERVICE_UNITS + [d + ".service" for d in app.get("installed_app_dependencies") or []]
        for unit in value.split():
            if unit not in units:
                return "{} has {}, which is not one of MyNode's services or a dependency of the app".format(key, unit)
    elif key == "ConditionPathExists":
        if value != "!/var/lib/mynode/blocked_apps/" + name:
            return "{} cannot be {}".format(key, value)
    elif key == "EnvironmentFile":
        if value not in ["-/run/mynode/{}.env".format(name), "-/var/lib/mynode/app_credentials/{}/bitcoin_rpc.env".format(name)]:
            return "EnvironmentFile cannot be {}".format(value)
    elif key == "UMask":
        if value not in ["0022", "0027", "0077"]:
            return "UMask cannot be {}".format(value)
    elif key == "SuccessExitStatus":
        if value != "143":
            return "SuccessExitStatus cannot be {}".format(value)
    elif key in ["StandardOutput", "StandardError"]:
        if value not in ["journal", "syslog"]:
            return "{} cannot be {}".format(key, value)
    elif key == "WantedBy":
        if value != "multi-user.target":
            return "WantedBy cannot be {}".format(value)
    elif key.startswith("Exec"):
        prefix = re.match(r"[-@:!+|]*", value).group(0)
        command = value[len(prefix):]
        # Not a quote, an escape or space, so what is checked here is what systemd runs
        if not re.match(r"[/A-Za-z0-9_]", command):
            return "{} must start with the command itself, without quotes around it: {}".format(key, value[0:60])
        if ";" in value.split():
            return "{} has more than one command: put each on its own line".format(key)
        if "+" in prefix and "/usr/bin/mynode_root_step.sh " + command in get_app_root_steps(app):
            return "In the sandbox, this step has to go through mynode_root_step.sh: {}=+/usr/bin/mynode_root_step.sh {}".format(key, command)
        if "+" in prefix and (prefix != "+" or command not in get_app_root_steps(app)):
            return "This is not one of the steps that can run as root: {}".format(command)
        if "!" in prefix or "|" in prefix:
            return "{} cannot start with {}".format(key, prefix)
        if "+" not in prefix and re.search(r"(^|[\s/=;'\"])docker(-compose)?\s", value):
            return "It starts Docker itself. MyNode starts the container of an app that has the docker setting"
    return None

# Reads the text of a service file. Returns the lines MyNode installs, and the reasons it cannot be
# used. An app that runs as root can do anything already, so its file is used as it is.
def read_app_service(app, text):
    if app.get("access_type") == "removed":
        return [], ["An app with access_type removed has no service"]
    if app.get("linux_user") == "root":
        return text.split("\n"), []
    # systemd takes a carriage return as the end of a line
    if any(ord(c) < 32 and c not in "\n\t" for c in text):
        return [], ["The service file has a control character"]

    lines = []
    errors = []
    section = None
    has_user = False
    for line in text.split("\n"):
        line = line.strip()
        if line.endswith("\\"):
            errors.append("The service file has a line that goes on in the next one: {}".format(line[0:80]))
            continue
        if line == "" or line[0] in "#;":
            continue
        if line in ["[{}]".format(s) for s in SERVICE_SETTINGS]:
            section = line[1:-1]
            lines += ([""] if lines else []) + [line]
            continue
        setting = re.fullmatch(r"([A-Za-z]+)=(.*)", line)
        if section == None or setting == None:
            errors.append("The service file has a line that cannot be used: {}".format(line[0:80]))
            continue
        # systemd leaves out the space around the value too
        key, value = setting.group(1), setting.group(2).strip()
        if key == "Environment":
            errors.append("The service file sets Environment. Put it on the ExecStart line: /usr/bin/env NAME=value ...")
        elif key not in SERVICE_SETTINGS[section]:
            errors.append("The service file has {}, which cannot be used".format(key))
        else:
            error = get_service_line_error(app, key, value)
            if error != None:
                errors.append(error)
        has_user = has_user or key == "User"
        lines.append("{}={}".format(key, value))
    if not has_user:
        errors.append("The service file has no User, so it would run as root")
    return lines, list(dict.fromkeys(errors))

# Returns the text of the app's service as MyNode installs it, or None if it has none
def get_app_service(app, app_dir):
    path = "{}/{}.service".format(app_dir, app["short_name"])
    if not os.path.isfile(path):
        return None
    with open(path, "r") as f:
        lines, errors = read_app_service(app, f.read())
    if errors:
        raise ValueError("; ".join(errors))
    if app.get("linux_user") == "root":
        return "\n".join(lines)
    return "# Made by MyNode from {}. Changes made here are lost.\n".format(path) + "\n".join(lines) + "\n"

# Returns the reasons an app cannot be loaded, or an empty list
def get_app_package_errors(app, app_dir, other_apps, shipped=True):
    try:
        errors = get_app_folder_errors(app_dir)
        if errors:
            return errors
        errors = get_app_settings_errors(app, other_apps, shipped)
        # An upgrade can leave the files of older versions in the folder of an app that comes with MyNode
        if app.get("nginx") == None and not shipped and os.path.isdir(app_dir + "/nginx"):
            errors.append("It has its own nginx file. MyNode makes that file from the nginx setting")
        path = "{}/{}.service".format(app_dir, app["short_name"])
        if os.path.isfile(path):
            with open(path, "r") as f:
                errors += read_app_service(app, f.read())[1]
        return errors
    except Exception as e:
        return ["Its files could not be checked ({})".format(str(e))]

# Checks all apps. Returns the reasons for each app that cannot be loaded, by its name. When two apps
# want the same port or name, the one that comes with MyNode keeps it, then the one that is installed.
def get_all_app_package_errors(apps, apps_folder, builtin_apps, installed, shipped):
    def is_shipped(app):
        return shipped == None or app["short_name"] in shipped
    errors = {}
    loaded = list(builtin_apps)
    for app in sorted(apps, key=lambda a: (not is_shipped(a), a["short_name"] not in installed, a["short_name"])):
        name = app["short_name"]
        app_errors = get_app_package_errors(app, "{}/{}".format(apps_folder, name), loaded, is_shipped(app))
        if app_errors:
            errors[name] = app_errors
        else:
            loaded.append(app)
    return errors
