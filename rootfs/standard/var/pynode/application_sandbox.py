# The sandbox: an app's service gets the settings in SANDBOX_FILE, so it runs with only the app's own
# files. The "sandbox" setting of the app is false to run without it, or an object with read_paths and
# write_paths, the files and folders of the data drive that the app needs besides its own, and
# tasks_max, for an app that needs more processes and threads than SANDBOX_FILE allows. An app with
# "plugdev" in linux_user_groups also gets the USB devices and the USB serial ports. A built-in app is
# only in the sandbox when it has the setting. read_paths can also have the home folder of the app's
# own account, for an app that is installed there. LND and its apps (Loop, Pool and Lightning Terminal)
# can also list the lnd user's folders in /home/bitcoin.
import os
import re

SANDBOX_FILE = "/usr/share/mynode/mynode_app_sandbox.conf"
SANDBOX_PATH_SETTINGS = ["read_paths", "write_paths"]
SANDBOX_SETTINGS = SANDBOX_PATH_SETTINGS + ["tasks_max"]
SANDBOX_DATA_DIR = "/mnt/hdd/mynode"
# The sandbox has its own /dev, where a device plugged in later never shows up. An app with USB
# devices gets the device's /dev instead, and of the devices in it only the USB devices and the USB
# serial ports, which some wallets are. The file permissions still decide which of those it can open
# (see /etc/udev/rules.d). The serial ports are given by number, 166 for ttyACM and 188 for ttyUSB:
# systemd only knows a name once the driver is loaded, which may be after the app has started.
SANDBOX_USB_LINES = ["PrivateDevices=no", "DevicePolicy=closed", "DeviceAllow=char-usb_device rw",
                     "DeviceAllow=char-166 rw", "DeviceAllow=char-188 rw"]
# An app that is installed in the home folder of its account sees that folder, read-only, and none of
# the others. On Debian 10, systemd shows them all when ProtectSystem is strict, so these lines make
# the same files read-only without it.
SANDBOX_HOME_LINES = ["ProtectHome=no", "ProtectSystem=full", "ReadOnlyPaths=/", "ReadWritePaths=/dev /proc /sys",
                      "TemporaryFileSystem=/home:ro /root:ro /run/user:ro"]
# The lnd user's folders in /home/bitcoin and MyNode's settings there. Everything else in it is hidden.
SANDBOX_LND_USER = "lnd"
SANDBOX_LND_HOME_LINE = "TemporaryFileSystem=/home/bitcoin:ro"
SANDBOX_LND_HOME_FOLDERS = ["/home/bitcoin/" + name for name in [".lnd", ".loop", ".pool", ".lit", ".faraday", ".tapd", "lnd_backup"]]
SANDBOX_LND_HOME_PATHS = {"read_paths": SANDBOX_LND_HOME_FOLDERS + ["/home/bitcoin/.mynode"], "write_paths": SANDBOX_LND_HOME_FOLDERS}
# The owner's own settings for LND and Lightning Terminal: of each app, the first file that is there is
# used. They can name any file, also one that is not in the sandbox.
CUSTOM_CONFIG_FILES = {
    "lnd": ["/mnt/hdd/mynode/settings/lnd_custom.conf", "/mnt/hdd/mynode/settings/lnd_extra_config.conf"],
    "lit": ["/mnt/hdd/mynode/settings/lit_custom.conf"]
}
# Folders a custom config can name too: the sandbox shows the first two as they are, and
# mynode_gen_lnd_bitcoin_login.sh changes the names of Bitcoin's folder
CUSTOM_CONFIG_FOLDERS = ["/etc", "/usr", "/home/bitcoin/.bitcoin", "/mnt/hdd/mynode/bitcoin"]
SANDBOX_PATH_REGEX = re.compile(r"/mnt/hdd/mynode(/[A-Za-z0-9_.-]+)+")

def is_valid_sandbox_path(path):
    return isinstance(path, str) and SANDBOX_PATH_REGEX.fullmatch(path) != None and \
        not any(part in [".", ".."] for part in path.split("/"))

def is_valid_tasks_max(tasks_max):
    return type(tasks_max) == int and 0 < tasks_max <= 65536

def has_own_account(app):
    return app.get("linux_user", "bitcoin") not in ["bitcoin", "root", "admin"] and \
        app.get("linux_user_in_bitcoin_group", True) == False

def is_own_home(app, path):
    return has_own_account(app) and isinstance(path, str) and \
        re.fullmatch(r"/home/[a-z_][a-z0-9_-]*", path) != None and path == "/home/{}".format(app["linux_user"])

# The folders in /home/bitcoin that this app can list
def is_lnd_home_path(app, key, path):
    return has_own_account(app) and app["linux_user"] == SANDBOX_LND_USER and path in SANDBOX_LND_HOME_PATHS[key]

def uses_docker(app):
    return app.get("docker") != None or bool(app.get("requires_docker_image_installation"))

# Returns the app's sandbox settings, or None for an app that runs without the sandbox. It takes an
# app as written in its JSON file. An app that does not set "sandbox" is in it when it has its own
# account. A Docker app never is: its container is what limits it. false counts only for an app that
# App Permissions shows with full system access.
def get_app_sandbox_settings(app):
    settings = app.get("sandbox")
    if uses_docker(app) or (settings is False and app.get("access_type") == "exception"):
        return None
    if settings == None and not has_own_account(app):
        return None
    return settings if isinstance(settings, dict) else {}

# Returns the reasons the settings cannot be used, or an empty list
def get_app_sandbox_errors(app):
    settings = app.get("sandbox")
    if settings == None:
        return []
    if settings is False:
        if app.get("access_type") != "exception" or not app.get("access_note"):
            return ['"sandbox": false needs "access_type": "exception", and the reason in access_note']
        return []
    if not isinstance(settings, dict):
        return ["sandbox must be false or an object, such as {\"read_paths\": [\"/mnt/hdd/mynode/settings/.example\"]}"]

    errors = []
    for key in settings:
        if key not in SANDBOX_SETTINGS:
            errors.append("sandbox has unknown setting {}".format(key))
    if "tasks_max" in settings and not is_valid_tasks_max(settings["tasks_max"]):
        errors.append("sandbox tasks_max must be a number from 1 to 65536")
    for key in SANDBOX_PATH_SETTINGS:
        paths = settings.get(key, [])
        if not isinstance(paths, list):
            errors.append("sandbox {} must be a list of paths".format(key))
            continue
        for path in paths:
            if (key == "read_paths" and is_own_home(app, path)) or is_lnd_home_path(app, key, path):
                continue
            if not is_valid_sandbox_path(path):
                errors.append("sandbox {} has {}, which is not a plain path in /mnt/hdd/mynode/".format(key, repr(path)[0:100]))
    return errors

# Returns the folders above the paths that the sandbox has to make: not the ones SANDBOX_FILE lists,
# and not the ones in the app's own folder or in another of its paths
def get_sandbox_parent_folders(short_name, paths):
    present = [SANDBOX_DATA_DIR + "/settings", SANDBOX_DATA_DIR + "/" + short_name] + paths
    folders = []
    for path in paths:
        names = path[len(SANDBOX_DATA_DIR) + 1:].split("/")
        for i in range(1, len(names)):
            folder = SANDBOX_DATA_DIR + "/" + "/".join(names[:i])
            if folder not in folders and not any((folder + "/").startswith(p + "/") for p in present):
                folders.append(folder)
    return folders

# Returns the text of the settings file for one of the app's services, or None when it only needs
# SANDBOX_FILE. Paths that cannot be used are left out.
def get_app_sandbox_paths_config(app, service=None):
    settings = get_app_sandbox_settings(app)
    if settings == None:
        return None
    lines = []
    home_lines = []
    used_paths = []
    short_name = app.get("short_name", "")
    # SANDBOX_FILE finds the app's folders by the name of its service
    if service != None and service != short_name and is_valid_sandbox_path(SANDBOX_DATA_DIR + "/" + short_name):
        lines.append("BindPaths=-{}/{} -/opt/mynode/{}".format(SANDBOX_DATA_DIR, short_name, short_name))
        lines.append("BindReadOnlyPaths=-/var/lib/mynode/app_credentials/{}".format(short_name))
    for key, directive in [("read_paths", "BindReadOnlyPaths"), ("write_paths", "BindPaths")]:
        paths = settings.get(key, [])
        for path in paths if isinstance(paths, list) else []:
            if key == "read_paths" and is_own_home(app, path):
                home_lines.append("BindReadOnlyPaths=-{}".format(path))
            elif is_lnd_home_path(app, key, path):
                if SANDBOX_LND_HOME_LINE not in home_lines:
                    home_lines.append(SANDBOX_LND_HOME_LINE)
                home_lines.append("{}=-{}".format(directive, path))
            elif is_valid_sandbox_path(path):
                lines.append("{}=-{}".format(directive, path))
                used_paths.append(path)
    if home_lines:
        lines += SANDBOX_HOME_LINES + home_lines
    groups = app.get("linux_user_groups")
    if isinstance(groups, list) and "plugdev" in groups:
        lines += SANDBOX_USB_LINES
    if is_valid_tasks_max(settings.get("tasks_max")):
        lines.append("TasksMax={}".format(settings["tasks_max"]))
    if not lines:
        return None
    for folder in reversed(get_sandbox_parent_folders(short_name, used_paths)):
        lines.insert(0, "TemporaryFileSystem={}:ro".format(folder))
    return "# Made by mynode-manage-apps init from the app's JSON file\n[Service]\n" + "\n".join(lines) + "\n"

# Returns the files and folders that the settings in a config file of LND or Lightning Terminal name
def get_config_paths(text, home):
    paths = []
    for line in text.splitlines():
        name, separator, value = line.strip().partition("=")
        if name[:1] in ["#", ";"] or separator == "":
            continue
        value = value.strip().strip('"').replace("${HOME}", home).replace("$HOME", home)
        value = re.sub(r"^unix:/+", "/", value)
        value = re.sub(r"^~(?=/|$)", home, value)
        if value.startswith("/"):
            paths.append(os.path.normpath(value))
    return paths

# Returns the paths in the owner's own settings for LND and Lightning Terminal that these apps cannot
# use in the sandbox. LND does not start when it cannot use one of its files.
def get_custom_config_paths_outside(apps, config_files=CUSTOM_CONFIG_FILES):
    outside = []
    for app in apps:
        name = app.get("short_name")
        settings = get_app_sandbox_settings(app)
        config_file = next((f for f in config_files.get(name, []) if os.path.isfile(f)), None)
        if settings == None or config_file == None:
            continue
        with open(config_file, errors="replace") as f:
            paths = get_config_paths(f.read(), "/home/{}".format(app.get("linux_user")))
        folders = CUSTOM_CONFIG_FOLDERS + [SANDBOX_DATA_DIR + "/" + name]
        for key in SANDBOX_PATH_SETTINGS:
            folders += settings.get(key, [])
        outside += [p for p in paths if p not in outside and not any((p + "/").startswith(f + "/") for f in folders)]
    return outside
