from flask import send_from_directory
import os
import time
import json
import subprocess
import sys
import codecs
import urllib
import requests
import hashlib
import re
import pwd
import grp
import stat
from decimal import Decimal

mynode_logger = None

# Runtime state (status, flags, caches). systemd-tmpfiles makes the folder at boot; it is made here
# too in case this runs from a newly installed rootfs before the next reboot.
MYNODE_RUN_DIR = "/run/mynode"
try:
    if not os.path.isdir(MYNODE_RUN_DIR):
        os.makedirs(MYNODE_RUN_DIR, mode=0o755, exist_ok=True)
except Exception:
    pass

# mynode_config.sh has this name too
MYNODE_PRIVATE_GROUP = "mynode_private"

#==================================
# Python Info
#==================================
def isPython3():
    if (sys.version_info > (3, 0)):
        return True
    return False

def to_bytes(s):
    if type(s) is bytes:
        return s
    elif type(s) is str or (not isPython3() and type(s) is unicode):
        return codecs.encode(s, 'utf-8', 'ignore')
    else:
        raise TypeError("to_bytes: Expected bytes or string, but got %s." % type(s))

def to_string(s):
    b = to_bytes(s)
    r = b.decode("utf-8")
    return r

def quote_plus(s):
    if isPython3():
        return urllib.parse.quote_plus(s)
    else:
        return urllib.quote_plus(s)

def unquote_plus(s):
    if isPython3():
        return urllib.parse.unquote_plus(s)
    else:
        return urllib.unquote_plus(s)

#==================================
# Utilities
#==================================
def touch(file_path):
    if os.path.exists(file_path):
        os.utime(file_path, None)
    else:
        open(file_path, 'a').close()
    # Sync
    os.system("sync")

def delete_file(file_path):
    try:
        if os.path.exists(file_path):
            os.remove(file_path)
    except Exception as e:
        log_message("FAILED TO DELETE {}".format(file_path))
    
def get_file_contents(filename):
    contents = "UNKNOWN"
    try:
        with open(filename, "r") as f:
            contents = to_string(f.read()).strip()
    except:
        contents = "ERROR"
    return to_bytes(contents)

# Reads a file from a folder that belongs to another user. Returns its bytes, or None if it is not a
# regular file of at most max_size bytes, or not a file of the owner, when one is given.
def read_regular_file(filename, max_size, owner=None):
    fd = None
    try:
        fd = os.open(filename, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or (owner and info.st_uid != pwd.getpwnam(owner).pw_uid):
            return None
        with os.fdopen(fd, "rb") as f:
            fd = None
            data = f.read(max_size + 1)
    except Exception:
        return None
    finally:
        if fd is not None:
            os.close(fd)
    if len(data) > max_size:
        return None
    return data

def set_file_contents(filename, data):
    data = data.replace('\r\n','\n')
    try:
        with open(filename, "w") as f:
            f.write(data)
        os.system("sync")
        return True
    except:
        return False
    return False

# Like set_file_contents, but only root and the lnd user can read the file
# (see set_private_settings_owner in mynode_functions.sh)
def set_private_file_contents(filename, data):
    data = data.replace('\r\n','\n')
    try:
        fd = os.open(filename, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            os.fchmod(f.fileno(), 0o600)
            try:
                os.fchown(f.fileno(), 0, grp.getgrnam(MYNODE_PRIVATE_GROUP).gr_gid)
                os.fchmod(f.fileno(), 0o640)
            except KeyError:
                pass # The next startup makes the group and sets the file's owner
            f.write(data)
        os.system("sync")
        return True
    except:
        return False
    return False

# Only root can read the file. The contents are saved as they are.
def set_root_file_contents(filename, data):
    try:
        fd = os.open(filename, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            os.fchmod(f.fileno(), 0o600)
            f.write(data)
        os.system("sync")
        return True
    except:
        return False

# Like set_file_contents, but for a file in a folder that belongs to another user
def set_file_contents_as_user(filename, data, user):
    data = data.replace('\r\n','\n')
    try:
        subprocess.run(["/usr/bin/mynode_write_as_user.sh", user, "644", filename], input=to_bytes(data), check=True)
        os.system("sync")
        return True
    except Exception as e:
        log_message("Could not write {}: {}".format(filename, str(e)))
        return False


#==================================
# Cache Functions
#==================================
utilities_cached_data = {}

def is_cached(key, refresh_time=0): # Don't timeout by default
    global utilities_cached_data
    cache_time_key = key + "_cache_time"
    now_time = int(time.time())
    if key in utilities_cached_data:
        if refresh_time != 0 and cache_time_key in utilities_cached_data:
            if utilities_cached_data[cache_time_key] + refresh_time < now_time:
                return False
        return True
    else:
        return False

def get_cached_data(key):
    global utilities_cached_data
    if key in utilities_cached_data:
        return utilities_cached_data[key]
    return None

def set_cached_data(key, value):
    update_cached_data(key, value)

def update_cached_data(key, value):
    global utilities_cached_data
    cache_time_key = key + "_cache_time"
    now_time = int(time.time())
    utilities_cached_data[key] = value
    utilities_cached_data[cache_time_key] = now_time

def clear_cached_data(key):
    global utilities_cached_data
    cache_time_key = key + "_cache_time"
    utilities_cached_data.pop(key, None)
    utilities_cached_data.pop(cache_time_key, None)

def increment_cached_integer(key):
    if is_cached(key):
        val = get_cached_data(key)
        update_cached_data(key, val+1)
    else:
        update_cached_data(key, 1)


#==================================
# Read and Write Python Dictionaries to JSON Cache Functions
#==================================
def decimal_serializer(obj):
    if isinstance(obj, Decimal):
        return float(obj)
    return TypeError("Type not Serializable")

def set_dictionary_file_cache(data, file_path):
    try:
        with os.fdopen(os.open(file_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), 'w') as file:
            json.dump(data, file, default=decimal_serializer)
        return True
    except Exception as e:
        log_message("ERROR set_dictionary_file_cache ({}):{} ".format(file_path, str(e)))
        log_message(str(data))
        return False

def get_dictionary_file_cache(file_path):
    try:
        with open(file_path) as file:
            data = json.load(file)
        return data
    except Exception as e:
        log_message("ERROR get_dictionary_file_cache ({}): {}".format(file_path, str(e)))
        return None

#==================================
# Input Validation
#==================================
# Values that get built into file paths or passed as command arguments.
# App and setting names are plain identifiers. Wallet names also allow a dot,
# since bitcoind uses names like wallet.dat.
SAFE_NAME_REGEX = re.compile(r"^[A-Za-z0-9_]+$")
SAFE_WALLET_NAME_REGEX = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_.]*$")
# A wallet path is a wallet name, or a wallet inside one folder (specter/mywallet)
SAFE_WALLET_PATH_REGEX = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_.]*(/[A-Za-z0-9_][A-Za-z0-9_.]*)?$")
SAFE_VERSION_REGEX = re.compile(r"^[A-Za-z0-9_.-]+$")
SAFE_TOWER_REGEX = re.compile(r"^[A-Za-z0-9_.:@-]+$")
# A file inside an app's install folder (bin/myapp). No part can start with a dot, so none is "..".
SAFE_COMMAND_PATH_REGEX = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_.-]*(/[A-Za-z0-9_][A-Za-z0-9_.-]*)*$")

def is_safe_name(name):
    if name == None:
        return False
    return SAFE_NAME_REGEX.match(name) != None

def is_safe_command_path(path):
    if path == None:
        return False
    return SAFE_COMMAND_PATH_REGEX.match(path) != None

def is_safe_wallet_name(name):
    if name == None:
        return False
    if ".." in name:
        return False
    return SAFE_WALLET_NAME_REGEX.match(name) != None

def is_safe_wallet_path(name):
    if name == None:
        return False
    if ".." in name:
        return False
    return SAFE_WALLET_PATH_REGEX.match(name) != None

def is_safe_download_url(url):
    if url == None or url == "":
        return False
    return url.startswith("http://") or url.startswith("https://")

def is_safe_version(version):
    if version == None or len(version) > 64:
        return False
    if version.startswith("-") or version.startswith("."):
        return False
    if ".." in version:
        return False
    return SAFE_VERSION_REGEX.match(version) != None

def is_safe_tower(tower):
    if tower == None or tower == "":
        return False
    if tower.startswith("-"):
        return False
    return SAFE_TOWER_REGEX.match(tower) != None

#==================================
# Settings File Functions
#==================================
def create_settings_file(name):
    from drive_info import is_mynode_drive_mounted

    if not is_safe_name(name):
        log_message("Refusing to create settings file for name: {}".format(name))
        return

    folder_1="/home/bitcoin/.mynode/"
    folder_2="/mnt/hdd/mynode/settings/"
    path_1="{}{}".format(folder_1, name)
    path_2="{}{}".format(folder_2, name)
    touch(path_1)
    if is_mynode_drive_mounted():
        touch(path_2)

def delete_settings_file(name):
    if not is_safe_name(name):
        log_message("Refusing to delete settings file for name: {}".format(name))
        return

    folder_1="/home/bitcoin/.mynode/"
    folder_2="/mnt/hdd/mynode/settings/"
    path_1="{}{}".format(folder_1, name)
    path_2="{}{}".format(folder_2, name)
    path_3="{}.{}".format(folder_1, name)
    path_4="{}.{}".format(folder_2, name)
    delete_file(path_1)
    delete_file(path_2)
    delete_file(path_3)
    delete_file(path_4)

def settings_file_exists(name):
    from drive_info import is_mynode_drive_mounted

    if not is_safe_name(name):
        return False

    folder_1="/home/bitcoin/.mynode/"
    folder_2="/mnt/hdd/mynode/settings/"
    path_1="{}{}".format(folder_1, name)
    path_2="{}{}".format(folder_2, name)
    path_3="{}.{}".format(folder_1, name)
    path_4="{}.{}".format(folder_2, name)

    # The folders are root's, so another user can only look
    if os.geteuid() != 0:
        return any(os.path.isfile(path) for path in [path_1, path_2, path_3, path_4])

    # Migrate hidden files to non-hidden
    if os.path.isfile(path_3) or os.path.isfile(path_4):
        # Make sure backup file is in place
        touch(path_1)
        if is_mynode_drive_mounted():
            touch(path_2)
        delete_file(path_3)
        delete_file(path_4)

    if os.path.isfile(path_1) and os.path.isfile(path_2):
        return True
    elif os.path.isfile(path_1) or os.path.isfile(path_2):
        # Make sure backup file is in place
        touch(path_1)
        if is_mynode_drive_mounted():
            touch(path_2)
        return True
    
    return False


#==================================
# Logging Functions
#==================================
def log_message(msg):
    # Logs to www log
    global mynode_logger
    if mynode_logger != None:
        print(msg)
        mynode_logger.info(msg)

def set_logger(logger):
    global mynode_logger
    mynode_logger = logger

def get_logger():
    global mynode_logger
    return mynode_logger


#==================================
# Log functions (non-systemd based)
#==================================
def get_file_log(file_path):
    status_log = ""

    if not os.path.isfile(file_path):
        return "MISSING FILE"

    try:
        status_log = to_string(subprocess.check_output(["tail","-n","250",file_path]).decode("utf8"))
        lines = status_log.split('\n')
        lines.reverse()
        status_log = '\n'.join(lines)
    except Exception as e:
        status_log = "ERROR ({})".format(str(e))
    return status_log



#==================================
# UI Format Functions
#==================================
def format_sat_amount(amount):
    try:
        r = "{:,}".format(int(amount))
    except:
        r = amount
    return r


#==================================
# Flask Functions
#==================================
def download_file(directory, filename, as_attachment=True):
    if isPython3():
        return send_from_directory(directory=directory, path=filename, as_attachment=as_attachment)
    else:
        return send_from_directory(directory=directory, filename=filename, as_attachment=as_attachment)

#==================================
# Hashing Functions
#==================================
def get_md5_file_hash(path):
    import hashlib
    if not os.path.isfile(path):
        return "MISSING_FILE"
    try:
        return hashlib.md5(open(path,'rb').read()).hexdigest()
    except Exception as e:
        return "ERROR ({})".format(e)

#==================================
# Network Functions
#==================================
def make_tor_request(url, data, file_data=None, max_retries=5, fallback_to_ip=True, fail_delay=5):
    # Return data
    r = None

    # Setup tor proxy
    session = requests.session()
    session.proxies = {}
    session.proxies['http'] = 'socks5h://localhost:9050'
    session.proxies['https'] = 'socks5h://localhost:9050'

    # Check In
    for fail_count in range(max_retries):
        try:
            # Use tor for check in unless there have been tor 5 failures in a row
            r = None
            if fallback_to_ip and fail_count >= (max_retries - 1):
                r = requests.post(url, data=data, files=file_data, timeout=20)
            else:
                r = session.post(url, data=data, files=file_data, timeout=20)
            
            if r.status_code == 200:
                return r
            else:
                log_message("Connection to {} failed. Retrying... Code {}".format(url, r.status_code))
        except Exception as e:
            log_message("Connection to {} failed. Retrying... Exception {}".format(url, e))

        # Check in failed, try again
        time.sleep(fail_delay)

    return r

#==================================
# Linux Functions
#==================================
def run_linux_cmd_args(args, ignore_failure=False, print_command=False):
    try:
        output = to_string(subprocess.check_output(args))
        if print_command:
            print(" ".join(args))
            if output != "":
                print(output)
        return output
    except Exception as e:
        if not ignore_failure:
            log_message("ERROR in run_linux_cmd_args: {} ({})".format(" ".join(args), str(e)))
        return ""

def run_linux_cmd(args, ignore_failure=False, print_command=False):
    cmd = " ".join(args)
    try:
        output = to_string(subprocess.check_output(args))
        if print_command:
            print(cmd)
            if output != "":
                print(output)
        return output
    except Exception as e:
        print("Linux Command Failed!!!")
        print("   Command: {}".format(cmd))
        print("   Error: {}".format(str(e)))
        if ignore_failure:
            return "ERROR"
        else:
            raise e
    return "UNKNOWN"

def linux_user_exists(username):
    try:
        pwd.getpwnam(username)
        return True
    except:
        pass
    return False

# The accounts of apps get a number made from their name, so it is the same on every device and the folders
# on a data drive also fit another install. Nothing else gives out numbers from this range: useradd stops at
# 60000 and systemd at 65535, and the numbers for users in containers start at 100000.
APP_ACCOUNT_NUMBERS = (70000, 99999)

def get_app_account_number(username):
    first, last = APP_ACCOUNT_NUMBERS
    return first + int(hashlib.sha256(username.encode("utf-8")).hexdigest(), 16) % (last - first + 1)

# May need to add options for passwords, making home folder, etc... later. For now, no passwd.
def linux_create_user(username, make_home_folder=False):
    if linux_user_exists(username):
        return
    cmd = ["useradd"]
    if make_home_folder:
        cmd.append("-m")
    cmd += ["-s", "/bin/bash"]
    # With one number to choose from, useradd makes the user and its group with that number, or nothing if it
    # is taken. -l leaves out lastlog, a file with a place for every number up to the highest one.
    number_args = ["-l"]
    for key in ["UID_MIN", "UID_MAX", "GID_MIN", "GID_MAX"]:
        number_args += ["-K", "{}={}".format(key, get_app_account_number(username))]
    run_linux_cmd(cmd + number_args + [username], ignore_failure=True, print_command=True)
    if not linux_user_exists(username):
        run_linux_cmd(cmd + [username], ignore_failure=True, print_command=True)

def user_is_in_group(username, group):
    try:
        group_info = grp.getgrnam(group)
        for grpusr in group_info.gr_mem:
            if username == grpusr:
                return True
    except:
        return False
    return False

def linux_group_exists(group):
    try:
        grp.getgrnam(group)
        return True
    except KeyError:
        return False

def add_user_to_group(username, group):
    if not user_is_in_group(username, group):
        run_linux_cmd(["adduser", username, group], print_command=True)

def remove_user_from_group(username, group):
    if user_is_in_group(username, group):
        run_linux_cmd(["deluser", username, group], print_command=True)

def get_file_owner(path):
    uid = os.stat(path).st_uid
    try:
        return pwd.getpwuid(uid).pw_name
    except KeyError:
        return str(uid)
