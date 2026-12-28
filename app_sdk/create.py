#!/usr/bin/env python3
# Create a new MyNode application from the template in app_sdk/sampleapp.
#
#   app_sdk/create.py              Create a new app
#   app_sdk/create.py check <app>  Check an app for missing files, placeholders, download pins and its ports
#   app_sdk/create.py check_doc    Check the settings table in doc/applications.md
#   app_sdk/create.py push <app> <device ip>  Copy an app to a device and install it
#
# The new app is written to rootfs/standard/usr/share/mynode_apps/<short_name>.
# See doc/applications.md for the app layout and all JSON settings.

import os
import re
import sys
import json
import shlex
import types
import shutil
import subprocess
from argparse import ArgumentParser

# The device's own code makes and checks what the nginx and sandbox settings ask for
sys.path.append(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "rootfs/standard/var/pynode"))
from application_access import is_docker_app_without_root
from application_nginx import get_app_nginx_config, get_app_nginx_errors
from application_package import get_app_folder_errors
from application_sandbox import get_app_sandbox_errors, get_app_sandbox_settings, has_own_account, uses_docker

REPO_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEMPLATE_DIR = os.path.join(REPO_DIR, "app_sdk/sampleapp")
APPS_DIR = os.path.join(REPO_DIR, "rootfs/standard/usr/share/mynode_apps")
HASHES_SCRIPT = "scripts/print_app_download_hashes.sh"
APP_INFO_FILE = "rootfs/standard/var/pynode/application_info.py"
APP_DOC_FILE = "doc/applications.md"
BUILTIN_APPS_FILE = "rootfs/standard/usr/share/mynode/application_info.json"
DOCKER_LAUNCHER_FILE = "rootfs/standard/usr/bin/mynode-app-docker"

# A Docker port mapping: "[ip:]host_port:container_port[/protocol]"
PORT_MAPPING = r'((?:\d{1,3}(?:\.\d{1,3}){3}:)?\d+:\d+(?:/[a-z]+)?)'

# Fields MyNode fills in itself. An app can set them, but they are not settings and are
# left out of the documented table.
RUNTIME_FIELDS = ["access", "current_version", "has_custom_version", "is_enabled", "release_version", "screenshots", "tor_address"]

# Documented fields that application_info.py never reads
DOC_ONLY_FIELDS = ["sdk_version", "supports_app_page"]


######################################################################################
## Prompts
######################################################################################
def prompt_yes_no(prompt, default_val=""):
    while True:
        default_prompt = "(yes/no)"
        if default_val != "":
            default_val = default_val.lower()
            if default_val in ["y", "yes"]:
                default_val = True
                default_prompt = "(Yes/no)"
            if default_val in ["n", "no"]:
                default_val = False
                default_prompt = "(yes/No)"

        answer = input("{} {} : ".format(prompt, default_prompt)).lower().strip()
        if answer in ["y", "yes"]:
            return True
        elif answer in ["n", "no"]:
            return False
        elif answer == "" and default_val != "":
            return default_val

def prompt_string(prompt, default_val=""):
    while True:
        default_prompt = ""
        if default_val != "":
            default_prompt = " ({})".format(default_val)
        answer = input("{}{} : ".format(prompt, default_prompt)).strip()
        if answer != "":
            return answer
        elif default_val != "":
            return default_val

def prompt_integer(prompt, default_val=""):
    while True:
        default_prompt = ""
        if default_val != "":
            default_prompt = " ({})".format(default_val)
        answer = input("{}{} : ".format(prompt, default_prompt)).strip()
        if answer != "":
            try:
                return int(answer)
            except ValueError:
                continue
        elif default_val != "":
            return int(default_val)


######################################################################################
## File helpers
######################################################################################
def generate_short_name(full_name):
    return re.sub(r'[^a-z_]', '', full_name.lower())

def replace_string_in_file(path, search, replace):
    if not os.path.isfile(path):
        return
    with open(path, "r") as f:
        contents = f.read()
    with open(path, "w") as f:
        f.write(contents.replace(str(search), str(replace)))

def update_app_info(app_json_path, key, value):
    with open(app_json_path, "r") as f:
        app_data = json.load(f)
    app_data[key] = value
    with open(app_json_path, "w") as f:
        json.dump(app_data, f, indent=4)
        f.write("\n")

def remove_app_info(app_json_path, key):
    with open(app_json_path, "r") as f:
        app_data = json.load(f)
    app_data.pop(key, None)
    with open(app_json_path, "w") as f:
        json.dump(app_data, f, indent=4)
        f.write("\n")


######################################################################################
## Checks
######################################################################################
def check_app(short_name, pins_are_errors=False):
    # pins_are_errors: report download and image pins that do not match latest_version as
    # errors, since the device refuses (or for {VERSION} pins, mis-tags) those downloads
    app_dir = os.path.join(APPS_DIR, short_name)
    errors = []
    warnings = []
    pin_problems = errors if pins_are_errors else warnings

    if not os.path.isdir(app_dir):
        return ["No app named {} in {}".format(short_name, APPS_DIR)], warnings

    try:
        with open("{}/{}.json".format(app_dir, short_name)) as f:
            app_data = json.load(f)
    except IOError:
        return ["Missing required file: {}.json".format(short_name)], warnings
    except ValueError as e:
        return ["{}.json is not valid JSON: {}".format(short_name, e)], warnings

    if app_data.get("short_name") != short_name:
        errors.append('short_name in {}.json must be "{}"'.format(short_name, short_name))

    errors += get_app_folder_errors(app_dir)

    required_files = ["{}.png".format(short_name)]
    # pre and post scripts are optional; the service only runs them if present
    for script in ["install", "uninstall"]:
        required_files.append("scripts/{}_{}.sh".format(script, short_name))
    for f in required_files:
        if not os.path.isfile(os.path.join(app_dir, f)):
            errors.append("Missing required file: {}".format(f))

    # Every app has the standard app page
    if os.path.isdir(os.path.join(app_dir, "www")) or "custom_app_page" in app_data:
        errors.append("Page code (www/ and custom_app_page) is not used: every app has the standard app page, made from its JSON file")
    secret = app_data.get("app_page_secret")
    if secret != None and (not isinstance(secret, dict) or not secret.get("title") or not is_safe_app_path(secret.get("file"))):
        errors.append('app_page_secret needs a title, and a file in the app\'s data folder: {"title": "Pairing Code", "file": "pairing_code.txt"}')

    # Leftover template placeholders
    for root, dirs, files in os.walk(app_dir):
        dirs[:] = [d for d in dirs if not d.startswith(".")]
        for name in files:
            path = os.path.join(root, name)
            try:
                with open(path) as f:
                    if "FILL_IN" in f.read():
                        warnings.append("Placeholder FILL_IN value in {}".format(os.path.relpath(path, app_dir)))
            except (UnicodeDecodeError, IOError):
                pass

    errors += check_version_overrides(app_data)

    # Downloads must be pinned to a hash, for each version
    for version_data in get_version_variants(app_data):
        if app_downloads_source(version_data):
            pinned = version_data.get("download_source_sha256", "")
            # The device uses at most 16 characters of the version (commit IDs are shortened)
            if not pinned or pinned.split()[0] != str(version_data.get("latest_version"))[0:16]:
                label = "" if version_data is app_data else " ({})".format(version_data.get("latest_version"))
                pin_problems.append("download_source_sha256 is missing or does not match latest_version" + label)

    # Docker images must be pinned to a digest for the tag latest_version pulls
    try:
        with open(os.path.join(app_dir, "scripts/install_{}.sh".format(short_name))) as f:
            install_src = f.read()
    except IOError:
        install_src = ""
    docker_images = get_marketplace_docker_images(short_name)
    if re.search(r'^[^#\n]*pull_app_docker_image', install_src, re.M) and not docker_images:
        warnings.append("Install script pulls a Docker image, but {} is not in MARKETPLACE_DOCKER_IMAGES in {}".format(short_name, HASHES_SCRIPT))
    env_vars = app_data.get("install_env_vars") or {}
    for var, image, tag_template in docker_images:
        tag = tag_template.replace("{VERSION}", str(app_data.get("latest_version", "")))
        # The pin is in install_env_vars if set there, otherwise in the install script
        pinned = env_vars.get(var)
        if pinned == None:
            m = re.search(r'^\s*{}="([^"]*)"'.format(re.escape(var)), install_src, re.M)
            pinned = m.group(1) if m else ""
        if "{VERSION}" in pinned:
            pin_problems.append("{} uses {{VERSION}}; pin the literal tag {} so a stale digest fails the install".format(var, tag))
        elif len(pinned.split()) != 2 or pinned.split()[0] != tag:
            pin_problems.append("{} is missing or does not match {}:{}".format(var, image, tag))

    port_errors, port_warnings = check_app_ports(short_name, app_dir, app_data)
    errors += port_errors
    warnings += port_warnings

    access_errors, access_warnings = check_app_access(short_name, app_dir, app_data)
    errors += access_errors
    warnings += access_warnings

    errors += check_app_command(short_name, app_data)

    errors += check_app_docker(short_name, app_dir, app_data)
    errors += check_app_sandbox(short_name, app_dir, app_data)
    if app_data.get("sandbox") is False and app_data.get("access_note"):
        warnings.append("Not in the sandbox: {}".format(app_data.get("access_note")))
    warnings += check_compose_files(short_name, app_dir)

    # A service that starts Docker itself needs the flag, or it is treated as an app without Docker
    # (Service Restrictions in doc/applications.md)
    try:
        with open(os.path.join(app_dir, "{}.service".format(short_name))) as f:
            service_src = re.sub(r"\\\n", " ", f.read())
    except IOError:
        service_src = ""
    if re.search(r"^Exec\w+=.*(^|[\s/=;'\"])docker(-compose)?\s", service_src, re.M) and not app_data.get("requires_docker_image_installation"):
        errors.append("The service starts Docker, but requires_docker_image_installation is false")

    # A file the service loads is one MyNode writes as root (Service Restrictions in doc/applications.md)
    for env_file in re.findall(r"^EnvironmentFile=-?(\S+)", service_src, re.M):
        if not env_file.startswith(("/run/mynode/", "/var/lib/mynode/app_credentials/{}/".format(short_name))):
            errors.append("EnvironmentFile {} is not in /run/mynode/ or the app's credentials folder".format(env_file))
    if re.search(r"^Environment=(.*[\s\"'])?PATH=", service_src, re.M):
        errors.append("Environment sets PATH for every step of the service; set it on the ExecStart line instead")

    return errors, warnings

# Match apply_version_override() in application_info.py
VERSION_OVERRIDE_SETTINGS = ["latest_version", "download_source_url", "download_source_sha256",
                             "download_binary_url", "install_env_vars"]
VERSION_OVERRIDE_CONDITIONS = ["maximum_debian_version", "archs"]

def get_version_variants(app_data):
    # The app's settings for the default version, then for each version in version_overrides
    variants = [app_data]
    overrides = app_data.get("version_overrides", [])
    if isinstance(overrides, list):
        for override in overrides:
            if isinstance(override, dict):
                variant = dict(app_data)
                variant.update({k: v for k, v in override.items() if k in VERSION_OVERRIDE_SETTINGS})
                variants.append(variant)
    return variants

def check_version_overrides(app_data):
    errors = []
    overrides = app_data.get("version_overrides", [])
    if not isinstance(overrides, list) or not all(isinstance(o, dict) for o in overrides):
        return ["version_overrides must be a list of entries"]
    for i, override in enumerate(overrides):
        label = "version_overrides entry {}".format(i + 1)
        if not any(c in override for c in VERSION_OVERRIDE_CONDITIONS):
            errors.append("{} matches every device: add {}".format(label, " or ".join(VERSION_OVERRIDE_CONDITIONS)))
        if not isinstance(override.get("maximum_debian_version", 0), int):
            errors.append("{}: maximum_debian_version must be a number".format(label))
        archs = override.get("archs", [])
        if not isinstance(archs, list) or not all(isinstance(a, str) for a in archs):
            errors.append("{}: archs must be a list of architectures".format(label))
        if not override.get("latest_version"):
            errors.append("{} has no latest_version".format(label))
        for key in override:
            if key not in VERSION_OVERRIDE_SETTINGS + VERSION_OVERRIDE_CONDITIONS:
                errors.append("{}: {} can't be overridden".format(label, key))
    return errors

# Apps outside the built-in list that may ask for every Bitcoin RPC method. Match
# ALL_RPC_METHODS_APPS in mynode_app_credentials.sh.
ALL_RPC_METHODS_APPS = ["specter"]

def check_app_access(short_name, app_dir, app_data):
    # The app's own Bitcoin RPC login and LND macaroon (see Bitcoin and Lightning Access in
    # doc/applications.md)
    errors = []
    warnings = []
    methods = app_data.get("bitcoin_rpc_methods", [])
    permissions = app_data.get("lnd_permissions", [])
    if methods == ["*"]:
        if short_name not in ALL_RPC_METHODS_APPS:
            errors.append('bitcoin_rpc_methods ["*"] (every method) is only for apps built into MyNode: list the methods the app calls')
            methods = []
    elif not isinstance(methods, list) or not all(isinstance(m, str) and re.fullmatch(r'[a-z0-9]+', m) for m in methods):
        errors.append("bitcoin_rpc_methods must be a list of Bitcoin RPC method names, such as getblockchaininfo")
        methods = []
    if not isinstance(permissions, list) or not all(isinstance(p, str) and re.fullmatch(r'uri:/[A-Za-z0-9_.]+/[A-Za-z0-9_]+|[a-z]+:[a-z]+', p) for p in permissions):
        errors.append('lnd_permissions must be a list of LND permissions, such as "uri:/lnrpc.Lightning/GetInfo" or "info:read"')
        permissions = []
    own_user = app_data.get("linux_user", "bitcoin") != "bitcoin" and app_data.get("linux_user_in_bitcoin_group", True) == False
    if app_data.get("linux_user") == "lnd":
        errors.append("linux_user cannot be lnd: that user is LND's own, and MyNode runs the app as bitcoin instead")

    groups = app_data.get("linux_user_groups", [])
    if not isinstance(groups, list) or not all(g in ["plugdev", "debian-tor"] for g in groups):
        errors.append('linux_user_groups must be a list with "plugdev", "debian-tor" or both')
    elif groups and app_data.get("linux_user", "bitcoin") in ["bitcoin", "root", "admin"]:
        errors.append("linux_user_groups needs the app to have its own linux_user")

    # A command-line tool uses the access of whoever starts it
    if own_user and app_data.get("requires_lightning") and not permissions and app_data.get("access_type") != "command_line":
        warnings.append("requires_lightning is true but lnd_permissions is empty, so the app gets no LND macaroon")

    service_path = os.path.join(app_dir, "{}.service".format(short_name))
    if not os.path.isfile(service_path):
        return errors, warnings
    with open(service_path) as f:
        pre_lines = [l.strip() for l in f if l.strip().startswith("ExecStartPre=")]

    def find(script):
        for i, line in enumerate(pre_lines):
            if "/usr/bin/" + script in line:
                return i, line
        return None, None

    # An app in the sandbox runs its root steps through ROOT_STEP_SCRIPT
    root_step = ROOT_STEP_SCRIPT + " " if get_app_sandbox_settings(app_data) != None else ""
    credentials_line = "ExecStartPre=+{}/usr/bin/mynode_app_credentials.sh prepare {}".format(root_step, short_name)
    credentials_index, line = find("mynode_app_credentials.sh")
    if line != None and line != credentials_line:
        errors.append("The credentials step must be: {}".format(credentials_line))
    if (methods or permissions or app_data.get("loop_macaroon")) and line == None:
        errors.append("The service must run {} to get the credentials bitcoin_rpc_methods, lnd_permissions and loop_macaroon ask for".format(credentials_line))

    # The wait scripts use the node's own credentials
    for script in ["wait_on_bitcoin.sh", "wait_on_lnd.sh"]:
        index, line = find(script)
        if line != None and own_user and not line.startswith("ExecStartPre=+"):
            errors.append("{} must run as root (ExecStartPre=+) for an app outside the bitcoin group".format(script))
        if script == "wait_on_lnd.sh" and permissions and credentials_index != None and (index == None or index > credentials_index):
            errors.append("ExecStartPre=/usr/bin/wait_on_lnd.sh must come before the credentials step")

    return errors, warnings

def is_safe_app_path(path):
    # Match SAFE_COMMAND_PATH_REGEX in utilities.py
    return isinstance(path, str) and re.fullmatch(r'[A-Za-z0-9_][A-Za-z0-9_.-]*(/[A-Za-z0-9_][A-Za-z0-9_.-]*)*', path) != None

def check_app_command(short_name, app_data):
    # A command-line tool (see Command-Line Tools in doc/applications.md)
    path = app_data.get("command_path")
    if path == None:
        return []
    errors = []
    if not is_safe_app_path(path):
        errors.append("command_path must be a file inside the install folder, such as bin/{}".format(short_name))
    if app_data.get("linux_user", "bitcoin") in ["bitcoin", "root", "admin"]:
        errors.append("command_path needs the app to have its own linux_user")
    if app_data.get("access_type") != "command_line":
        errors.append('command_path is for command-line tools: set access_type to "command_line"')
    return errors

# Runs a root step of an app in the sandbox with the device's view of the files
ROOT_STEP_SCRIPT = "/usr/bin/mynode_root_step.sh"

def check_app_sandbox(short_name, app_dir, app_data):
    # An app that does not use Docker runs with only its own files (see Sandbox in doc/applications.md)
    settings = app_data.get("sandbox")
    errors = get_app_sandbox_errors(app_data)
    if settings is False:
        return errors
    if uses_docker(app_data):
        return errors + (["sandbox is not for Docker apps"] if settings != None else [])

    try:
        with open(os.path.join(app_dir, "{}.service".format(short_name))) as f:
            service_src = re.sub(r"\\\n", " ", f.read())
    except IOError:
        return errors + (["sandbox is set, but {}.service is missing".format(short_name)] if settings != None else [])
    if not has_own_account(app_data):
        errors.append("The sandbox needs the app to have its own linux_user, with linux_user_in_bitcoin_group false")
    if app_data.get("services", [short_name]) != [short_name]:
        errors.append("The sandbox needs the app to have one service, named {}".format(short_name))
    for setting, command in re.findall(r"^(Exec\w+)\s*=\s*[-@:!]*\+[-@:!+]*\s*(.*)$", service_src, re.M):
        if not command.startswith(ROOT_STEP_SCRIPT + " /"):
            errors.append("In the sandbox, a root step must go through {}: {}=+{} {}".format(ROOT_STEP_SCRIPT, setting, ROOT_STEP_SCRIPT, command))
    if re.search(r"^(StandardInput\s*=\s*tty|TTYPath\s*=)", service_src, re.M):
        errors.append("The service uses a terminal device (StandardInput=tty or TTYPath), which is not there in the sandbox")
    return errors

def load_docker_launcher():
    # The launcher checks the docker setting on the device; use its rules here. It has no .py
    # name, so it is run into a module by hand (which also leaves no __pycache__ in the rootfs).
    path = os.path.join(REPO_DIR, DOCKER_LAUNCHER_FILE)
    module = types.ModuleType("mynode_app_docker")
    with open(path) as f:
        exec(compile(f.read(), path, "exec"), module.__dict__)
    return module

# docker or docker-compose where a shell script has a command
DOCKER_COMMAND_REGEX = re.compile(r"^[^#\n]*?(?:^|[;&|({!]|\b(?:then|do|else|if|while|sudo|exec)\b)\s*(?:\w+=\S*\s+)*(?:/usr(?:/local)?/bin/)?docker(?:-compose)?(?:\s|$)", re.M)
# MyNode's shell helpers that run Docker
DOCKER_HELPER_REGEX = re.compile(r"^[^#\n]*\b(?:pull_app_docker_image|remove_docker_images_by_name)\b", re.M)

def check_app_docker(short_name, app_dir, app_data):
    # An app started by mynode-app-docker (see Docker Launcher in doc/applications.md)
    if is_docker_app_without_root(app_data):
        return ['A Docker app needs the "docker" setting, or linux_user "root", which App Permissions shows as full access. MyNode does not run it otherwise']
    if app_data.get("docker") == None:
        return []
    launcher = load_docker_launcher()
    errors = launcher.check_docker_block(app_data)
    if errors:
        return errors
    containers = launcher.get_containers(app_data)

    if not app_data.get("requires_docker_image_installation"):
        errors.append("docker is set, but requires_docker_image_installation is false")
    gets_credentials = app_data.get("bitcoin_rpc_methods") or app_data.get("lnd_permissions") or app_data.get("loop_macaroon")
    if any(c["credentials_path"] != None for c in containers) and not gets_credentials:
        errors.append("docker credentials_path is set, but the app asks for no credentials (bitcoin_rpc_methods, lnd_permissions, loop_macaroon)")

    # MyNode gets the image when the app is installed, since the app's own user cannot use Docker
    for container in containers:
        label, digest_name = "docker", "IMAGE_DIGEST"
        if container["name"] != None:
            label = "docker container {}".format(container["name"])
            digest_name = "{}_IMAGE_DIGEST".format(container["name"].upper().replace("-", "_"))
            if os.path.isdir(os.path.join(os.path.dirname(app_dir), "{}-{}".format(short_name, container["name"]))):
                errors.append("{} has the name of another app".format(label))
        if container["pull"] == None and not container["build"]:
            errors.append("{} needs pull or build, so MyNode can get the image when the app is installed".format(label))
        if container["pull"] != None:
            image, tag_template = container["pull"].split(":", 1)
            if [digest_name, image, tag_template] not in get_marketplace_docker_images(short_name):
                errors.append("{0} pull needs the line '{1} {2} {3} {4}' in MARKETPLACE_DOCKER_IMAGES in {5}, and its digest as {2} in install_env_vars".format(label, short_name, digest_name, image, tag_template, HASHES_SCRIPT))
    scripts_dir = os.path.join(app_dir, "scripts")
    for script in sorted(os.listdir(scripts_dir)) if os.path.isdir(scripts_dir) else []:
        if not script.endswith(".sh"):
            continue
        with open(os.path.join(scripts_dir, script)) as f:
            script_src = f.read()
        if DOCKER_COMMAND_REGEX.search(script_src) or DOCKER_HELPER_REGEX.search(script_src):
            errors.append("scripts/{} runs Docker, which the app's own user cannot do when docker is set".format(script))

    try:
        with open(os.path.join(app_dir, "{}.service".format(short_name))) as f:
            service_src = re.sub(r"\\\n", " ", f.read())
    except IOError:
        return errors
    # What the container is given is in the app JSON
    if re.search(r"^EnvironmentFile=", service_src, re.M):
        errors.append("The service has EnvironmentFile; with docker set, put the values in docker env instead")
    # The launcher needs root, whatever user the rest of the service runs as
    steps = [("ExecStart", "run"), ("ExecStop", "stop")]
    if containers[0]["setup"]:
        steps += [("ExecStartPre", "setup"), ("ExecStartPre", "setup-stop"), ("ExecStopPost", "setup-stop")]
    for setting, step in steps:
        line = "{}=+/usr/bin/mynode-app-docker {} {}".format(setting, step, short_name)
        if not re.search(r"^{}\s*$".format(re.escape(line)), service_src, re.M):
            errors.append("The service must have the line: {}".format(line))
    if re.search(r"^Exec\w+=.*(^|[\s/=;'\"])docker(-compose)?\s", service_src, re.M):
        errors.append("The service starts Docker itself; with docker set, only mynode-app-docker does")
    return errors

COMPOSE_FILE_REGEX = re.compile(r"^(docker-)?compose[A-Za-z0-9._-]*\.ya?ml$")
DOCKER_SOCKETS = ["/var/run/docker.sock", "/run/docker.sock"]

def get_compose_bind_source(volume):
    # The host path a compose volume entry mounts, or None for a named volume
    if isinstance(volume, dict):
        return str(volume.get("source", "")) if volume.get("type") == "bind" else None
    source = str(volume).split(":")[0]
    return source if source.startswith(("/", ".", "~", "$")) else None

def check_compose_files(short_name, app_dir):
    # Notes on the app's compose files. These are warnings: they do not fail the check.
    paths = []
    for root, dirs, files in os.walk(app_dir):
        dirs[:] = [d for d in dirs if not d.startswith(".")]
        paths += [os.path.join(root, name) for name in files if COMPOSE_FILE_REGEX.match(name)]
    if not paths:
        return []
    try:
        import yaml
    except ImportError:
        return ["Compose files were not checked: PyYAML is not installed (pip install pyyaml)"]

    warnings = []
    data_folder = "/mnt/hdd/mynode/{}".format(short_name)
    for path in sorted(paths):
        label = os.path.relpath(path, app_dir)
        try:
            with open(path) as f:
                compose = yaml.safe_load(f)
        except (IOError, yaml.YAMLError) as e:
            warnings.append("{} could not be read: {}".format(label, str(e).split("\n")[0]))
            continue
        services = compose.get("services") if isinstance(compose, dict) else None
        if not isinstance(services, dict):
            continue
        for name, service in sorted(services.items()):
            if not isinstance(service, dict):
                continue
            where = "{} service {}".format(label, name)
            user = str(service.get("user", "")).strip()
            if user == "":
                warnings.append("{} has no user:, so it runs as the image's user (often root)".format(where))
            elif user.split(":")[0] in ["0", "root"]:
                warnings.append("{} runs as root".format(where))
            if "ALL" not in [str(c).upper() for c in (service.get("cap_drop") or [])]:
                warnings.append("{} does not drop its capabilities (cap_drop: [ALL])".format(where))
            if service.get("privileged"):
                warnings.append("{} is privileged".format(where))
            if service.get("network_mode") == "host":
                warnings.append("{} uses the host network".format(where))
            for volume in service.get("volumes") or []:
                source = get_compose_bind_source(volume)
                if source == None:
                    continue
                if source in DOCKER_SOCKETS:
                    warnings.append("{} mounts the Docker socket".format(where))
                elif source != data_folder and not source.startswith(data_folder + "/"):
                    warnings.append("{} mounts {}, which is outside the app's data folder {}".format(where, source, data_folder))
            for port in service.get("ports") or []:
                # check_app_ports() already covers the "host:container" forms
                if isinstance(port, dict):
                    if "published" in port and port.get("host_ip") != "127.0.0.1":
                        warnings.append("{} publishes port {} on all interfaces".format(where, port["published"]))
                elif not re.fullmatch(PORT_MAPPING, str(port)):
                    warnings.append("{} publishes {}, which is not a 127.0.0.1:port:port mapping".format(where, port))
    return warnings

def to_port(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None

def get_internal_port(app_data):
    # Same default as application_info.py: the HTTP port plus 10000, unless set (or set to null)
    if "internal_port" in app_data:
        return to_port(app_data["internal_port"])
    http_port = to_port(app_data.get("http_port"))
    return http_port + 10000 if http_port != None else None

def get_public_ports(app_data):
    ports = [app_data.get("http_port"), app_data.get("https_port")] + list(app_data.get("extra_ports") or [])
    return [to_port(p) for p in ports if to_port(p) != None]

def load_all_apps():
    apps = {}
    try:
        with open(os.path.join(REPO_DIR, BUILTIN_APPS_FILE)) as f:
            for app in json.load(f):
                apps[app["short_name"]] = app
    except (IOError, ValueError, KeyError):
        pass
    if os.path.isdir(APPS_DIR):
        for name in os.listdir(APPS_DIR):
            try:
                with open(os.path.join(APPS_DIR, name, name + ".json")) as f:
                    apps[name] = json.load(f)
            except (IOError, ValueError):
                pass
    return apps

def find_docker_publishes(app_dir):
    # Every port mapping a service, script or compose file publishes, as (file, mapping)
    found = []
    for root, dirs, files in os.walk(app_dir):
        dirs[:] = [d for d in dirs if not d.startswith(".")]
        for name in files:
            if not name.endswith((".service", ".sh", ".yml", ".yaml")):
                continue
            path = os.path.join(root, name)
            try:
                with open(path) as f:
                    lines = f.read().split("\n")
            except (UnicodeDecodeError, IOError):
                continue
            for line in lines:
                if line.lstrip().startswith("#"):
                    continue
                for m in re.finditer(r'(?:--publish|-p)[ =]["\']?' + PORT_MAPPING, line):
                    found.append((os.path.relpath(path, app_dir), m.group(1)))
                if name.endswith((".yml", ".yaml")):
                    m = re.match(r'\s*-\s*["\']?' + PORT_MAPPING + r'["\']?\s*$', line)
                    if m:
                        found.append((os.path.relpath(path, app_dir), m.group(1)))
    return found

def check_app_ports(short_name, app_dir, app_data):
    # The app listens on 127.0.0.1:<internal_port> and nginx serves its public ports
    # (see Ports in doc/applications.md)
    errors = []
    warnings = []
    internal_port = get_internal_port(app_data)
    public_ports = get_public_ports(app_data)

    for path, mapping in find_docker_publishes(app_dir):
        parts = mapping.split("/")[0].split(":")
        if len(parts) == 2:
            errors.append("{} publishes port {} on all interfaces; publish it on 127.0.0.1:{}".format(path, parts[0], internal_port))
        elif parts[0] != "127.0.0.1":
            errors.append("{} publishes port {} on {}; publish it on 127.0.0.1".format(path, parts[1], parts[0]))
        elif internal_port == None:
            errors.append("{} publishes 127.0.0.1:{} but internal_port is not set".format(path, parts[1]))
        elif int(parts[1]) != internal_port:
            errors.append("{} publishes 127.0.0.1:{} but internal_port is {}".format(path, parts[1], internal_port))

    nginx_file = "nginx/https_{}.conf".format(short_name)
    try:
        with open(os.path.join(app_dir, nginx_file)) as f:
            nginx_conf = f.read()
    except IOError:
        nginx_conf = ""
    # An app that sets nginx gets its config made by MyNode, from the same code the device runs
    if app_data.get("nginx") != None:
        if nginx_conf != "":
            errors.append("{} and the nginx setting are both present; keep one".format(nginx_file))
        nginx_app_data = dict(app_data)
        nginx_app_data["internal_port"] = internal_port
        for e in get_app_nginx_errors(nginx_app_data):
            errors.append(e)
        nginx_file = "the nginx setting"
        nginx_conf = get_app_nginx_config(nginx_app_data) or ""
    nginx_ports = [int(p) for p in re.findall(r'^\s*listen\s+(?:\S+:)?(\d+)', nginx_conf, re.M)]
    for port in nginx_ports:
        if port not in public_ports:
            errors.append("{} listens on {}, which is not http_port, https_port or in extra_ports".format(nginx_file, port))
    # Ports of every other app
    other_apps_ports = {}
    for name, other in load_all_apps().items():
        if name != short_name:
            other_internal = get_internal_port(other)
            other_apps_ports[name] = set(get_public_ports(other) + ([other_internal] if other_internal != None else []))

    for port in sorted(set(re.findall(r'proxy_pass\s+https?://(?:127\.0\.0\.1|localhost):(\d+)', nginx_conf))):
        # Apps without an internal port, nginx proxying to its own server blocks, and routes to
        # another app's ports (an API the app depends on) are fine
        port = int(port)
        if internal_port == None or port == internal_port or port in nginx_ports:
            continue
        if any(port in ports for ports in other_apps_ports.values()):
            continue
        warnings.append("{} proxies to port {}, not internal_port {}".format(nginx_file, port, internal_port))

    # No port may be used by another app
    own_ports = set(public_ports + ([internal_port] if internal_port != None else []))
    for name, ports in sorted(other_apps_ports.items()):
        for port in sorted(own_ports & ports):
            errors.append("Port {} is also used by {}".format(port, name))

    return errors, warnings

def get_marketplace_docker_images(short_name):
    # The app's (pin variable, image, tag with {VERSION}) entries in MARKETPLACE_DOCKER_IMAGES
    with open(os.path.join(REPO_DIR, HASHES_SCRIPT)) as f:
        m = re.search(r'^MARKETPLACE_DOCKER_IMAGES="([^"]*)"', f.read(), re.M)
    images = []
    for line in (m.group(1).split("\n") if m else []):
        parts = line.split()
        if len(parts) == 4 and parts[0] == short_name:
            images.append(parts[1:])
    return images

def app_downloads_source(app_data):
    return not app_data.get("download_skip", False) and app_data.get("download_type", "source") == "source"

def check_doc():
    # Every setting an app can put in its JSON file should be in the doc's settings table.
    # Settings are the fields application_info.py defaults with 'if not "x" in app', plus any
    # it reads with app_data.get(). Fields it always overwrites are not settings.
    with open(os.path.join(REPO_DIR, APP_INFO_FILE)) as f:
        app_info_src = f.read()
    with open(os.path.join(REPO_DIR, APP_DOC_FILE)) as f:
        doc_src = f.read()

    code_fields = set(re.findall(r'if not "([a-z_0-9]+)" in app', app_info_src))
    code_fields |= set(re.findall(r'app_data\.get\("([a-z_0-9]+)"', app_info_src))
    code_fields -= set(RUNTIME_FIELDS)
    doc_fields = set(re.findall(r'^\| <sub>([a-z_0-9]+)\s', doc_src, re.M))

    errors = []
    for field in sorted(code_fields - doc_fields):
        errors.append("{} is used by {} but is not in the {} settings table".format(field, APP_INFO_FILE, APP_DOC_FILE))
    for field in sorted(doc_fields - code_fields - set(DOC_ONLY_FIELDS)):
        # Documented settings that are read somewhere else in application_info.py are fine
        if '"{}"'.format(field) not in app_info_src:
            errors.append("{} is in the {} settings table but is not used by {}".format(field, APP_DOC_FILE, APP_INFO_FILE))

    for e in errors:
        print("Error: " + e)
    if errors:
        print("")
        print("Update the settings table in {}, or add the field to RUNTIME_FIELDS".format(APP_DOC_FILE))
        print("or DOC_ONLY_FIELDS in {} if it is not an app setting.".format(os.path.relpath(os.path.abspath(__file__), REPO_DIR)))
        exit(1)
    print("{} documents all {} app settings.".format(APP_DOC_FILE, len(doc_fields)))

def print_check_results(errors, warnings):
    for w in warnings:
        print("Warning: " + w)
    for e in errors:
        print("Error: " + e)


######################################################################################
## Commands
######################################################################################
def add_to_hashes_script(short_name):
    # Add app to MARKETPLACE_APPS so its source download hash is printed
    script = os.path.join(REPO_DIR, HASHES_SCRIPT)
    with open(script) as f:
        lines = f.read().split("\n")
    for i, line in enumerate(lines):
        if line.startswith('MARKETPLACE_APPS="'):
            apps = line[len('MARKETPLACE_APPS="'):].rstrip('"').split()
            if short_name not in apps:
                lines[i] = 'MARKETPLACE_APPS="{}"'.format(" ".join(sorted(apps + [short_name])))
                with open(script, "w") as f:
                    f.write("\n".join(lines))
            return True
    return False

def create():
    # Prompt for data
    full_app_name = prompt_string("Enter the application name (Ex. BTCPay Server)")
    short_name = generate_short_name(full_app_name)
    short_name = prompt_string("Enter the application identifier", short_name)
    app_dir = os.path.join(APPS_DIR, short_name)

    if os.path.exists(app_dir):
        print("App {} already exists. Exiting.".format(short_name))
        exit(1)

    # Copy the template
    shutil.copytree(TEMPLATE_DIR, app_dir)

    # Replace sampleapp with shortname
    app_json_file = "{}/sampleapp.json".format(app_dir)
    service_file = app_dir + "/sampleapp.service"
    update_app_info(app_json_file, "name", full_app_name)
    update_app_info(app_json_file, "app_tile_name", full_app_name)
    update_app_info(app_json_file, "linux_user", short_name)    # Matches User= in the service file
    replace_string_in_file(service_file,                            "sampleapp", short_name)
    replace_string_in_file(app_dir+"/sampleapp.json",               "sampleapp", short_name)
    replace_string_in_file(app_dir+"/scripts/install_sampleapp.sh", "sampleapp", short_name)
    replace_string_in_file(app_dir+"/scripts/pre_sampleapp.sh",     "sampleapp", short_name)

    # Is this a service?
    is_service = prompt_yes_no("Is this application a service (can be enabled/disabled and not a cli tool)?")
    if not is_service:
        os.remove(service_file)
        update_app_info(app_json_file, "hide_status_icon", True)
        update_app_info(app_json_file, "can_enable_disable", False)

    # Process application (is it a web app?)
    if prompt_yes_no("Does this application have a web-based user interface?"):
        # nginx serves the HTTP and HTTPS ports; the app itself listens on localhost at the
        # HTTP port plus 10000 (see Ports in doc/applications.md)
        while True:
            http_port = prompt_integer("Enter the HTTP port for the application?")
            if http_port + 10000 <= 65535:
                break
            print("The HTTP port must be 55535 or lower, so the app's localhost port (HTTP port plus 10000) is valid.")
        https_port = prompt_integer("Enter the HTTPS port for the application?", (http_port+1))
        update_app_info(app_json_file, "http_port", http_port)
        update_app_info(app_json_file, "https_port", https_port)
        print("The app must listen on 127.0.0.1:{} (MyNode publishes the port of a Docker app there).".format(http_port + 10000))
    else:
        http_port = None
        # Remove web template items
        remove_app_info(app_json_file, "nginx")
        update_app_info(app_json_file, "http_port", None)
        update_app_info(app_json_file, "https_port", None)
        update_app_info(app_json_file, "app_page_show_open_button", False)

    # Process application (does it depend on Bitcoin / Lightning?)
    wait_scripts = []
    if prompt_yes_no("Does this application depend on an active Lightning wallet?"):
        update_app_info(app_json_file, "requires_bitcoin", True)
        update_app_info(app_json_file, "requires_lightning", True)
        update_app_info(app_json_file, "category", "lightning_app")
        if is_service:
            update_app_info(app_json_file, "sandbox", {"read_paths": ["/mnt/hdd/mynode/lnd/tls.cert"]})
        wait_scripts += ["wait_on_bitcoin.sh", "wait_on_lnd.sh"]
    else:
        update_app_info(app_json_file, "requires_lightning", False)
        if prompt_yes_no("Does this application depend on Bitcoin?", default_val="y"):
            update_app_info(app_json_file, "requires_bitcoin", True)
            update_app_info(app_json_file, "category", "bitcoin_app")
            wait_scripts += ["wait_on_bitcoin.sh"]
        else:
            update_app_info(app_json_file, "requires_bitcoin", False)
            update_app_info(app_json_file, "category", "uncategorized")

    # Process application (does it run in docker?)
    runs_in_docker = is_service and prompt_yes_no("Does this application run in Docker?", default_val="n")
    if runs_in_docker:
        # MyNode pulls a pinned image instead of downloading source, and starts its container
        docker_settings = {"pull": prompt_string("Enter the Docker image, with {VERSION} in its tag (Ex. myorg/myapp:{VERSION})")}
        if http_port != None:
            docker_settings["container_port"] = prompt_integer("Enter the port the application uses inside the container?")
        docker_settings["data_path"] = "/data"
        update_app_info(app_json_file, "docker", docker_settings)
        update_app_info(app_json_file, "install_env_vars", {"IMAGE_DIGEST": "v0.0.1 FILL_IN_DIGEST"})
        replace_string_in_file(service_file, "ExecStart=FILL_IN_EXECSTART\n", "")
        replace_string_in_file(service_file, "#ExecStop=FILL_IN_EXECSTOP_AND_UNCOMMENT_IF_NEEDED\n", "")
        for step in ["ExecStart=+/usr/bin/mynode-app-docker", "ExecStop=+/usr/bin/mynode-app-docker"]:
            replace_string_in_file(service_file, "#" + step, step)
        update_app_info(app_json_file, "requires_docker_image_installation", True)
        update_app_info(app_json_file, "download_skip", True)
        update_app_info(app_json_file, "download_source_url", "not_required")
        remove_app_info(app_json_file, "download_source_sha256")
        remove_app_info(app_json_file, "sandbox")
        replace_string_in_file(service_file, ROOT_STEP_SCRIPT + " ", "")
        wait_scripts += ["wait_on_docker_image_install.sh"]
    else:
        update_app_info(app_json_file, "requires_docker_image_installation", False)

    # Process application (does it depend on electrum server?)
    if prompt_yes_no("Does this application depend on Electrum Server?", default_val="n"):
        update_app_info(app_json_file, "requires_electrs", True)
        wait_scripts += ["wait_on_electrs.sh"]
    else:
        update_app_info(app_json_file, "requires_electrs", False)

    # Wait on dependencies before the app starts
    if os.path.exists(service_file):
        for script in wait_scripts:
            for line in ["ExecStartPre=+"+ROOT_STEP_SCRIPT+" /usr/bin/"+script, "ExecStartPre=+/usr/bin/"+script, "ExecStartPre=/usr/bin/"+script]:
                replace_string_in_file(service_file, "#"+line, line)

    # Finally, rename files for app (makes them easier to search for when many apps are loaded)
    rename_files = [
        "scripts/pre_sampleapp.sh",
        "scripts/post_sampleapp.sh",
        "scripts/uninstall_sampleapp.sh",
        "scripts/install_sampleapp.sh",
        "sampleapp.json",
        "sampleapp.service",
        "sampleapp.png",
    ]
    for orig_name in rename_files:
        new_name = orig_name.replace("sampleapp", short_name)
        old_path = os.path.join(app_dir, orig_name)
        new_path = os.path.join(app_dir, new_name)
        if os.path.exists(old_path):
            os.rename(old_path, new_path)

    with open("{}/{}.json".format(app_dir, short_name)) as f:
        downloads_source = app_downloads_source(json.load(f))
    added_to_hashes = downloads_source and add_to_hashes_script(short_name)

    # Done
    print("")
    print("Application created!")
    print("  Available at: {}".format(os.path.relpath(app_dir, REPO_DIR)))
    print("")
    print("Next steps:")
    print(" - Review and update the app data file: {}.json".format(short_name))
    print(" - Update the install script: scripts/install_{}.sh".format(short_name))
    if is_service:
        print(" - Update the service file: {}.service".format(short_name))
    print(" - Update the app icon: {}.png".format(short_name))
    print(" - Add app screenshots in the screenshots folder")
    if added_to_hashes:
        print(" - Added {} to MARKETPLACE_APPS in {}".format(short_name, HASHES_SCRIPT))
    if runs_in_docker:
        print(" - Set the image and its other settings in \"docker\" (see Docker Launcher in doc/applications.md)")
        print(" - Add your image to MARKETPLACE_DOCKER_IMAGES in {}".format(HASHES_SCRIPT))
    if "wait_on_bitcoin.sh" in wait_scripts:
        print(" - List the Bitcoin RPC methods the app calls in bitcoin_rpc_methods")
        print("   (see Bitcoin and Lightning Access in doc/applications.md)")
    if "wait_on_lnd.sh" in wait_scripts:
        print(" - List the LND permissions the app uses in lnd_permissions")
        print("   (see Bitcoin and Lightning Access in doc/applications.md)")
    if downloads_source or runs_in_docker:
        print(" - Pin your download: run {} {}".format(HASHES_SCRIPT, short_name))
        print("   and paste the printed value into your app's JSON")
    print(" - Check your app: app_sdk/create.py check {}".format(short_name))
    print(" - Test it on a device (see doc/applications.md)")

def check(short_name):
    errors, warnings = check_app(short_name)
    print_check_results(errors, warnings)
    if errors:
        exit(1)
    if not warnings:
        print("{} looks good!".format(short_name))

def push(short_name, device, user, reinstall):
    errors, warnings = check_app(short_name, pins_are_errors=True)
    print_check_results(errors, warnings)
    if errors:
        exit(1)

    app_dir = os.path.join(APPS_DIR, short_name)
    target = "{}@{}".format(user, device)

    print("Copying {} to {}...".format(short_name, device))
    sys.stdout.flush()
    tmp_dir = subprocess.check_output(["ssh", target, "mktemp -d"]).decode().strip()
    if not re.match(r"^/[A-Za-z0-9_./-]+$", tmp_dir):
        print("Unexpected folder from mktemp on {}: {}".format(device, tmp_dir))
        exit(1)
    subprocess.check_call(["rsync", "-a", "--delete", "--exclude", "__pycache__", "--exclude", ".DS_Store",
                           app_dir + "/", "{}:{}/{}/".format(target, tmp_dir, short_name)])

    # Replace the app folder (removing deleted files), load it, then install or upgrade it.
    # Apps pushed to a device that did not have them can be removed again from the Marketplace.
    # install only reinstalls when latest_version changed, so script changes need --reinstall.
    script = """
set -e
APP={app}
DST=/usr/share/mynode_apps/$APP
[ -d $DST ] || touch {tmp}/$APP/is_manually_added
mkdir -p $DST
rsync -a --delete --exclude is_manually_added {tmp}/$APP/ $DST/
[ -f {tmp}/$APP/is_manually_added ] && mv {tmp}/$APP/is_manually_added $DST/
chown -R root:root $DST
rm -rf {tmp}
mynode-manage-apps init
mynode-manage-apps {install} $APP
if [ -f /etc/nginx/sites-enabled/https_$APP.conf ]; then nginx -t && systemctl reload nginx; fi
systemctl restart www
if systemctl is-active --quiet $APP; then systemctl restart $APP; fi
echo "Pushed $APP"
""".format(app=short_name, tmp=tmp_dir, install="reinstall" if reinstall else "install")
    # A terminal lets sudo ask for the password
    tty = ["-t"] if sys.stdin.isatty() else []
    subprocess.check_call(["ssh"] + tty + [target, "sudo bash -c " + shlex.quote(script)])

def main():
    parser = ArgumentParser(description="Create a new MyNode application")
    subparsers = parser.add_subparsers(dest="command")
    subparsers.add_parser("create", help="Create new application (default)")
    parser_check = subparsers.add_parser("check", help="Check an application")
    parser_check.add_argument("app", help="App to check")
    subparsers.add_parser("check_doc", help="Check the settings table in doc/applications.md")
    parser_push = subparsers.add_parser("push", help="Copy an application to a device and install it")
    parser_push.add_argument("app", help="App to push")
    parser_push.add_argument("device", help="Device IP address or hostname")
    parser_push.add_argument("--user", default="admin", help="SSH user (default: admin)")
    parser_push.add_argument("--reinstall", action="store_true", help="Reinstall even if the version did not change")
    args = parser.parse_args()

    if args.command == "check":
        check(args.app)
    elif args.command == "check_doc":
        check_doc()
    elif args.command == "push":
        try:
            push(args.app, args.device, args.user, args.reinstall)
        except subprocess.CalledProcessError:
            print("Push failed")
            exit(1)
    else:
        create()

if __name__ == "__main__":
    main()
