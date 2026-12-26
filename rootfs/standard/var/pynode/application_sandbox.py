# The sandbox: an app's service gets the settings in SANDBOX_FILE, so it runs with only the app's own
# files. The "sandbox" setting of the app is false to run without it, or an object with read_paths and
# write_paths, the files and folders of the data drive that the app needs besides its own, and
# tasks_max, for an app that needs more processes and threads than SANDBOX_FILE allows. An app with
# "plugdev" in linux_user_groups also gets the USB devices and the USB serial ports. A built-in app is
# only in the sandbox when it has the setting.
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
SANDBOX_PATH_REGEX = re.compile(r"/mnt/hdd/mynode(/[A-Za-z0-9_.-]+)+")

def is_valid_sandbox_path(path):
    return isinstance(path, str) and SANDBOX_PATH_REGEX.fullmatch(path) != None and \
        not any(part in [".", ".."] for part in path.split("/"))

def is_valid_tasks_max(tasks_max):
    return type(tasks_max) == int and 0 < tasks_max <= 65536

def has_own_account(app):
    return app.get("linux_user", "bitcoin") not in ["bitcoin", "root", "admin"] and \
        app.get("linux_user_in_bitcoin_group", True) == False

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

# Returns the text of the app's own settings file, or None when it only needs SANDBOX_FILE.
# Paths that cannot be used are left out.
def get_app_sandbox_paths_config(app):
    settings = get_app_sandbox_settings(app)
    if settings == None:
        return None
    lines = []
    used_paths = []
    for key, directive in [("read_paths", "BindReadOnlyPaths"), ("write_paths", "BindPaths")]:
        paths = settings.get(key, [])
        for path in paths if isinstance(paths, list) else []:
            if is_valid_sandbox_path(path):
                lines.append("{}=-{}".format(directive, path))
                used_paths.append(path)
    groups = app.get("linux_user_groups")
    if isinstance(groups, list) and "plugdev" in groups:
        lines += SANDBOX_USB_LINES
    if is_valid_tasks_max(settings.get("tasks_max")):
        lines.append("TasksMax={}".format(settings["tasks_max"]))
    if not lines:
        return None
    for folder in reversed(get_sandbox_parent_folders(app.get("short_name", ""), used_paths)):
        lines.insert(0, "TemporaryFileSystem={}:ro".format(folder))
    return "# Made by mynode-manage-apps init from the app's JSON file\n[Service]\n" + "\n".join(lines) + "\n"
