# The "sandbox" setting of an app: its service gets the settings in SANDBOX_FILE, and read_paths and
# write_paths add files and folders of the data drive that the app needs besides its own. An app with
# "plugdev" in linux_user_groups also gets the USB devices.
import re

SANDBOX_FILE = "/usr/share/mynode/mynode_app_sandbox.conf"
SANDBOX_SETTINGS = ["read_paths", "write_paths"]
SANDBOX_DATA_DIR = "/mnt/hdd/mynode"
# The sandbox has its own /dev, without USB devices. /dev/bus has only them, and the folder itself is
# added, so a device plugged in later is there too.
SANDBOX_USB_LINES = ["DeviceAllow=char-usb_device rw", "BindPaths=-/dev/bus"]
SANDBOX_PATH_REGEX = re.compile(r"/mnt/hdd/mynode(/[A-Za-z0-9_.-]+)+")

def is_valid_sandbox_path(path):
    return isinstance(path, str) and SANDBOX_PATH_REGEX.fullmatch(path) != None and \
        not any(part in [".", ".."] for part in path.split("/"))

# Returns the reasons the settings cannot be used, or an empty list
def get_app_sandbox_errors(app):
    settings = app.get("sandbox")
    if not isinstance(settings, dict):
        return ["sandbox must be an object, such as {} or {\"read_paths\": [\"/mnt/hdd/mynode/settings/.example\"]}"]

    errors = []
    for key in settings:
        if key not in SANDBOX_SETTINGS:
            errors.append("sandbox has unknown setting {}".format(key))
    for key in SANDBOX_SETTINGS:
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
    settings = app.get("sandbox")
    if not isinstance(settings, dict):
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
    if not lines:
        return None
    for folder in reversed(get_sandbox_parent_folders(app.get("short_name", ""), used_paths)):
        lines.insert(0, "TemporaryFileSystem={}:ro".format(folder))
    return "# Made by mynode-manage-apps init from the app's JSON file\n[Service]\n" + "\n".join(lines) + "\n"
