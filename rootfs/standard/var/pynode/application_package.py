# Checks an app's folder before MyNode loads the app. app_sdk/create.py uses the same checks.
import json
import os
import re
import stat

ENV_NAME_REGEX = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")

# Reads the JSON file of the app in this folder. Everything that belongs to an app is named after
# its short_name, so that has to be the name of the folder.
def load_app_definition(app_dir):
    name = os.path.basename(app_dir)
    with open("{}/{}.json".format(app_dir, name), "r") as f:
        app = json.load(f)
    if not isinstance(app, dict) or app.get("short_name") != name:
        raise ValueError("short_name in {}.json must be \"{}\"".format(name, name))
    return app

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
