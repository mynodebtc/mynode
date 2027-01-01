from bitcoin_info import *
from lightning_info import *
from electrum_info import *
from dojo_info import *
from device_info import *
from drive_info import *
from systemctl_info import *
from utilities import *
from enable_disable_functions import * 
from firewall_info import *
from application_access import get_application_access
from application_nginx import get_app_nginx_config, get_app_nginx_errors, get_app_tcp_config
from application_package import LINUX_USER_GROUPS, get_all_app_package_errors, get_app_script_variables, get_app_service, get_shipped_app_names, is_taken_app_name, load_app_definition
from application_sandbox import SANDBOX_FILE, SANDBOX_LND_USER, get_app_sandbox_errors, get_app_sandbox_paths_config, get_app_sandbox_settings, get_custom_config_paths_outside, has_own_account
import copy
import glob
import re
import json
import time
import subprocess
import os
import pwd
import stat
import tempfile

# Globals
DYNAMIC_APPLICATIONS_FOLDER = "/usr/share/mynode_apps"
BLOCKED_APPLICATIONS_FOLDER = "/var/lib/mynode/blocked_apps"
PACKAGE_BLOCK_REASON = "Needs an update"    # For an app that cannot be loaded (see application_package.py)

# Cached data
JSON_APPLICATION_CACHE_FILE = "/run/mynode/app_cache.json"
mynode_applications = None

# Utility functions
def reinstall_app(app):
    if not is_upgrade_running():
        mark_upgrade_started()

        # Clear app data
        clear_application_cache()

        touch("/run/mynode/skip_base_upgrades")

        # Reinstall
        os.system("mkdir -p /home/admin/upgrade_logs")
        file1 = "/home/admin/upgrade_logs/reinstall_{}.txt".format(app)
        file2 = "/home/admin/upgrade_logs/upgrade_log_latest.txt"
        cmd = "/usr/bin/mynode_reinstall_app.sh {} 2>&1 | tee {} {}".format(app,file1, file2)
        subprocess.call(cmd, shell=True)
        
        # Sync
        os.system("sync")
        time.sleep(1)

        # Reboot
        reboot_device()

# For Legacy Apps (dynamic apps use remove_app)
def uninstall_app(app):
    # Make sure app is disabled
    disable_service(app)

    # Clear app data
    clear_application_cache()

    # Uninstall App
    os.system("mkdir -p /home/admin/upgrade_logs")
    file1 = "/home/admin/upgrade_logs/uninstall_{}.txt".format(app)
    file2 = "/home/admin/upgrade_logs/uninstall_log_latest.txt"
    cmd = "/usr/bin/mynode_uninstall_app.sh {} 2>&1 | tee {} {}".format(app,file1, file2)
    subprocess.call(cmd, shell=True)
    
    # Sync
    os.system("sync")

    # Close the app's ports to the internet
    try:
        open_application_ports()
    except Exception as e:
        log_message("ERROR: Updating firewall after uninstalling {} failed - {}".format(app, str(e)))

# For Dynamic Apps (legacy apps use uninstall_app)
def remove_app(app):
    # Remove install markers
    clear_app_installed(app)

    # Make sure app is disabled
    disable_service(app)

    # Clear app data
    clear_application_cache()

    # Remove App
    os.system("rm -rf /usr/share/mynode_apps/{}".format(app))
    os.system("sync")

def is_installed(short_name):
    filename1 = "/home/bitcoin/.mynode/install_"+short_name
    filename2 = "/mnt/hdd/mynode/settings/install_"+short_name
    if os.path.isfile(filename1):
        return True
    elif os.path.isfile(filename2):
        return True
    return False

def mark_app_installed(short_name):
    install_marker_1 = "/home/bitcoin/.mynode/install_"+short_name
    install_marker_2 = "/mnt/hdd/mynode/settings/install_"+short_name
    latest_version_1 = "/home/bitcoin/.mynode/"+short_name+"_version_latest"
    latest_version_2 = "/mnt/hdd/mynode/settings/"+short_name+"_version_latest"
    # Check the latest version location
    if os.path.isfile(latest_version_1):
        touch(install_marker_1)
    elif os.path.isfile(latest_version_2):
        touch(install_marker_2)
    else:
        # App maybe dynamic app (no version latest file) so mark sd card
        touch(install_marker_1)

def clear_app_installed(short_name):
    install_marker_1 = "/home/bitcoin/.mynode/install_"+short_name
    install_marker_2 = "/mnt/hdd/mynode/settings/install_"+short_name
    delete_file(install_marker_1)
    delete_file(install_marker_2)

def get_app_current_version_from_file(short_name):
    version = "unknown"
    filename1 = "/home/bitcoin/.mynode/"+short_name+"_version"
    filename2 = "/mnt/hdd/mynode/settings/"+short_name+"_version"
    if os.path.isfile(filename1):
        version = get_file_contents(filename1)
    elif os.path.isfile(filename2):
        version = get_file_contents(filename2)
    else:
        version = "not installed"

    # For versions that are hashes, shorten them
    version = version[0:16]

    return to_string(version)

def get_app_latest_version_from_file(app):
    short_name = app["short_name"]
    version = "unknown"

    # Check for custom version
    filename1_custom = "/home/bitcoin/.mynode/"+short_name+"_version_latest_custom"
    filename2_custom = "/mnt/hdd/mynode/settings/"+short_name+"_version_latest_custom"
    if os.path.isfile(filename1_custom):
        version = get_file_contents(filename1_custom)
    elif os.path.isfile(filename2_custom):
        version = get_file_contents(filename2_custom)
    else:
        # Check for official version in file
        filename1 = "/home/bitcoin/.mynode/"+short_name+"_version_latest"
        filename2 = "/mnt/hdd/mynode/settings/"+short_name+"_version_latest"
        if os.path.isfile(filename1):
            version = get_file_contents(filename1)
        elif os.path.isfile(filename2):
            version = get_file_contents(filename2)
        else:
            # Check for official version in JSON
            if "latest_version" in app:
                version = app["latest_version"]
            else:
                version = "error"

    # For versions that are hashes, shorten them
    version = version[0:16]

    return to_string(version)

def get_app_screenshots(short_name):
    screenshots = []
    screenshot_folder = "/var/www/mynode/static/images/screenshots/{}/".format(short_name)
    if os.path.isdir(screenshot_folder):
        for s in os.listdir(screenshot_folder):
            if s.endswith(".png") and not s.startswith("."):
                screenshots.append(s)
        return sorted(screenshots)
    return screenshots

def get_default_internal_port(http_port):
    try:
        return int(http_port) + 10000
    except (TypeError, ValueError):
        return None

def replace_app_info_variables(app_data, text):
    text = text.replace("{VERSION}", app_data["latest_version"])
    text = text.replace("{SHORT_NAME}", app_data["short_name"])
    if app_data["http_port"] != None:
        text = text.replace("{HTTP_PORT}", str(app_data["http_port"]))
    if app_data["https_port"] != None:
        text = text.replace("{HTTPS_PORT}", str(app_data["https_port"]))
    if app_data["internal_port"] != None:
        text = text.replace("{INTERNAL_PORT}", str(app_data["internal_port"]))
    app_tor_address = get_onion_url_for_service(app_data["tor_service_name"]) if is_tor_remote_access_enabled() else ""
    text = text.replace("{APP_TOR_ADDRESS}", app_tor_address)
    text = text.replace("{LOCAL_IP_ADDRESS}", get_local_ip())
    return text

def is_app_removed(app):
    return app["access_type"] == "removed"

def get_app_not_supported_reason(app):
    # Removed apps can only be uninstalled
    if is_app_removed(app):
        return "No longer available"

    # An app that cannot be loaded. Its Marketplace page lists the reasons.
    if app["package_errors"]:
        return PACKAGE_BLOCK_REASON

    # Check device architecture
    if app["supported_archs"] and get_device_arch() not in app["supported_archs"]:
        if get_device_bits() == 32:
            return "Requires a 64-bit device"
        return "Not supported on " + get_device_arch()

    # Check Debian Version
    if get_debian_version() < app["minimum_debian_version"]:
        return "Requires Debian "+str(app["minimum_debian_version"])+"+"
    
    # Check app dependencies (dependent apps that must be installed first)
    if len(app["installed_app_dependencies"]) > 0:
        for required_app_short_name in app["installed_app_dependencies"]:
            if not is_installed(required_app_short_name):
                required_app = get_application(required_app_short_name)
                return "Requires {} to be installed".format(required_app["name"] if required_app else required_app_short_name)
    return ""

def is_app_supported(app):
    return get_app_not_supported_reason(app) == ""

def get_app_block_reason(short_name):
    # Startup leaves a file here for an app that can't run on this device, holding the reason.
    # The app's service has a condition on the same file. Loading the apps leaves one for an app
    # that cannot be loaded (see refuse_application).
    try:
        with open(os.path.join(BLOCKED_APPLICATIONS_FOLDER, short_name)) as f:
            reason = f.readline().strip()
    except Exception:
        return ""
    if reason == "":
        return "Not supported on this device"
    return reason

# The app settings a version_overrides entry can replace
VERSION_OVERRIDE_SETTINGS = ["latest_version", "download_source_url", "download_source_sha256",
                             "download_binary_url", "install_env_vars"]

def apply_version_override(app):
    # Some devices need another version than latest_version. The first entry that matches this
    # device is used.
    for override in app["version_overrides"]:
        if "maximum_debian_version" in override and get_debian_version() > override["maximum_debian_version"]:
            continue
        if "archs" in override and get_device_arch() not in override["archs"]:
            continue
        for setting in VERSION_OVERRIDE_SETTINGS:
            if setting in override:
                app[setting] = copy.deepcopy(override[setting])
        return

# The parts of MyNode that run as the lnd user. No other app can.
LND_USER_APPS = ["lnd", "loop", "pool", "lit"]

def initialize_application_defaults(app):
    if not "name" in app: app["name"] = "NO_NAME"
    if not "short_name" in app: app["short_name"] = "NO_SHORT_NAME"
    if not "app_type" in app: app["app_type"] = "custom"
    if not "category" in app: app["category"] = "uncategorized"
    if not "author" in app: app["author"] = {"name": "", "link": ""}
    if not "website" in app: app["website"] = {"name": "", "link": ""}
    if not "short_description" in app: app["short_description"] = "MISSING"
    if not "description" in app: app["description"] = []
    if not "screenshots" in app: app["screenshots"] = get_app_screenshots( app["short_name"] )
    if not "app_tile_name" in app: app["app_tile_name"] = app["name"]
    if not "linux_user" in app: app["linux_user"] = "bitcoin"
    if not "services" in app: app["services"] = [app["short_name"]]
    if not "linux_user_in_bitcoin_group" in app: app["linux_user_in_bitcoin_group"] = True
    if not "linux_user_groups" in app: app["linux_user_groups"] = []
    # Access the app gets its own credentials for (see mynode_app_credentials.sh)
    if not "bitcoin_rpc_methods" in app: app["bitcoin_rpc_methods"] = []
    if not "lnd_permissions" in app: app["lnd_permissions"] = []
    if not "loop_macaroon" in app: app["loop_macaroon"] = False
    if not "access_note" in app: app["access_note"] = ""     # Shown with the app's access, for what the other settings do not say
    # For App Permissions: see the settings table in doc/applications.md
    if not "access_type" in app: app["access_type"] = ""        # command_line, exception or removed
    if not "access_uses" in app: app["access_uses"] = []        # Areas a command-line tool uses
    if not "access_from" in app: app["access_from"] = ""        # The app entry whose services are this app's
    if not "access_account" in app: app["access_account"] = ""  # A built-in app's account, when not linux_user
    # How to start the app's container, for apps started by mynode-app-docker
    if not "docker" in app: app["docker"] = None
    # What the app's service can use besides its own files (see application_sandbox.py)
    if not "sandbox" in app: app["sandbox"] = None
    if not is_safe_name(app["linux_user"]):
        log_message("App {} has an unusable linux_user, using bitcoin".format(app["short_name"]))
        app["linux_user"] = "bitcoin"
    if app["linux_user"] == "lnd" and app["short_name"] not in LND_USER_APPS:
        log_message("App {} cannot use the lnd user, using bitcoin".format(app["short_name"]))
        app["linux_user"] = "bitcoin"
    if not "supported_archs" in app: app["supported_archs"] = None 
    if not "minimum_debian_version" in app: app["minimum_debian_version"] = 10
    if not "installed_app_dependencies" in app: app["installed_app_dependencies"] = []    # Prevents installation unless these apps are installed
    if not "version_overrides" in app: app["version_overrides"] = []    # Other versions for older devices
    if not "package_errors" in app: app["package_errors"] = []
    apply_version_override(app)
    if not "previous_install_folder" in app: app["previous_install_folder"] = None
    if not "command_path" in app: app["command_path"] = None    # A command-line tool's program in its install folder
    if not "download_skip" in app: app["download_skip"] = False
    if not "download_type" in app: app["download_type"] = "source"      # source or binary
    if not "download_source_url" in app: app["download_source_url"] = "not_specified"
    if not "download_binary_url" in app: app["download_binary_url"] = {}    # Expected to be dictionary of "arch" : "url"
    app["install_folder"] = "/opt/mynode/{}".format(app["short_name"])
    app["storage_folder"] = "/mnt/hdd/mynode/{}".format(app["short_name"])
    if not "install_env_vars" in app: app["install_env_vars"] = {}
    if not "http_port" in app: app["http_port"] = None
    if not "https_port" in app: app["https_port"] = None
    if not "extra_ports" in app: app["extra_ports"] = []
    if not "nginx" in app: app["nginx"] = None      # Settings MyNode makes the app's nginx config from (see application_nginx.py)
    # The port the app listens on at 127.0.0.1, behind nginx on http_port and https_port.
    # Set it to null in the app JSON for an app that does not follow this.
    if not "internal_port" in app: app["internal_port"] = get_default_internal_port(app["http_port"])
    # A few apps' hidden service folders are not named after the app (BTCPay Server is
    # /var/lib/tor/mynode_btcpay), so the name can be given in the app JSON
    if not "tor_service_name" in app: app["tor_service_name"] = app["short_name"]
    if not "tor_address" in app: app["tor_address"] = get_onion_url_for_service( app["tor_service_name"] ) if is_tor_remote_access_enabled() else "NA"
    if not "is_premium" in app: app["is_premium"] = False
    if not "current_version" in app: app["current_version"] = get_app_current_version_from_file( app["short_name"] )
    # The version this MyNode release ships, before any version the user pinned. Dynamic apps have it
    # in their JSON; legacy apps get it from mynode_app_versions.sh in initialize_applications().
    if not "release_version" in app: app["release_version"] = to_string( app.get("latest_version", "") )[0:16]
    app["latest_version"] = get_app_latest_version_from_file( app )
    if not "has_custom_version" in app: app["has_custom_version"] = has_custom_app_version( app["short_name"] )
    if not "is_beta" in app: app["is_beta"] = False
    if not "is_deprecated" in app: app["is_deprecated"] = False
    if not "deprecated_reason" in app: app["deprecated_reason"] = ""
    app["is_installed"] = is_installed( app["short_name"] )
    app["is_manually_added"] = os.path.isfile("/usr/share/mynode_apps/{}/is_manually_added".format(app["short_name"]))
    if not "can_reinstall" in app: app["can_reinstall"] = True
    if not "can_uninstall" in app: app["can_uninstall"] = False
    if not "requires_lightning" in app: app["requires_lightning"] = False
    if not "requires_electrs" in app: app["requires_electrs"] = False
    if not "requires_bitcoin" in app: app["requires_bitcoin"] = False
    if not "requires_docker_image_installation" in app: app["requires_docker_image_installation"] = False
    if not "supports_testnet" in app: app["supports_testnet"] = False
    if not "show_on_homepage" in app: app["show_on_homepage"] = False
    if not "show_on_application_page" in app: app["show_on_application_page"] = True
    if not "show_on_marketplace_page" in app: app["show_on_marketplace_page"] = app["show_on_application_page"]
    # Deprecated apps stay on the Marketplace only for users who have them, so they can see why and uninstall
    if app["is_deprecated"] and not app["is_installed"]:
        app["show_on_marketplace_page"] = False
    if not "show_on_status_page" in app: app["show_on_status_page"] = False             # New apps should set to true
    if not "can_enable_disable" in app: app["can_enable_disable"] = True
    if get_app_block_reason(app["short_name"]) != "":
        app["can_enable_disable"] = False
    if not "is_enabled" in app: app["is_enabled"] = is_service_enabled( app["short_name"] )
    #app["status"] = get_application_status( app["short_name"] )
    #app["status_color"] = get_service_status_color( app["short_name"] )
    if not "hide_status_icon" in app: app["hide_status_icon"] = False
    if not "log_file" in app: app["log_file"] = get_application_log_file( app["short_name"] )
    if not "journalctl_log_name" in app: app["journalctl_log_name"] = None
    if not "homepage_order" in app: app["homepage_order"] = 9999
    if not "homepage_section" in app: app["homepage_section"] = ""
    if app["homepage_section"] == "" and app["show_on_homepage"]:
        app["homepage_section"] = "apps"
    if not "app_tile_button_text" in app: app["app_tile_button_text"] = app["app_tile_name"]
    if not "app_tile_running_status_text" in app: app["app_tile_running_status_text"] = app["short_description"]
    if not "app_tile_button_href" in app: app["app_tile_button_href"] = "#"
    if not "app_tile_button_open_app_directly" in app: app["app_tile_button_open_app_directly"] = False
    if not "always_open_with_https" in app: app["always_open_with_https"] = False
    if not "app_tile_button_always_shown" in app: app["app_tile_button_always_shown"] = False
    if not "app_page_show_open_button" in app: app["app_page_show_open_button"] = True
    if not "app_page_additional_buttons" in app: app["app_page_additional_buttons"] = []
    if not "app_page_content" in app: app["app_page_content"] = []
    if not "app_page_secret" in app: app["app_page_secret"] = None     # A value the app page shows on request, from a file in the app's data folder
    if not "data_manageable" in app: app["data_manageable"] = False
    if not "login_username" in app: app["login_username"] = ""     # Shown with the generated app password, if the app has a username
    if not "login_optional_since" in app: app["login_optional_since"] = ""     # The first version the MyNode login can be turned off for
    app["login_turned_off"] = is_app_login_turned_off(app)

    # Apps with their own info page get separate Open and Info buttons on their home page tile
    app["has_info_page"] = app["app_tile_button_href"] == "/app/{}/info".format(app["short_name"])
    app["tile_shows_open_and_info"] = app["has_info_page"] and app["app_page_show_open_button"] and \
        (app["http_port"] not in [None, ""] or app["https_port"] not in [None, ""])

    # Update fields that may use variables that need replacing, like {VERSION}, {SHORT_NAME}, etc...
    app["download_source_url"] = replace_app_info_variables(app, app["download_source_url"])
    for arch in app["download_binary_url"]:
        app["download_binary_url"][arch] = replace_app_info_variables(app, app["download_binary_url"][arch])
    for key in app["install_env_vars"]:
        app["install_env_vars"][key] = replace_app_info_variables(app, app["install_env_vars"][key])
    for i,section in enumerate(app["app_page_content"]):
        for j,line in enumerate(section["content"]):
            section["content"][j] = replace_app_info_variables(app, line)
        app["app_page_content"][i] = section

    # What the app can reach, for the app pages and the install prompt
    app["access"] = get_application_access(app) if not app["package_errors"] else None

    # This data will be initialized once all apps are loaded
    app["is_supported"] = None
    app["not_supported_reason"] = None
    app["pinned_update_available"] = False

    return app

def initialize_application_advanced_data(app):
    # Initialize data that needs to be done once all apps are initialized
    # Some app values, need to check install dependences and things which require
    # all apps to have been initialized into the mynode_applications object. This
    # function runs after the defaults have been initialized into mynode_applications.
    global mynode_applications
    for app in mynode_applications:
        if app["is_supported"] == None:
            app["is_supported"] = is_app_supported(app)
        if app["not_supported_reason"] == None:
            app["not_supported_reason"] = get_app_not_supported_reason(app)

def update_application(app, include_status=False):
    short_name = app["short_name"]
    app["is_enabled"] = is_service_enabled(short_name)
    if include_status:
        app["status"] = get_application_status( app["short_name"] )
        app["status_color"] = get_service_status_color( app["short_name"] )

def initialize_applications():
    global mynode_applications
    apps = []

    # Update latest version files
    os.system("/usr/bin/mynode_update_latest_version_files.sh")

    # Opening JSON file
    with open('/usr/share/mynode/application_info.json', 'r') as app_info_file:
        apps = json.load(app_info_file)
        
        for index, app in enumerate(apps):
            apps[index] = initialize_application_defaults(app)

    # Load dynamic app JSON files
    dynamic_app_dir = get_dynamic_app_dir()
    dynamic_app_names = get_dynamic_app_names()
    package_errors = get_dynamic_app_package_errors()
    for app_name in dynamic_app_names:
        try:
            app = load_app_definition(dynamic_app_dir + "/" + app_name)
            app["package_errors"] = package_errors.get(app_name, [])
            app["is_dynamic"] = True
            apps.append(initialize_application_defaults(app))

        except Exception as e:
            log_message("ERROR: Could not initialize dynamic app {} - {}".format(app_name, str(e)))
            app = {"name":"???", "short_name": app_name, "error": "APP INIT EXCEPTION: {}".format(str(e))}
            app["package_errors"] = ["Its JSON file cannot be used ({})".format(str(e))]
            apps.append( initialize_application_defaults( app ) )

    # An app whose services are another entry's shows that entry's permissions
    apps_by_name = {app["short_name"]: app for app in apps}
    for app in apps:
        if app["access_from"] in apps_by_name:
            app["access"] = get_application_access(app, apps_by_name[app["access_from"]])

    mynode_applications = copy.deepcopy(apps)

    # Initialize advanced data that needs all apps loaded
    for app in mynode_applications:
        initialize_application_advanced_data(app)

    # Find the release version of pinned legacy apps, so the Marketplace can show a pin falling behind
    pinned_apps = [app for app in mynode_applications if app["has_custom_version"]]
    if len(pinned_apps) > 0:
        legacy_release_versions = get_legacy_app_release_versions()
        for app in pinned_apps:
            if app["short_name"] in legacy_release_versions:
                app["release_version"] = legacy_release_versions[ app["short_name"] ]
    for app in mynode_applications:
        app["pinned_update_available"] = app["has_custom_version"] and \
            is_newer_app_version(app["release_version"], app["latest_version"])

    return

def update_applications(include_status=False):
    global mynode_applications

    for app in mynode_applications:
        update_application(app, include_status)

def clear_application_cache():
    global mynode_applications
    mynode_applications = None

def trigger_application_refresh():
    touch("/run/mynode/need_application_refresh")

def need_application_refresh():
    global mynode_applications
    if mynode_applications == None:
        return True
    if os.path.isfile("/run/mynode/need_application_refresh"):
        os.system("rm /run/mynode/need_application_refresh")
        os.system("sync")
        return True
    return False


######################################################################################
## Get Applications and App Info
######################################################################################
# The shared list, not a copy - callers must not change it. Use get_all_applications for a copy.
def get_applications_list(include_status=False):
    global mynode_applications

    if need_application_refresh():
        clear_service_enabled_cache()
        initialize_applications()
    else:
        update_applications()

    if include_status:
        update_applications(include_status)

    return mynode_applications

def get_all_applications(order_by="none", include_status=False):
    apps = copy.deepcopy(get_applications_list(include_status))
    if order_by == "alphabetic":
        apps.sort(key=lambda x: x["name"])
    elif order_by == "homepage":
        apps.sort(key=lambda x: x["homepage_order"])

    return apps

# Only call this from the www python process so status data is available
def update_application_json_cache():
    global JSON_APPLICATION_CACHE_FILE
    apps = get_all_applications(order_by="alphabetic", include_status=True)

    # Filter data not necessary for cache
    for app in apps:
        app["description"] = ""
        app["app_page_content"] = ""

    return set_dictionary_file_cache(apps, JSON_APPLICATION_CACHE_FILE)

# Getting the data can be called from any process
def get_all_applications_from_json_cache():
    global JSON_APPLICATION_CACHE_FILE
    return get_dictionary_file_cache(JSON_APPLICATION_CACHE_FILE)

def get_application(short_name):
    for app in get_applications_list():
        if app["short_name"] == short_name:
            return copy.deepcopy(app)
    return None

def is_application_valid(short_name):
    for app in get_applications_list():
        if app["short_name"] == short_name:
            return True
    return False

# Application Functions
def get_application_log(short_name):
    app = get_application(short_name)
    if app:
        if app["log_file"] != None:
            return get_file_log( app["log_file"] )
        elif app["journalctl_log_name"] != None:
            return get_journalctl_log( app["journalctl_log_name"] )            
        else:
            return get_journalctl_log(short_name)
    else:
        # Log may be custom / non-app service
        if short_name == "startup":
            return get_journalctl_log("mynode")
        elif short_name == "docker":
            return get_journalctl_log("docker")
        elif short_name == "docker_image_build":
            return get_journalctl_log("docker_images")
        elif short_name == "usb_extras":
            return get_journalctl_log("usb_extras")
        elif short_name == "joinmarket-api":
            return get_journalctl_log("joinmarket-api")
        elif short_name == "joinmarket-obwatcher":
            return get_journalctl_log("ob-watcher")
        elif short_name == "www":
            return get_journalctl_log("www")
        elif short_name == "premium_plus_connect":
            return get_journalctl_log("premium_plus_connect")
        elif short_name == "i2pd":
            return get_file_log("/var/log/i2pd/i2pd.log")
        elif short_name == "linux":
            return "\n".join(run_linux_cmd(["dmesg"]).splitlines()[::-1][:200])
        else:
            return "ERROR: App or log not found ({})".format(short_name)

def get_application_log_file(short_name):
    if short_name == "bitcoin":
        return get_bitcoin_log_file()
    return None

def get_application_status_special(short_name):
    if short_name == "bitcoin":
        return get_bitcoin_status()
    elif short_name == "lnd":
        return get_lnd_status()
    elif short_name == "vpn":
        if os.path.isfile("/home/pivpn/ovpns/mynode_vpn.ovpn"):
            return "Running"
        else:
            return "Setting up..."
    elif short_name == "tor":
        tor_status = get_tor_connection_status()
        if tor_status != None:
            return tor_status[0]
    elif short_name == "electrs":
        return get_electrs_status()
    elif short_name in ["btcrpcexplorer", "mempool"]:
        # They look up transactions in Bitcoin's index
        if get_bitcoin_tx_index_percent() != None:
            return "Indexing, {}%".format(get_bitcoin_tx_index_percent())
    elif short_name == "jam":
        if not is_installed("joininbox"):
            return "Requires JoinMarket"
    elif short_name == "publicpoolui":
        if not is_installed("publicpool") or not is_service_enabled("publicpool"):
            return "Waiting for Public Pool..."

    return ""

def get_application_status(short_name):
    # Make sure app is valid
    if not is_application_valid(short_name):
        return "APP NOT FOUND"
    
    # Get application
    app = get_application(short_name)

    # Removed apps no longer run. Their tiles stay so they can be uninstalled.
    if is_app_removed(app):
        return "No longer available"

    # An app this device can't run stays installed so it can be uninstalled
    block_reason = get_app_block_reason(short_name)
    if block_reason != "":
        return block_reason

    # Check Disabled, Testnet, Lightning, Electrum requirements...
    if is_testnet_enabled() and not app["supports_testnet"]:
        return "Requires Mainnet"
    if app["requires_docker_image_installation"] and is_installing_docker_images():
        return "Installing..."
    if app["requires_lightning"] and not is_lnd_ready():
        return "Waiting on Lightning"
    if app["requires_electrs"] and not is_electrs_active():
        return "Waiting on Electrum"
    if not app["is_enabled"]:
        return to_string(app["short_description"])
    if app["requires_bitcoin"] and not is_bitcoin_synced():
        return "Waiting on Bitcoin"


    # Check special cases
    special_status = get_application_status_special(short_name)
    if special_status != "":
        return special_status

    # Return
    return app["app_tile_running_status_text"]

def get_application_status_color_special(short_name):
    if short_name == "bitcoin":
        if get_service_status_code("bitcoin") == 0 and is_bitcoin_stuck():
            return "yellow"
    elif short_name == "lnd":
        return get_lnd_status_color()
    elif short_name == "tor":
        tor_status = get_tor_connection_status()
        if tor_status != None:
            return tor_status[1]
    elif short_name == "mempool":
        # It stops at the first new block until Bitcoin's transaction index is complete
        if get_service_status_code("mempool") == 0 and get_bitcoin_tx_index_percent() != None:
            return "yellow"
    elif short_name == "premium_plus":
        if has_premium_plus_token():
            if get_premium_plus_is_connected():
                return "green"
            else:
                return "red"
        else:
            return "gray"
    elif short_name == "jam":
        if not is_installed("joininbox"):
            return "yellow"
    elif short_name == "publicpoolui":
        if not is_installed("publicpool") or not is_service_enabled("publicpool"):
            return "yellow"
    return ""

def get_application_status_color(short_name):
    # Make sure app is valid
    if not is_application_valid(short_name):
        return "gray"
    
    # Get application
    app = get_application(short_name)

    # Check hidden icon
    if app["hide_status_icon"]:
        return "clear"

    # Removed apps no longer run, and neither does an app this device can't run
    if is_app_removed(app) or get_app_block_reason(short_name) != "":
        return "gray"

    # Check Disabled, Testnet, Lightning, Electrum requirements...
    if is_testnet_enabled() and not app["supports_testnet"]:
        return "gray"
    if app["requires_docker_image_installation"] and is_installing_docker_images():
        return "yellow"
    if app["requires_lightning"] and not is_lnd_ready():
        return "gray"
    if app["can_enable_disable"] and not app["is_enabled"]:
        return "gray"
    if app["requires_bitcoin"] and not is_bitcoin_synced():
        return "yellow"
    if app["requires_electrs"] and not is_electrs_active():
        return "yellow"

    # Check special cases
    special_status_color = get_application_status_color_special(short_name)
    if special_status_color != "":
        return special_status_color

    # Return service operational status
    return get_service_status_color(short_name)

def get_application_sso_token(short_name):
    # Make sure app is valid
    if not is_application_valid(short_name):
        return "APP_NOT_FOUND"
    return get_sso_token(short_name)

def get_application_sso_token_enabled(short_name):
    # Make sure app is valid
    if not is_application_valid(short_name):
        return "APP_NOT_FOUND"
    return get_sso_token_enabled(short_name)

def clear_application_password(short_name):
    # A reinstalled app gets a new generated login password on its next start
    if not is_application_valid(short_name):
        return
    # Alby Hub and LNbits keep their data across a reinstall, and their password with it
    if short_name in ["albyhub", "lnbits"]:
        return
    try:
        os.remove("/mnt/hdd/mynode/{}/.app_password".format(short_name))
    except FileNotFoundError:
        pass

# Apps that use the generate_app_password/has_app_password/save_app_default_password
# mechanism (see mynode_functions.sh) to set a random default login password
APPS_WITH_GENERATED_PASSWORD = ["thunderhub", "specter", "rtl", "ckbunker", "datum", "lndg", "lndboss", "lnbits", "btcpayserver"]

# Saved in place of the password once the user has set their own (see mynode_functions.sh)
APP_PASSWORD_USER_SET = "User configured (not managed by MyNode)"

def reset_app_password(short_name):
    # Clear the app's saved password, then restart it (if running) so its
    # pre-start script generates and saves a brand new one. A password the
    # user set themselves is left alone.
    if short_name not in APPS_WITH_GENERATED_PASSWORD:
        return
    if get_application_password(short_name) == APP_PASSWORD_USER_SET:
        return
    # CKBunker uses its own copy of the password once a Coldcard is set up (see pre_ckbunker.sh)
    if short_name == "ckbunker" and glob.glob("/mnt/hdd/mynode/ckbunker/bp-*.dat"):
        return
    # LNbits keeps the password in its own database, so clearing the saved copy is not enough.
    # This clears both and restarts LNbits, which generates a new one in pre_lnbits.sh.
    if short_name == "lnbits":
        if os.path.isfile("/mnt/hdd/mynode/lnbits/database.sqlite3"):
            try:
                reset_lnbits_super_user_pwd()
            except Exception as e:
                print("Error resetting lnbits password: {}".format(e))
        return
    # BTCPay changes its own password over its API, using the saved one to authenticate, so
    # there is nothing to regenerate at start-up and no restart needed
    if short_name == "btcpayserver":
        try:
            change_btcpay_password()
        except Exception as e:
            print("Error resetting btcpayserver password: {}".format(e))
        return
    clear_application_password(short_name)
    if is_service_enabled(short_name):
        restart_service(short_name)

def reset_all_app_passwords():
    for short_name in APPS_WITH_GENERATED_PASSWORD:
        reset_app_password(short_name)

APP_PASSWORD_MAX_LENGTH = 1024

def get_application_password(short_name):
    # Login password MyNode set for the app (see save_app_default_password in mynode_functions.sh).
    # Only a regular file of a sensible size counts as one.
    if not is_application_valid(short_name):
        return ""
    password_fd = None
    try:
        password_fd = os.open("/mnt/hdd/mynode/{}/.app_password".format(short_name),
                              os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        if not stat.S_ISREG(os.fstat(password_fd).st_mode):
            return ""
        with os.fdopen(password_fd, "r") as password_file:
            password_fd = None
            password = password_file.read(APP_PASSWORD_MAX_LENGTH + 1).strip()
    except Exception:
        return ""
    finally:
        if password_fd is not None:
            os.close(password_fd)
    if len(password) > APP_PASSWORD_MAX_LENGTH:
        return ""
    return password

# How the app page shows the login password: "" (none), "user_set", or "hidden" (shown on request)
def get_application_password_state(short_name):
    app_password = get_application_password(short_name)
    if app_password == "":
        return ""
    if app_password == APP_PASSWORD_USER_SET:
        return "user_set"
    return "hidden"


######################################################################################
## Legacy Custom App Versions
######################################################################################
def has_customized_app_versions():
    if os.path.isfile("/usr/share/mynode/mynode_app_versions_custom.sh"):
        return True
    if os.path.isfile("/mnt/hdd/mynode/settings/mynode_app_versions_custom.sh"):
        return True
    return False

def get_custom_app_version_data():
    if os.path.isfile("/usr/share/mynode/mynode_app_versions_custom.sh"):
        return to_string( get_file_contents("/usr/share/mynode/mynode_app_versions_custom.sh") )
    if os.path.isfile("/mnt/hdd/mynode/settings/mynode_app_versions_custom.sh"):
        return to_string( get_file_contents("/mnt/hdd/mynode/settings/mynode_app_versions_custom.sh") )
    return ""

def reset_custom_app_version_data():
    os.system("rm -f /usr/share/mynode/mynode_app_versions_custom.sh")
    os.system("rm -f /mnt/hdd/mynode/settings/mynode_app_versions_custom.sh")
    os.system("sync")
    trigger_application_refresh()

######################################################################################
## Custom App Versions
######################################################################################
def has_custom_app_version(short_name):
    if os.path.isfile("/home/bitcoin/.mynode/"+short_name+"_version_latest_custom"):
        return True
    if os.path.isfile("/mnt/hdd/mynode/settings/"+short_name+"_version_latest_custom"):
        return True
    return False

# Returns {short_name: version} for the legacy apps in mynode_app_versions.sh, as this release
# ships them. The script applies pinned versions as it sets each variable (X=$(get_app_version "$X" "app")),
# so it is run with those lines and the custom versions file left out.
def get_legacy_app_release_versions(versions_file="/usr/share/mynode/mynode_app_versions.sh"):
    versions = {}
    try:
        with open(versions_file, "r") as f:
            script = f.read()

        pin_line = re.compile(r'^\s*([A-Z0-9_]+)=\$\(get_app_version "\$\1" "([a-z0-9_]+)"\)\s*$', re.M)
        variables = pin_line.findall(script)
        script = pin_line.sub("", script)
        script = re.sub(r'source \S*mynode_app_versions_custom\.sh', ':', script)
        # Sourcing the script also prints device info, so mark the lines to read back
        for variable, short_name in variables:
            script += '\necho "MYNODE_RELEASE_VERSION {} ${}"'.format(short_name, variable)

        output = to_string(subprocess.check_output(["/bin/bash", "-s"], input=to_bytes(script), stderr=subprocess.DEVNULL, timeout=30))
        for line in output.splitlines():
            parts = line.split()
            if len(parts) == 3 and parts[0] == "MYNODE_RELEASE_VERSION":
                versions[ parts[1] ] = parts[2][0:16]
    except Exception as e:
        log_message("get_legacy_app_release_versions exception: {}".format(str(e)))
    return versions

# True if version is newer than other_version, comparing their numbers (v0.21.3-beta is 0,21,3).
# Versions without a leading number, like commit hashes, can't be compared and are never newer.
def is_newer_app_version(version, other_version):
    def parse(v):
        v = to_string(v).strip()
        if re.fullmatch(r'[0-9a-f]{7,}', v):
            return None
        m = re.match(r'^v?(\d+(?:\.\d+)*)', v)
        if not m:
            return None
        return [int(n) for n in m.group(1).split(".")]
    a = parse(version)
    b = parse(other_version)
    if a == None or b == None:
        return False
    return a > b

# The owner can turn off the MyNode login for an app that is safe with only its own login. The app's
# JSON names the first version that is, as login_optional_since.
def can_turn_off_app_login(app):
    since = app.get("login_optional_since", "")
    version = app.get("current_version", "")
    return since != "" and (version == since or is_newer_app_version(version, since))

def is_app_login_turned_off(app):
    return can_turn_off_app_login(app) and settings_file_exists("login_turned_off_" + app["short_name"])

def set_app_login_turned_off(short_name, turned_off):
    if turned_off:
        create_settings_file("login_turned_off_" + short_name)
    else:
        delete_settings_file("login_turned_off_" + short_name)

def save_custom_app_version(short_name, version):
    set_file_contents("/home/bitcoin/.mynode/"+short_name+"_version_latest_custom", version)
    set_file_contents("/mnt/hdd/mynode/settings/"+short_name+"_version_latest_custom", version)
    os.system("sync")
    trigger_application_refresh()

def clear_custom_app_version(short_name):
    delete_file("/home/bitcoin/.mynode/"+short_name+"_version_latest_custom")
    delete_file("/mnt/hdd/mynode/settings/"+short_name+"_version_latest_custom")
    os.system("sync")
    trigger_application_refresh()


######################################################################################
## Single Application Actions
######################################################################################
# Where the commands of command-line tools are linked (see command_path)
APP_COMMANDS_FOLDER = "/usr/local/bin"

def create_application_user(app_data):
    #log_message("  Running create_application_user...")
    username = app_data["linux_user"]
    if not linux_user_exists(username):
        linux_create_user(username)
    
    # Add the user to the bitcoin group, unless the app gets its own credentials instead
    if username != "bitcoin":
        if app_data["linux_user_in_bitcoin_group"]:
            add_user_to_group(username, "bitcoin")
        else:
            remove_user_from_group(username, "bitcoin")

    # Root starts the containers of apps, so the app's user is not in the docker group
    if username not in ["root", "admin"]:
        remove_user_from_group(username, "docker")

    # Other groups an app's own user can ask for with linux_user_groups
    if username not in ["bitcoin", "root", "admin"]:
        for group in LINUX_USER_GROUPS:
            if group not in app_data["linux_user_groups"]:
                remove_user_from_group(username, group)
            elif linux_group_exists(group):
                add_user_to_group(username, group)
            else:
                log_message("  Group {} does not exist, {} was not added to it".format(group, username))
        for group in app_data["linux_user_groups"]:
            if group not in LINUX_USER_GROUPS:
                log_message("  ERROR: linux_user_groups of {} has unknown group {}".format(app_data["short_name"], group))

# Removes the account's crontab and ends its user manager, which run programs of the account outside
# the app's service, also after a restart of the device
def clear_user_autostart(username):
    service = "user@{}.service".format(pwd.getpwnam(username).pw_uid)
    for cmd in [["crontab", "-u", username, "-r"], ["loginctl", "disable-linger", username],
                ["systemctl", "stop", service], ["systemctl", "reset-failed", service]]:
        subprocess.call(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

# No app uses a crontab or a user manager
def clear_application_autostart(apps):
    for username in sorted(set(app["linux_user"] for app in apps if has_own_account(app))):
        files = [folder + username for folder in ["/var/spool/cron/crontabs/", "/var/lib/systemd/linger/"]]
        if any(os.path.exists(f) for f in files) and linux_user_exists(username):
            log_message("  Removing the crontab and user manager of {}".format(username))
            clear_user_autostart(username)

# Ends everything that runs as the app's own account, before its files are installed and after its install
# script. The app's service has to be stopped. An account that something else uses too is left alone.
def end_application_processes(app_data):
    username = app_data["linux_user"]
    if username != app_data["short_name"] or not linux_user_exists(username):
        return
    kill_all = ["runuser", "-u", username, "--", "/bin/bash", "-c", "kill -KILL -1"]
    subprocess.call(kill_all, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    clear_user_autostart(username)
    subprocess.call(kill_all, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

def update_application_folder_owner(app_data):
    # Folders of an app that moved from the bitcoin user to its own user, or back, keep their old
    # owner until it is reinstalled, so hand them to the app's user
    username = app_data["linux_user"]
    old_username = "bitcoin"
    if username == "bitcoin":
        old_username = app_data["short_name"]   # An app's own user has the app's name
    elif app_data["linux_user_in_bitcoin_group"]:
        return
    for folder in [app_data["install_folder"], app_data["storage_folder"]]:
        if os.path.isdir(folder) and not os.path.islink(folder) and get_file_owner(folder) == old_username:
            log_message("  Changing owner of {} to {}...".format(folder, username))
            run_linux_cmd(["chown", "-R", "{}:{}".format(username, username), folder])

# The data drive can come from another install of MyNode, where the app's account had another number, which
# can be another account's here. Everything in the data folder belongs to the app's account, as after an
# install. Only the folder itself is checked. chown changes it last, so one that was cut short runs again.
# No other account opens the folder. The containers of root's apps can run as other users, so those folders
# are left as they are.
def correct_storage_folder_owner(app_data):
    username = app_data["linux_user"]
    data_folder = app_data["storage_folder"]
    if username in ["root", "admin"] or not linux_user_exists(username):
        return
    if not os.path.isdir(data_folder) or os.path.islink(data_folder):
        return
    account = pwd.getpwnam(username)
    info = os.lstat(data_folder)
    if (info.st_uid, info.st_gid) != (account.pw_uid, account.pw_gid):
        log_message("  Changing owner of {} from {}:{} to {}...".format(data_folder, info.st_uid, info.st_gid, username))
        run_linux_cmd(["chown", "-Rh", "{}:{}".format(account.pw_uid, account.pw_gid), data_folder], ignore_failure=True)
    if info.st_mode & 0o077:
        run_linux_cmd(["chmod", "700", data_folder], ignore_failure=True)

def take_over_built_in_install(app_data):
    # Apps that used to be built into MyNode are taken over as they are. Their install marker and
    # version file have the same names, so the app is only reinstalled if its version changed.
    short_name = app_data["short_name"]

    # Only built-in apps have this file. It would be used instead of the version in the app JSON.
    for folder in ["/home/bitcoin/.mynode", "/mnt/hdd/mynode/settings"]:
        delete_file("{}/{}_version_latest".format(folder, short_name))

    # The install folder is named after the app now
    if app_data["previous_install_folder"] == None:
        return
    if not re.match(r"^[A-Za-z0-9_-]+$", str(app_data["previous_install_folder"])):
        log_message("  App {} has an unusable previous_install_folder".format(short_name))
        return
    previous_folder = "/opt/mynode/{}".format(app_data["previous_install_folder"])
    install_folder = app_data["install_folder"]
    if os.path.isdir(previous_folder) and not os.path.islink(previous_folder) and not os.path.lexists(install_folder):
        log_message("  Moving {} to {}...".format(previous_folder, install_folder))
        run_linux_cmd(["mv", "-T", previous_folder, install_folder])

def create_application_install_folder(app_data):
    log_message("  Running create_application_install_folder...")
    app_folder = app_data["install_folder"]

    # Clear old data (not storage)
    if os.path.isdir(app_folder):
        log_message("  App folder exists, deleting...")
        run_linux_cmd(["rm", "-rf", app_folder])

    log_message("  Making application install folder...")
    run_linux_cmd(["mkdir", app_folder])

    # Set folder permissions (always set for now - could check to see if already proper user)
    log_message("  Updating install folder permissions...")
    run_linux_cmd(["chown", "-R", "{}:{}".format(app_data["linux_user"], app_data["linux_user"]), app_folder])

def create_application_storage_folder(app_data):
    log_message("  Running create_application_storage_folder...")
    data_folder = app_data["storage_folder"]

    log_message("  Making application storage_folder...")
    run_linux_cmd(["mkdir", "-p", data_folder])

    # Set folder permissions (always set for now - could check to see if already proper user)
    log_message("  Updating storage folder permissions...")
    run_linux_cmd(["chown", "-R", "{}:{}".format(app_data["linux_user"], app_data["linux_user"]), data_folder])
    if app_data["linux_user"] not in ["root", "admin"]:
        run_linux_cmd(["chmod", "700", data_folder])

def create_application_folders(app_data):
    log_message("  Running create_application_folders...")

    create_application_install_folder(app_data)
    create_application_storage_folder(app_data)

def get_application_command_link(app_data):
    return "{}/{}".format(APP_COMMANDS_FOLDER, app_data["short_name"])

# Whether there is a command of this name that is not the one in this install folder
def is_other_command(name, install_folder):
    for folder in ["/usr/local/sbin", "/usr/local/bin", "/usr/sbin", "/usr/bin", "/sbin", "/bin"]:
        path = "{}/{}".format(folder, name)
        if os.path.lexists(path) and not (os.path.islink(path) and os.readlink(path).startswith(install_folder + "/")):
            return True
    return False

def install_application_command(app_data):
    # Put a command-line tool on the PATH, under the app's short name. Its install script runs as
    # the app's own user, which can't write there. The finished install folder is given to root, and
    # changes again only when the tool is installed, upgraded or uninstalled.
    if app_data["command_path"] == None:
        return
    install_folder = app_data["install_folder"]
    program = "{}/{}".format(install_folder, app_data["command_path"])
    link = get_application_command_link(app_data)
    if not is_safe_name(app_data["short_name"]) or not is_safe_command_path(app_data["command_path"]):
        raise ValueError("App {} has an unusable command_path".format(app_data["short_name"]))
    if not os.path.isfile(program) or not os.access(program, os.X_OK):
        raise ValueError("The install did not make {}".format(program))
    if os.path.lexists(link) and not os.path.islink(link):
        raise ValueError("{} exists and is not a link".format(link))
    # Only an app that comes with MyNode replaces a command, such as its older version
    if app_data["short_name"] not in (get_shipped_app_names() or [app_data["short_name"]]) and \
            is_other_command(app_data["short_name"], install_folder):
        raise ValueError("There already is a command named {}".format(app_data["short_name"]))

    log_message("  Adding command {}...".format(link))
    run_linux_cmd(["chown", "-R", "root:root", install_folder])
    run_linux_cmd(["ln", "-sfn", program, link + ".new"])
    run_linux_cmd(["mv", "-T", link + ".new", link])

    # The new command works, so the copy an older version installed can go
    run_linux_cmd(["/usr/bin/mynode_remove_old_command.sh", app_data["short_name"]], ignore_failure=True)

def uninstall_application_command(app_data):
    if app_data["command_path"] == None or not is_safe_name(app_data["short_name"]):
        return
    link = get_application_command_link(app_data)
    if os.path.islink(link) and os.readlink(link).startswith(app_data["install_folder"] + "/"):
        os.remove(link)
    run_linux_cmd(["/usr/bin/mynode_remove_old_command.sh", app_data["short_name"]], ignore_failure=True)

def create_application_tor_service(app_data):
    has_ports = False
    run_linux_cmd(["mkdir", "-p", "/etc/torrc.d"])
    torrc_name = app_data["short_name"]
    # An app that used to be built into MyNode may have this file already. It is kept in use, since
    # tor does not start with two files for one hidden service folder.
    built_in_torrc_name = "mynode_{}".format(app_data["tor_service_name"])
    if os.path.isfile("/etc/torrc.d/"+built_in_torrc_name):
        delete_file("/etc/torrc.d/"+torrc_name)
        torrc_name = built_in_torrc_name
    torrc_file = "/etc/torrc.d/"+torrc_name
    contents = "# Hidden Service for {}\n".format(app_data["short_name"])
    contents += "HiddenServiceDir /var/lib/tor/mynode_{}/\n".format(app_data["tor_service_name"])
    if "http_port" in app_data and app_data["http_port"] != None:
        contents += "HiddenServicePort 80 127.0.0.1:{}\n".format(app_data["http_port"])
        has_ports = True
    if "https_port" in app_data and app_data["https_port"] != None:
        contents += "HiddenServicePort 443 127.0.0.1:{}\n".format(app_data["https_port"])
        has_ports = True
    if "extra_ports" in app_data and app_data["extra_ports"] != None:
        for p in app_data["extra_ports"]:
            contents += "HiddenServicePort {} 127.0.0.1:{}\n".format(p, p)
            has_ports = True

    if has_ports:
        with open(torrc_file, "w") as f:
            f.write(contents)
        run_linux_cmd(["/usr/bin/mynode_gen_tor_config.sh", torrc_name])

# Check a downloaded source tarball against the app's pinned "<version> <sha256>" value
# (download_source_sha256, see scripts/print_app_download_hashes.sh). Apps without a pin
# and versions chosen by the user are not checked.
def check_app_download_hash(app_data, path):
    import hashlib

    pinned = app_data.get("download_source_sha256")
    if not pinned or app_data["download_type"] != "source":
        return
    parts = pinned.split()
    if len(parts) != 2:
        raise ValueError("Invalid download_source_sha256 for {}".format(app_data["short_name"]))
    pinned_version, pinned_hash = parts

    version = app_data["latest_version"]
    if version != pinned_version:
        if app_data["has_custom_version"]:
            log_message("  Custom {} version {}, skipping download hash check".format(app_data["short_name"], version))
            return
        raise ValueError("No download hash for {} {}".format(app_data["short_name"], version))

    sha256 = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            sha256.update(chunk)
    if sha256.hexdigest() != pinned_hash.lower():
        raise ValueError("Download hash mismatch for {} {}".format(app_data["short_name"], version))
    log_message("  Download hash OK for {} {}".format(app_data["short_name"], version))

# The pinned images of an app with "docker" set, as mynode-app-docker takes them: IMAGE_DIGEST in
# install_env_vars, or <CONTAINER>_IMAGE_DIGEST for each container it pulls when it has several
def get_docker_image_digests(app_data):
    env_vars = app_data["install_env_vars"] or {}
    if "containers" not in app_data["docker"]:
        return [str(env_vars["IMAGE_DIGEST"])] if env_vars.get("IMAGE_DIGEST") else []
    digests = []
    for container in app_data["docker"]["containers"]:
        digest = env_vars.get("{}_IMAGE_DIGEST".format(container["name"].upper().replace("-", "_")))
        if digest and container.get("pull"):
            digests.append("{} {}".format(container["name"], digest))
    return digests

# An app with "docker" set leaves its image to MyNode: its own user cannot use Docker
def install_application_docker_image(app_data):
    if not app_data.get("docker"):
        return
    log_message("  Running install_application_docker_image...")
    cmd = ["/usr/bin/mynode-app-docker", "install", app_data["short_name"], "--version", str(app_data["latest_version"])]
    for digest in get_docker_image_digests(app_data):
        cmd += ["--digest", digest]
    if app_data["has_custom_version"]:
        cmd.append("--custom")
    # Output goes to stderr, like the install script's, so it shows on the console
    subprocess.check_call(cmd, stdout=2)

def uninstall_application_docker_image(app_data):
    if not app_data.get("docker"):
        return
    run_linux_cmd(["/usr/bin/mynode-app-docker", "uninstall", app_data["short_name"]], ignore_failure=True)

def install_application_tarball(app_data):
    log_message("  Running install_application_tarball...")

    ignore_failure = True

    linux_user = app_data["linux_user"]

    # Download and extract
    if not app_data["download_skip"]:
        download_url = "not_specified"
        if app_data["download_type"] == "source" and app_data["download_source_url"] == None:
            log_message("  APP MISSING SOURCE DOWNLOAD URL")
            raise ValueError("APP MISSING SOURCE DOWNLOAD URL")
        if app_data["download_type"] == "binary" and app_data["download_binary_url"] == None:
            log_message("  APP MISSING BINARY DOWNLOAD URL")
            raise ValueError("APP MISSING BINARY DOWNLOAD URL")

        if app_data["download_type"] == "source":
            download_url = app_data["download_source_url"]
        elif app_data["download_type"] == "binary":
            found = False
            for arch in app_data["download_binary_url"]:
                if arch == get_device_arch():
                    download_url = app_data["download_binary_url"][arch]
                    found = True
            if not found:
                log_message("  CANNOT FIND BINARY URL FOR APP: {} CURRENT ARCH: {}".format(app_data["short_name"], get_device_arch()))
        else:
            log_message("  UNKNOWN download_type {}".format(app_data["download_type"]))
            raise ValueError("  UNKNOWN download_type {}".format(app_data["download_type"]))
        if not is_safe_download_url(download_url):
            log_message("  REFUSING DOWNLOAD URL: {}".format(download_url))
            raise ValueError("  REFUSING DOWNLOAD URL: {}".format(download_url))
        # New folders for each install: the download stays root's (readable by the app user), and the
        # extract folder belongs to the app user, who unpacks into it
        download_dir = tempfile.mkdtemp(prefix="mynode_app_download_")
        extract_dir = tempfile.mkdtemp(prefix="mynode_app_extract_")
        try:
            os.chmod(download_dir, 0o755)
            run_linux_cmd_args(["chown", linux_user, extract_dir])
            tarball = os.path.join(download_dir, "app.tar.gz")
            run_linux_cmd_args(["wget", "-O", tarball, download_url])

            time.sleep(1)
            run_linux_cmd(["sync"])
            check_app_download_hash(app_data, tarball)
            # Unpacked, renamed and copied as the app user, who owns both folders
            run_linux_cmd(["sudo", "-u", linux_user, "tar", "-xvf", tarball, "-C", extract_dir + "/"])
            run_linux_cmd(["sudo", "-u", linux_user, "mv"] + glob.glob(extract_dir + "/*") + [extract_dir + "/app"])
            if os.path.islink(extract_dir + "/app") or not os.path.isdir(extract_dir + "/app"):
                raise ValueError("The download of {} is not a folder".format(app_data["short_name"]))

            # Move tarball contents to app folder
            run_linux_cmd(["sudo", "-u", linux_user, "rsync", "-var", "--delete-after", extract_dir + "/app/", app_data["install_folder"] + "/"])
        finally:
            run_linux_cmd(["rm", "-rf", download_dir, extract_dir], ignore_failure)

    # Move additional app data to app installation folder
    install_application_data_files(app_data)

# Puts the app's app_data folder in its install folder, in place of the one from before. The copy is
# made next to the install folder, which belongs to the app user, and then moved in with its owner set.
def install_application_data_files(app_data):
    source = get_dynamic_app_dir() + "/" + app_data["short_name"] + "/app_data"
    dest = app_data["install_folder"] + "/app_data"
    run_linux_cmd(["rm", "-rf", dest])
    if not os.path.isdir(source):
        return
    work_dir = tempfile.mkdtemp(prefix=".app_data_", dir=os.path.dirname(app_data["install_folder"]))
    try:
        run_linux_cmd(["cp", "-r", source, work_dir + "/app_data"])
        run_linux_cmd(["chown", "-R", "{}:{}".format(app_data["linux_user"], app_data["linux_user"]), work_dir + "/app_data"])
        os.rename(work_dir + "/app_data", dest)
    finally:
        run_linux_cmd(["rm", "-rf", work_dir], ignore_failure=True)

def clear_installed_version(short_name):
    run_linux_cmd(["rm", "-rf", "/home/bitcoin/.mynode/{}_version".format(short_name)])
    run_linux_cmd(["rm", "-rf", "/mnt/hdd/mynode/settings/{}_version".format(short_name)])

# Clears the installed version of each app outside the built-in list that installs a Docker
# image. mynode_docker_images.sh installs an app again when it is marked installed and has no
# version. An app that can no longer be installed keeps its version.
def clear_docker_app_versions():
    for short_name in get_dynamic_app_names():
        app = get_application(short_name)
        if app and app["requires_docker_image_installation"] and app["can_reinstall"]:
            clear_installed_version(short_name)

def restart_application(short_name):
    try:
        subprocess.check_output(["systemctl", "restart", short_name])
        return True
    except Exception as e:
        return False
    finally:
        clear_service_status_cache()

# The value an app's page shows on request (app_page_secret), such as a code to pair a phone. The file
# is in the app's own folder, so only a file of the app's user counts.
def get_application_page_secret(short_name):
    app = get_application(short_name)
    if app == None or not app["is_installed"] or not isinstance(app["app_page_secret"], dict):
        return ""
    filename = app["app_page_secret"].get("file")
    if not is_safe_command_path(filename):
        return ""
    path = "{}/{}".format(app["storage_folder"], filename)
    try:
        return to_string(read_regular_file(path, 4096, owner=app["linux_user"])).strip()
    except Exception:
        return ""

def backup_data_folder(app_data):
    log_message("  Running backup_data_folder...")
    
    # Not yet implemented
    return False

def restore_data_folder(app_data):
    log_message("  Running restore_data_folder...")
    
    # Not yet implemented
    return False

def reset_data_folder(short_name):
    log_message(f"  Running reset_data_folder for '{short_name}'...")
    
    app_data = get_application(short_name)
    if not app_data:
        log_message(f"  ERROR: application '{short_name}' not found")
        return False
    data_folder = app_data["storage_folder"]
    
    # Stop the service before removing data_folder
    log_message(f"  Stopping '{short_name}'…")
    stop_service(short_name)

    # Remove App data_folder
    log_message(f"  Removing storage folder '{data_folder}'…")
    run_linux_cmd(["rm", "-rf", data_folder])

    # Re-create the storage folder
    log_message(f"  Creating storage folder '{data_folder}'…")
    create_application_storage_folder(app_data)

    # Re-start the service
    log_message(f"  Starting '{short_name}'…")
    start_service(short_name)

    return True

######################################################################################
## Bulk Application Actions
######################################################################################
def open_application_ports():
    print("Running open_application_ports...")
    trigger_application_refresh()
    apps = get_all_applications()
    update_app_port_rules(apps)
    update_firewall_rules(apps)
    return None

######################################################################################
## Dynamic Apps
######################################################################################
def get_dynamic_app_dir():
    global DYNAMIC_APPLICATIONS_FOLDER
    return DYNAMIC_APPLICATIONS_FOLDER

def get_dynamic_app_names():
    app_dir = get_dynamic_app_dir()
    app_names = []
    shipped_apps = get_shipped_app_names()
    for app_folder_name in os.listdir( app_dir ):
        if os.path.isdir(app_dir + "/" +app_folder_name):
            # Nothing is done with an app that has a name of MyNode's own or of the system's, since the
            # files to use or remove would be theirs
            is_shipped = shipped_apps == None or app_folder_name in shipped_apps
            if not is_safe_name(app_folder_name) or is_taken_app_name(app_folder_name, is_shipped):
                log_message("Skipping app folder with unusable name: {}".format(app_folder_name))
                continue
            app_names.append(app_folder_name)
    return app_names

SERVICE_RESTRICTIONS_FILE = "/usr/share/mynode/mynode_service_restrictions.conf"
SERVICE_RESTRICTIONS_LINK = "mynode_restrictions.conf"
SANDBOX_LINK = "mynode_sandbox.conf"
SANDBOX_PATHS_FILE = "mynode_sandbox_paths.conf"
SERVICE_NAME_REGEX = re.compile(r"^[A-Za-z0-9_.-]+$")    # joinmarket-api, ob-watcher, seed_bitcoin_peers

# The user a service runs as and whether it starts Docker itself. None if there is no such service.
def get_service_user_and_docker(service, systemd_dir):
    try:
        with open("{}/{}.service".format(systemd_dir, service)) as f:
            text = re.sub(r"\\\n", " ", f.read())
    except IOError:
        return None
    user = re.search(r"^User=(\S+)", text, re.M)
    runs_docker = re.search(r"^Exec\w+=.*(^|[\s/=;'\"])docker(-compose)?\s", text, re.M)
    return (user.group(1) if user else "root"), runs_docker != None

# The services that get the restrictions file: each service of an app that does not start Docker
# itself (it does not use Docker, or MyNode starts its container), when it runs as a user other
# than root
def get_restricted_services(apps, systemd_dir="/etc/systemd/system"):
    restricted = set()
    for app in apps:
        if app.get("requires_docker_image_installation", False) and not app.get("docker"):
            continue
        for service in app.get("services", [app.get("short_name", "")]):
            if not isinstance(service, str) or not SERVICE_NAME_REGEX.match(service):
                continue
            info = get_service_user_and_docker(service, systemd_dir)
            if info != None and info[0] != "root" and not info[1]:
                restricted.add(service)
    return sorted(restricted)

# Takes a settings file out of the drop-in folder of every service that is not listed
def remove_service_settings(name, services, systemd_dir):
    for path in glob.glob("{}/*.service.d/{}".format(systemd_dir, name)):
        folder = os.path.dirname(path)
        service = os.path.basename(folder)[:-len(".service.d")]
        if service not in services:
            log_message("  Removing {} from {}".format(name, service))
            os.remove(path)
            try:
                os.rmdir(folder)    # only when nothing else is in it
            except OSError:
                pass

# Link a settings file into the drop-in folder of each listed service, and take the link away from
# every other service. The file itself stays in one place.
def link_service_settings(settings_file, name, services, systemd_dir):
    for service in services:
        folder = "{}/{}.service.d".format(systemd_dir, service)
        link = "{}/{}".format(folder, name)
        if os.path.islink(link) and os.readlink(link) == settings_file:
            continue
        log_message("  Adding {} to {}".format(name, service))
        os.makedirs(folder, exist_ok=True)
        if os.path.lexists(link + ".new"):
            os.remove(link + ".new")
        os.symlink(settings_file, link + ".new")
        os.rename(link + ".new", link)    # also replaces a plain file of that name
    remove_service_settings(name, services, systemd_dir)

# The restrictions file goes to every restricted service
def update_service_restrictions(apps, systemd_dir="/etc/systemd/system", restrictions_file=SERVICE_RESTRICTIONS_FILE):
    if not os.path.isfile(restrictions_file):
        log_message("  ERROR: Missing {}".format(restrictions_file))
        return []
    restricted = get_restricted_services(apps, systemd_dir)
    link_service_settings(restrictions_file, SERVICE_RESTRICTIONS_LINK, restricted, systemd_dir)
    return restricted

# The sandbox file goes to the services of each app that runs in the sandbox, when they are restricted
# services. A service that needs more than that file, such as an app's read_paths, gets a second one.
def update_service_sandboxes(apps, restricted, systemd_dir="/etc/systemd/system", sandbox_file=SANDBOX_FILE):
    if not os.path.isfile(sandbox_file):
        log_message("  ERROR: Missing {}".format(sandbox_file))
        return []
    sandboxed = []
    paths_configs = {}
    for app in apps:
        if get_app_sandbox_settings(app) == None:
            continue
        name = app.get("short_name", "")
        services = [s for s in app.get("services", [name]) if os.path.isfile("{}/{}.service".format(systemd_dir, s))]
        if not services:
            continue
        for error in get_app_sandbox_errors(app):
            log_message("  ERROR: {}: {}".format(name, error))
        for service in services:
            if service not in restricted or service in sandboxed:
                log_message("  ERROR: Cannot use the sandbox for {}".format(service))
                continue
            sandboxed.append(service)
            config = get_app_sandbox_paths_config(app, service)
            if config != None:
                paths_configs[service] = config

    link_service_settings(sandbox_file, SANDBOX_LINK, sandboxed, systemd_dir)
    for service, config in paths_configs.items():
        path = "{}/{}.service.d/{}".format(systemd_dir, service, SANDBOX_PATHS_FILE)
        with open(path + ".new", "w") as f:
            f.write(config)
        os.chmod(path + ".new", 0o644)
        os.rename(path + ".new", path)
    remove_service_settings(SANDBOX_PATHS_FILE, list(paths_configs), systemd_dir)
    return sandboxed

# The built-in apps that run in the sandbox: the ones that set "sandbox". When the owner's own settings
# for LND or Lightning Terminal name a file that is not in it, LND, Loop, Pool and Lightning Terminal
# all run without it, so LND still starts. Saving those settings reboots the device, which comes here.
def get_sandboxed_builtin_apps(apps):
    apps = [app for app in apps if app.get("sandbox") != None]
    try:
        outside = get_custom_config_paths_outside(apps)
    except Exception as e:
        outside = ["a file that could not be read ({})".format(str(e))]
    if outside:
        log_message("  LND, Loop, Pool and Lightning Terminal run without the sandbox. A custom config names: {}".format(", ".join(outside)))
        apps = [app for app in apps if app.get("linux_user") != SANDBOX_LND_USER]
    return apps

# The definitions of the built-in apps
def get_builtin_app_definitions():
    try:
        with open("/usr/share/mynode/application_info.json", "r") as f:
            return json.load(f)
    except Exception as e:
        log_message("  ERROR: Error loading application_info.json ({})".format(str(e)))
    return []

# The definitions of the apps in /usr/share/mynode_apps, as written in their JSON files
def get_dynamic_app_definitions():
    apps = []
    for app_name in get_dynamic_app_names():
        try:
            apps.append(load_app_definition(get_dynamic_app_dir() + "/" + app_name))
        except Exception as e:
            log_message("  ERROR: Error loading {}.json file ({})".format(app_name, str(e)))
    return apps

# The reasons for each app that cannot be loaded, by its name
def get_dynamic_app_package_errors():
    try:
        apps = get_dynamic_app_definitions()
        installed = [app["short_name"] for app in apps if is_installed(app["short_name"])]
        with open("/usr/share/mynode/application_info.json", "r") as f:
            builtin_apps = json.load(f)
        return get_all_app_package_errors(apps, get_dynamic_app_dir(), builtin_apps, installed, get_shipped_app_names())
    except Exception as e:
        log_message("  ERROR: Apps could not be checked ({})".format(str(e)))
        return {app_name: ["Its files could not be checked"] for app_name in get_dynamic_app_names()}

def install_app_nginx_config(app_info):
    app_name = app_info["short_name"]
    config = get_app_nginx_config(app_info)
    if config == None:
        log_message("  ERROR: nginx setting of {} cannot be used: {}".format(app_name, "; ".join(get_app_nginx_errors(app_info))))
        return False
    # Written outside sites-enabled first, so nginx never loads a partial file
    tmp_file = "/etc/nginx/https_{}.conf.new".format(app_name)
    try:
        with open(tmp_file, "w") as f:
            f.write(config)
        os.chmod(tmp_file, 0o644)
        os.replace(tmp_file, "/etc/nginx/sites-enabled/https_{}.conf".format(app_name))
    except Exception as e:
        log_message("  ERROR: nginx config of {} was not saved: {}".format(app_name, str(e)))
        return False
    return True

# Writes the ports nginx passes on to containers of installed apps. Returns whether they changed, which
# nginx only sees after a reload.
def update_app_tcp_config():
    path = "/etc/nginx/mynode/mynode_app_tcp_ports.conf"
    config = get_app_tcp_config(get_all_applications())
    if os.path.isfile(path) and to_string(get_file_contents(path)) == config.strip():
        return False
    try:
        # The temporary name does not match the include pattern, so nginx never reads a partial file
        with open(path + ".new", "w") as f:
            f.write(config)
        os.chmod(path + ".new", 0o644)
        os.replace(path + ".new", path)
    except Exception as e:
        log_message("  ERROR: The nginx config of app ports was not saved: {}".format(str(e)))
        return False
    return True

# Copies one of the app's files to where it is used, if the app has it
def install_app_file(src, dst):
    if os.path.isfile(src):
        run_linux_cmd(["cp", "-f", src, dst], ignore_failure=True)

# Turns off an app that cannot be loaded, and leaves the reasons for the web interface. Its data stays,
# and it can be enabled again once an update of the app can be loaded.
def refuse_application(app_name, errors):
    for error in errors:
        log_message("  ERROR: {} cannot be used: {}".format(app_name, error))
    os.makedirs(BLOCKED_APPLICATIONS_FOLDER, exist_ok=True)
    set_file_contents(os.path.join(BLOCKED_APPLICATIONS_FOLDER, app_name), PACKAGE_BLOCK_REASON + "\n" + "\n".join(errors) + "\n")
    disable_service(app_name)

    # What an earlier version of the app installed
    files = ["/etc/systemd/system/{}.service", "/etc/nginx/sites-enabled/https_{}.conf", "/etc/torrc.d/{}"]
    files += ["/usr/bin/service_scripts/" + action + "_{}.sh" for action in ["pre", "post", "install", "uninstall"]]
    for path in files:
        delete_file(path.format(app_name))

def install_app_service(app_info, app_dir):
    # The lines that can be used, not the app's own file
    contents = get_app_service(app_info, app_dir)
    if contents == None:
        return
    path = "/etc/systemd/system/{}.service".format(app_info["short_name"])
    with open(path + ".new", "w") as f:
        f.write(contents)
    os.chmod(path + ".new", 0o644)
    os.rename(path + ".new", path)

def init_dynamic_app(app_info, at_startup=False):
    app_name = app_info["short_name"]
    if not is_safe_name(app_name):
        log_message(" Skipping app with unusable short_name")
        return
    app_dir = DYNAMIC_APPLICATIONS_FOLDER + "/" + app_name
    log_message(" Loading " + app_name + "...")
    if get_app_block_reason(app_name).startswith(PACKAGE_BLOCK_REASON):
        delete_file(os.path.join(BLOCKED_APPLICATIONS_FOLDER, app_name))
    # Create user if necessary
    create_application_user(app_info)
    take_over_built_in_install(app_info)
    update_application_folder_owner(app_info)
    if at_startup:
        correct_storage_folder_owner(app_info)
    # A new drive does not have the data folders of the apps on the OS disk
    if app_info["is_installed"] and is_mynode_drive_mounted() and not os.path.isdir(app_info["storage_folder"]):
        create_application_storage_folder(app_info)
    # Install Service File
    install_app_service(app_info, app_dir)
    # Install App Icon
    install_app_file(app_dir+"/"+app_name+".png", "/var/www/mynode/static/images/app_icons/"+app_name+".png")
    # Install Screenshots
    screenshots_dir = "/var/www/mynode/static/images/screenshots/"+app_name
    run_linux_cmd(["rm", "-rf", screenshots_dir])
    run_linux_cmd(["mkdir", "-p", screenshots_dir])
    if os.path.isdir(app_dir+"/screenshots"):
        for s in os.listdir(app_dir+"/screenshots"):
            if s.endswith(".png") and not s.startswith("."):
                install_app_file(app_dir+"/screenshots/"+s, screenshots_dir+"/"+s)
    # Install scripts
    for action in ["pre", "post", "install", "uninstall"]:
        script = "{}_{}.sh".format(action, app_name)
        install_app_file(app_dir+"/scripts/"+script, "/usr/bin/service_scripts/"+script)
    # Install NGINX config, made from the app's nginx setting
    if app_info["nginx"] != None:
        install_app_nginx_config(app_info)
    else:
        delete_file("/etc/nginx/sites-enabled/https_"+app_name+".conf")

    # Every app gets the standard app page. Page code of an earlier version is removed.
    if "custom_app_page" in app_info:
        log_message("  {} sets custom_app_page, which is no longer used: it gets the standard app page".format(app_name))
    run_linux_cmd(["rm", "-rf", "/var/www/mynode/app/"+app_name, "/var/www/mynode/templates/app/"+app_name])

    # For "node" type apps
    #log_message("  TODO: Need node special files???")

    # For "python" type apps
    #log_message("  TODO: Need python special files???")

    # For "docker" type apps
    #log_message("  TODO: Build dockerfile???")
    #log_message("  TODO: Install dockerfile???")

    # Move update app_data files of dynamic apps that have been installed
    if os.path.isdir(app_info["install_folder"] + "/app_data"):
        install_application_data_files(app_info)

    # Setup tor hidden service
    create_application_tor_service(app_info)

    log_message(" Done.")

# at_startup: the drive was just mounted and no app runs yet
def init_dynamic_apps(short_name="all", need_drive=True, at_startup=False):
    # Ensure external drive is mounted (there is none while a new device is set up)
    if need_drive and not is_mynode_drive_mounted():
        log_message("  ERROR: Data drive not mounted. Cannot Init Dynamic Apps.")
        return
    
    # Loop over each app
    root_app_dir = get_dynamic_app_dir()
    app_names = get_dynamic_app_names()
    package_errors = get_dynamic_app_package_errors()
    for app_name in app_names:
        if short_name == "all" or short_name == app_name:
            log_message("Found Application: {}".format(app_name))
            app_dir = root_app_dir + "/" + app_name
            try:
                app_info = load_app_definition(app_dir)
            except Exception as e:
                refuse_application(app_name, ["Its JSON file cannot be used ({})".format(str(e))])
                continue
            if app_name in package_errors:
                refuse_application(app_name, package_errors[app_name])
                continue
            try:
                init_dynamic_app(initialize_application_defaults(app_info), at_startup)

            except Exception as e:
                log_message("  ERROR: Error loading {}.json file ({})".format(app_name, str(e)))

    # Service restrictions for apps that do not use Docker (all apps, built-in ones included), and
    # the sandbox (dynamic apps, and the built-in apps that set "sandbox")
    try:
        builtin_apps = get_builtin_app_definitions()
        dynamic_apps = get_dynamic_app_definitions()
        restricted = update_service_restrictions(builtin_apps + dynamic_apps)
        update_service_sandboxes(get_sandboxed_builtin_apps(builtin_apps) + dynamic_apps, restricted)
        clear_application_autostart(builtin_apps + dynamic_apps)
    except Exception as e:
        log_message("  ERROR: Error updating service restrictions ({})".format(str(e)))

    # Reload systemctl files
    os.system("systemctl daemon-reload")

    # Enable or disable tor hidden services (upgrades restore the default files)
    os.system("/usr/bin/mynode_gen_tor_config.sh")

    # Mark app db for needing reload
    clear_application_cache()

    # The accounts of new apps exist now, so their ports can be limited to them
    update_app_port_rules(get_all_applications())

    # nginx is not reloaded here: until the restart that follows an upgrade, an app that ran without a
    # container before still uses its port
    update_app_tcp_config()

# Runs the app's install or uninstall script as the app's user, in its install folder. The app's
# variables are set by the last step, which already runs as that user.
def run_application_script(app_data, action, home_folder=None):
    script = "/usr/bin/service_scripts/{}_{}.sh".format(action, app_data["short_name"])
    cmd = ["sudo", "-u", app_data["linux_user"]]
    if home_folder != None:
        cmd += ["--preserve-env", "HOME={}".format(home_folder)]
    if app_data["linux_user"] != "root":
        # As in the app's service, sudo and su do not work in the script
        cmd += ["/usr/bin/setpriv", "--no-new-privs"]
    cmd += ["/usr/bin/env"] + get_app_script_variables(app_data) + ["/bin/bash", script]
    folder = app_data["install_folder"] if os.path.isdir(app_data["install_folder"]) else "/"
    # Output goes to stderr, so it is visible on the console
    code = subprocess.call(cmd, cwd=folder, stdout=2)
    if code != 0:
        raise ValueError("{} returned {}".format(script, code))

def upgrade_dynamic_apps(short_name="all"):
    log_message("Running upgrade_dynamic_apps...")

    if short_name != "all" and not is_application_valid(short_name):
        print("  Invalid app: {}".format(short_name))
        return

    # Loop over each app
    app_names = get_dynamic_app_names()

    if short_name != "all" and short_name not in app_names:
        print("  Not a dynamic app: {}".format(short_name))
        return

    for app_name in app_names:
        if short_name == "all" or short_name == app_name:
            try:
                # Get app and make sure app info is updated (otherwise installed marker may be wrong)
                app_data = get_application( app_name )
                app_data = initialize_application_defaults(app_data)

                if app_data["is_installed"]:
                    #log_message("{} vs {}".format(app_data["current_version"], app_data["latest_version"]))

                    if app_data["current_version"] != app_data["latest_version"]:
                        # Keep the installed version if the app no longer supports this device
                        if not is_app_supported(app_data):
                            log_message("  Skipping upgrade of {} ({})".format(app_name, get_app_not_supported_reason(app_data)))
                            continue

                        log_message("  Upgrading {} ({} vs {})...".format(app_name, app_data["current_version"], app_data["latest_version"]))

                        # Stop the app so its files and docker images are not in use, and
                        # start it again afterwards unless the device is shutting down
                        restart_app = False
                        if app_data["can_enable_disable"]:
                            restart_app = is_service_enabled(app_name, force_refresh=True) and not is_shutting_down()
                            stop_service(app_name)
                        if app_data["docker"]:
                            # Also the containers an older version left, which have no service
                            subprocess.call(["/usr/bin/mynode-app-docker", "stop", app_name],
                                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

                        try:
                            # Make app linux user
                            create_application_user(app_data)
                            end_application_processes(app_data)

                            # Does any app user need extra groups/permissions
                            # ???

                            # Clear old data, make app folder, make storage folder, and set folder ownership
                            create_application_folders(app_data)
                            
                            # Download tarball, extract into install folder
                            install_application_tarball(app_data)

                            # Run upgrade script
                            # Home dir can't be root's (causes docker issues), and app users have no home folder, so
                            # tools like npm use the install folder instead.
                            home_folder = app_data["install_folder"]
                            if app_data["linux_user"] == "root":
                                home_folder = "/home/root"
                            try:
                                run_application_script(app_data, "install", home_folder)
                            finally:
                                end_application_processes(app_data)

                            # Get the image of an app whose container MyNode starts. The install
                            # script has run, so a folder that is built from is ready.
                            install_application_docker_image(app_data)

                            # Add the command of a command-line tool
                            install_application_command(app_data)

                            # Mark update latest version if success
                            log_message("  Upgrade success!")
                            set_file_contents("/home/bitcoin/.mynode/{}_version".format(app_name), app_data["latest_version"])
                        except Exception as e:
                            # Write error to version file
                            log_message("  Upgrade FAILED! ({})".format(str(e)))
                            set_file_contents("/home/bitcoin/.mynode/{}_version".format(app_name), "error")

                        if restart_app:
                            start_service(app_name)
            except Exception as e:
                log_message("  ERROR: Error checking app {} for upgrade ({})".format(app_name, str(e)))

    # Serve the ports of an app that was not installed before
    clear_application_cache()
    if update_app_tcp_config():
        os.system("systemctl reload nginx")

def list_dynamic_apps():
    app_names = get_dynamic_app_names()
    print("Dynamic Apps")
    for app_name in app_names:
        print("  {}".format(app_name))

def stop_dynamic_apps(app_names):
    dynamic_app_names = get_dynamic_app_names()
    for app_name in app_names:
        for dynamic_app_name in dynamic_app_names:
            if app_name == "all" or app_name == dynamic_app_name:
                app_data = get_application( dynamic_app_name )
                if app_data["can_enable_disable"]:
                    stop_service(dynamic_app_name)


# Typically, the mynode_uninstall_app.sh runs first and calls mynode-manage-apps uninstall to run this
#   Prior to running, service should have been stopped and disabled
#   Post running, the app install folder will be deleted (not the storage folder on data drive)
# HOWEVER! To make sure running this alone works if managing apps via the CLI, those actions are repeated
def uninstall_dynamic_app(short_name):
    print("Uninstalling app {}...".format(short_name))

    app_data = get_application(short_name)
    if app_data == None:
        print(" Invalid app: {}".format(short_name))
        exit(1)

    # Run app-specific uninstall script
    if os.path.isfile("/usr/bin/service_scripts/uninstall_{}.sh".format(short_name)):
        try:
            run_application_script(app_data, "uninstall")
        except Exception as e:
            print("  Exception: {}".format(str(e)))

    # Remove the container and image of an app whose container MyNode starts
    uninstall_application_docker_image(app_data)

    # Remove the command of a command-line tool
    uninstall_application_command(app_data)

    # Revoke and delete the credentials MyNode made for the app
    run_linux_cmd(["/usr/bin/mynode_app_credentials.sh", "remove", short_name], ignore_failure=True)

    # Delete install marker files
    clear_app_installed(short_name)

    # Delete version files, or installing this version again is skipped
    delete_file("/home/bitcoin/.mynode/"+short_name+"_version")
    delete_file("/mnt/hdd/mynode/settings/"+short_name+"_version")

    # The MyNode login is back on if the app is installed again
    set_app_login_turned_off(short_name, False)

    # Disable service
    disable_service(short_name)
    end_application_processes(app_data)

    # Delete SD card folder
    run_linux_cmd(["rm", "-rf", app_data["install_folder"]])

    # Clear app data, including in the web UI if this is running from another process
    clear_application_cache()
    trigger_application_refresh()

    if update_app_tcp_config():
        os.system("systemctl reload nginx")
