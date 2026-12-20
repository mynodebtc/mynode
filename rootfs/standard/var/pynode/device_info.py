from config import *
from threading import Timer
import sys
from werkzeug.routing import RequestRedirect
from flask import flash, redirect
from utilities import *
from enable_disable_functions import *
from systemctl_info import *
from electrum_info import clear_electrs_info
import time
import json
import os
import shutil
import secrets
import sqlite3
import subprocess
import random
import string
import re
import psutil

try:
    import qrcode
except:
    pass
try:
    import subprocess32
except:
    pass

# Password settings
DEFAULT_PASSWORD = "bolt"
PASSWORD_MIN_LENGTH = 8
# bcrypt (used to hash the password for Thunderhub) rejects anything longer
PASSWORD_MAX_LENGTH = 72
PASSWORD_REQUIREMENTS_TEXT = "Passwords must be at least {} characters long and must contain at least two of the following: a capital letter, a number, or a special character.".format(PASSWORD_MIN_LENGTH)

# Globals
local_ip = "unknown"
cached_data = {}
warning_data = {}
ui_settings = None

#==================================
# Manage Device
#==================================
def reboot_device():
    os.system("sync")
    os.system("/usr/bin/mynode_stop_critical_services.sh")
    os.system("reboot")

def shutdown_device():
    os.system("sync")
    os.system("/usr/bin/mynode_stop_critical_services.sh")
    os.system("shutdown -h now")

def is_shutting_down():
    return os.path.isfile("/run/mynode/shutting_down")

def factory_reset():
    # Try and make sure drive is r/w
    os.system("mount -o remount,rw /mnt/hdd")

    # Delete LND data
    delete_lnd_data()

    # Delete Tor data
    reset_tor()

    # Disable services
    os.system("systemctl disable electrs --no-pager")
    os.system("systemctl disable lndhub --no-pager")
    os.system("systemctl disable btcrpcexplorer --no-pager")
    os.system("systemctl disable vpn --no-pager")

    # Trigger drive to be reformatted on reboot
    os.system("rm -f /mnt/hdd/.mynode")

    # Delete settings files on SD card
    os.system("rm -f /home/bitcoin/.mynode/.btc_lnd_tor_enabled_defaulted")
    os.system("rm -f /home/bitcoin/.mynode/btc_lnd_tor_enabled_defaulted")
    os.system("rm -f /home/bitcoin/.mynode/btc_network_settings_defaulted")
    os.system("rm -f /home/bitcoin/.mynode/lnd_network_settings_defaulted")
    os.system("rm -f /home/bitcoin/.mynode/.product_key")
    os.system("rm -f /home/bitcoin/.mynode/ui.json")

    # Reset password
    subprocess.run(["/usr/bin/mynode_chpasswd.sh"], input=DEFAULT_PASSWORD + "\n", universal_newlines=True)

    # Reboot
    reboot_device()

def check_and_mark_reboot_action(tmp_marker):
    tmp_marker_file = "/run/mynode/mark_reboot___{}".format(tmp_marker)
    if os.path.isfile(tmp_marker_file):
        flash(u'Refresh prevented - action already triggered', category="error")
        raise RequestRedirect("/")
    touch(tmp_marker_file)

def reload_throttled_data():
    global cached_data
    if os.path.isfile("/run/mynode/get_throttled_data"):
        cached_data["get_throttled_data"] = to_string( get_file_contents("/run/mynode/get_throttled_data") )

def get_throttled_data():
    global cached_data
    if "get_throttled_data" in cached_data and cached_data["get_throttled_data"] != "":
        data = cached_data["get_throttled_data"]
        hex_data = int(data, 16)
        r = {}
        r["RAW_DATA"] = data
        r["UNDERVOLTED"] = 1 if hex_data & 0x1 else 0
        r["CAPPED"] = 1 if hex_data & 0x2 else 0
        r["THROTTLED"] = 1 if hex_data & 0x4 else 0
        r["SOFT_TEMPLIMIT"] = 1 if hex_data & 0x8 else 0
        r["HAS_UNDERVOLTED"] = 1 if hex_data & 0x10000 else 0
        r["HAS_CAPPED"] = 1 if hex_data & 0x20000 else 0
        r["HAS_THROTTLED"] = 1 if hex_data & 0x40000 else 0
        r["HAS_SOFT_TEMPLIMIT"] = 1 if hex_data & 0x80000 else 0
        return r
    else:
        r = {}
        r["RAW_DATA"] = "MISSING"
        return r

#==================================
# Manage Versions and Upgrades
#==================================
def get_current_version():
    current_version = "0.0"
    try:
        with open("/usr/share/mynode/version", "r") as f:
            current_version = f.read().strip()
    except:
        current_version = "error"
    return current_version

def get_current_beta_version():
    current_beta_version = "0.0"
    try:
        with open("/usr/share/mynode/beta_version", "r") as f:
            current_beta_version = f.read().strip()
    except:
        current_beta_version = "beta_not_installed"
    return current_beta_version

def update_latest_version():
    os.system("/usr/bin/mynode_get_latest_version.sh")
    return True

def get_latest_version():
    latest_version = "0.0"
    try:
        with open("/usr/share/mynode/latest_version", "r") as f:
            latest_version = f.read().strip()
            if latest_version == "":
                latest_version = get_current_version()
    except:
        latest_version = get_current_version()
    return latest_version

def get_latest_beta_version():
    beta_version = ""
    try:
        with open("/usr/share/mynode/latest_beta_version", "r") as f:
            beta_version = f.read().strip()
    except:
        beta_version = ""
    return beta_version

def mark_upgrade_started():
    touch("/run/mynode/upgrade_started")

def is_upgrade_running():
    return os.path.isfile("/run/mynode/upgrade_started") 

# mynode_upgrade.sh exits 1 when the download or its signature check fails, before installing anything
UPGRADE_EXIT_NOT_VERIFIED = 1

def run_upgrade_script(args, log_name, append=False):
    # Runs the upgrade script and returns its exit code. Output is copied to the upgrade logs as it
    # arrives, like tee, so the upgrade page can show upgrade_log_latest.txt while it runs.
    os.system("mkdir -p /home/admin/upgrade_logs")
    os.system("cp -f /usr/bin/mynode_upgrade.sh /usr/bin/mynode_upgrade_running.sh")
    log_paths = ["/home/admin/upgrade_logs/upgrade_log_from_{}_{}.txt".format(get_current_version(), log_name),
                 "/home/admin/upgrade_logs/upgrade_log_latest.txt"]
    logs = [open(p, "ab" if append else "wb") for p in log_paths]
    try:
        p = subprocess.Popen(["/usr/bin/mynode_upgrade_running.sh"] + args,
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        while True:
            data = os.read(p.stdout.fileno(), 4096)
            if not data:
                break
            for f in logs:
                f.write(data)
                f.flush()
        return p.wait()
    finally:
        for f in logs:
            f.close()
        os.system("chown -R admin:admin /home/admin/upgrade_logs")

def run_manual_upgrade(args):
    if not is_upgrade_running():
        mark_upgrade_started()

        # Upgrade, trying the download once more if it failed (nothing is installed in that case)
        ret = run_upgrade_script(args, "upgrade")
        if ret == UPGRADE_EXIT_NOT_VERIFIED:
            run_upgrade_script(args, "upgrade", append=True)

        # Sync
        os.system("sync")
        time.sleep(1)

        # Reboot
        reboot_device()

def upgrade_device():
    run_manual_upgrade([])

OS_PACKAGES_UPGRADE_LOG = "/home/admin/upgrade_logs/upgrade_log_os_packages.txt"
OS_PACKAGES_UPGRADE_ERROR = "os_packages_upgrade_error"     # Settings file, set when the last run failed

def upgrade_os_packages():
    if not is_upgrade_running():
        mark_upgrade_started()
        delete_settings_file(OS_PACKAGES_UPGRADE_ERROR)

        # Log like an upgrade so the upgrade page can show upgrade_log_latest.txt while it runs
        log_folder = "/home/admin/upgrade_logs"
        os.system("mkdir -p {}".format(log_folder))
        ret = subprocess.call(["/bin/bash", "-o", "pipefail", "-c",
                               "/usr/bin/mynode_upgrade_os_packages.sh 2>&1 | tee {0}/upgrade_log_latest.txt > {1}".format(log_folder, OS_PACKAGES_UPGRADE_LOG)])
        os.system("chown -R admin:admin {}".format(log_folder))

        if ret != 0:
            # Don't reboot, so Settings can show the error. The next run finishes any interrupted
            # package installs (dpkg --configure -a).
            log_message("OS package upgrade failed (exit {})".format(ret))
            create_settings_file(OS_PACKAGES_UPGRADE_ERROR)
            delete_file("/run/mynode/upgrade_started")
            delete_file("/run/mynode/mark_reboot___upgrade_os_packages")
            return

        # Sync
        os.system("sync")
        time.sleep(1)

        # Reboot so running services pick up the updated packages
        reboot_device()

def upgrade_device_beta():
    run_manual_upgrade(["beta"])

def did_upgrade_fail():
    return os.path.isfile("/mnt/hdd/mynode/settings/upgrade_error")

def did_os_packages_upgrade_fail():
    return settings_file_exists(OS_PACKAGES_UPGRADE_ERROR) and not is_upgrade_running()

# Written by apt_get_update (mynode_functions.sh) when "apt-get update" failed during an upgrade
APT_UPDATE_ERROR_FILE = "/mnt/hdd/mynode/settings/apt_update_error"

def get_apt_update_error():
    # Returns None, or {"time": "YYYY-MM-DD HH:MM", "errors": "<apt's error lines>"}
    try:
        mtime = os.path.getmtime(APT_UPDATE_ERROR_FILE)
        with open(APT_UPDATE_ERROR_FILE, "r") as f:
            errors = f.read().strip()
    except Exception:
        return None
    # A later update without errors (like the daily one for automatic security updates) fixed it
    last_update = get_apt_last_update_time()
    if last_update is not None and last_update > mtime:
        return None
    return {"time": time.strftime("%Y-%m-%d %H:%M", time.localtime(mtime)), "errors": errors}

# Touched by apt.systemd.daily (apt-daily.service) after its "apt-get update" runs without errors.
# A manual or MyNode upgrade "apt-get update" doesn't touch it, but apt_get_update removes
# APT_UPDATE_ERROR_FILE itself after a clean update.
APT_UPDATE_SUCCESS_STAMP = "/var/lib/apt/periodic/update-stamp"
# Touched by apt.systemd.daily after unattended-upgrade runs without failing
UNATTENDED_UPGRADES_STAMP = "/var/lib/apt/periodic/unattended-upgrades-stamp"
UNATTENDED_UPGRADES_LOG = "/var/log/unattended-upgrades/unattended-upgrades.log"

def get_file_mtime(path):
    try:
        return os.path.getmtime(path)
    except Exception:
        return None

def get_apt_last_update_time():
    return get_file_mtime(APT_UPDATE_SUCCESS_STAMP)

def get_unattended_upgrades_last_run_time():
    return get_file_mtime(UNATTENDED_UPGRADES_STAMP)

def get_unattended_upgrades_last_run_errors():
    # ERROR lines from the most recent run in the unattended-upgrades log, or [] if none
    try:
        with open(UNATTENDED_UPGRADES_LOG, "r") as f:
            lines = f.read().splitlines()
    except Exception:
        return []
    for i in range(len(lines) - 1, -1, -1):
        if "Starting unattended upgrades script" in lines[i]:
            lines = lines[i:]
            break
    return [l for l in lines if " ERROR " in l]

def split_kernel_release(release):
    # "6.1.0-16-amd64" -> ((6, 1, 0, 16), "-amd64") and "6.6.51+rpt-rpi-v8" -> ((6, 6, 51), "+rpt-rpi-v8")
    match = re.match(r"^(\d+(?:[.\-]\d+)*)(.*)$", release)
    if not match:
        return None, None
    return tuple(int(p) for p in re.split(r"[.\-]", match.group(1))), match.group(2)

def get_newer_installed_kernel(running_release=None, modules_dir="/lib/modules"):
    # Release of the newest installed kernel of the running kernel's flavor, if it is newer than the
    # running one (the device needs a reboot to use it). Otherwise None.
    if running_release is None:
        running_release = os.uname().release
    running_version, flavor = split_kernel_release(running_release)
    if running_version is None:
        return None
    newest = None
    newest_version = running_version
    try:
        releases = os.listdir(modules_dir)
    except Exception:
        return None
    for release in releases:
        # A removed kernel can leave an empty folder behind
        if not os.path.isdir(os.path.join(modules_dir, release, "kernel")):
            continue
        version, release_flavor = split_kernel_release(release)
        if version is not None and release_flavor == flavor and version > newest_version:
            newest = release
            newest_version = version
    return newest

def is_reboot_required():
    # Debian packages (like kernels, via unattended-upgrades' hook) request a reboot with this file
    return os.path.isfile("/run/reboot-required") or get_newer_installed_kernel() is not None

def get_os_packages_upgrade_log_tail(lines=40):
    log = to_string(get_file_contents(OS_PACKAGES_UPGRADE_LOG))
    if log == "ERROR":
        return ""
    return cleanup_log("\n".join(log.splitlines()[-lines:]))

def cleanup_log(log):
    log = re.sub("(product_key|PRODUCT_KEY)=[0-9A-Z]+", "product_key=************", log)
    return log

# Contents of a file in the upgrade log folder, or None if there is no such file
def get_upgrade_log(filename):
    folder = "/home/admin/upgrade_logs/"
    if not os.path.isdir(folder) or filename not in os.listdir(folder):
        return None
    path = os.path.join(folder, filename)
    if not os.path.isfile(path):
        return None
    return cleanup_log( to_string( get_file_contents(path) ) )

def get_recent_upgrade_log():
    log =  to_string( get_file_contents("/home/admin/upgrade_logs/upgrade_log_latest.txt") )
    return cleanup_log(log)

def get_all_upgrade_logs():
    log_list = []
    folder = "/home/admin/upgrade_logs/"
    log_id = 0

    try:
        # Add latest upgrade log
        if os.path.isfile( os.path.join(folder, "upgrade_log_latest.txt") ):
            log = {}
            log["id"] = log_id
            log["name"] = "Latest Upgrade"
            log["filename"] = "upgrade_log_latest.txt"
            modTimeSeconds = os.path.getmtime( os.path.join(folder, "upgrade_log_latest.txt") )
            log["date"] = time.strftime('%Y-%m-%d', time.localtime(modTimeSeconds))
            log["log"] = get_recent_upgrade_log()
            log_list.append( log )
            log_id += 1

        # Add file logs
        if os.path.isdir(folder):
            for f in os.listdir(folder):
                fullpath = os.path.join(folder, f)
                if os.path.isfile( fullpath ):
                    log = {}
                    log["id"] = log_id
                    log["name"] = f
                    log["filename"] = f
                    modTimeSeconds = os.path.getmtime(fullpath)
                    log["date"] = time.strftime('%Y-%m-%d', time.localtime(modTimeSeconds))
                    log["log"] = cleanup_log( to_string( get_file_contents(fullpath) ) )
                    log_list.append( log )
                    log_id += 1
    except Exception as e:
        pass

    return log_list

def has_checkin_error():
    return os.path.isfile("/run/mynode/check_in_error")


#==================================
# Reseller Info
#==================================
def is_device_from_reseller():
    return os.path.isfile("/opt/mynode/custom/reseller")


#==================================
# Device Info
#==================================
def get_system_uptime():
    uptime = to_string(subprocess.check_output('awk \'{print int($1/86400)" days "int($1%86400/3600)" hour(s) "int(($1%3600)/60)" minute(s)"}\' /proc/uptime', shell=True))
    uptime = uptime.strip()
    return uptime

def get_system_uptime_in_seconds():
    uptime = to_string(subprocess.check_output('awk \'{print $1}\' /proc/uptime', shell=True))
    uptime = int(float(uptime.strip()))
    return uptime

def get_system_time_in_ms():
    return int(round(time.time() * 1000))

def get_system_date():
    date = to_string(subprocess.check_output('date', shell=True))
    date = date.strip()
    return date

def get_device_serial():
    global cached_data
    if "serial" in cached_data:
        return cached_data["serial"]

    serial = to_string(subprocess.check_output("mynode-get-device-serial", shell=True))
    serial = serial.strip()

    cached_data["serial"] = serial
    return serial

def get_device_type():
    global cached_data
    if "device_type" in cached_data:
        return cached_data["device_type"]
    
    device = to_string(subprocess.check_output("mynode-get-device-type", shell=True).strip())
    cached_data["device_type"] = device
    return device

def get_device_arch():
    global cached_data
    if "device_arch" in cached_data:
        return cached_data["device_arch"]

    arch = to_string(subprocess.check_output("uname -m", shell=True).decode("utf-8").strip())
    cached_data["device_arch"] = arch
    return arch

# Bit width of each architecture "uname -m" may report
DEVICE_ARCH_BITS = {
    "armv6l": 32,
    "armv7l": 32,
    "armv8l": 32,   # 64-bit CPU running a 32-bit userland
    "i386": 32,
    "i686": 32,
    "aarch64": 64,
    "arm64": 64,
    "x86_64": 64,
    "amd64": 64,
    "riscv64": 64,
}

def get_device_bits():
    # Returns 32 or 64, or None if the architecture isn't recognized
    return DEVICE_ARCH_BITS.get(get_device_arch(), None)

def get_debian_codename():
    global cached_data
    if "debian_codename" in cached_data:
        return cached_data["debian_codename"]

    debian_codename = to_string(subprocess.check_output("lsb_release -c -s", shell=True).decode("utf-8").strip())
    cached_data["debian_codename"] = debian_codename
    return debian_codename

def get_debian_version():
    global cached_data
    if "debian_version" in cached_data:
        return cached_data["debian_version"]

    debian_version = int(to_string(subprocess.check_output("lsb_release -r -s", shell=True).decode("utf-8").strip()))
    cached_data["debian_version"] = debian_version
    return debian_version

def parse_kernel_version(release, version):
    # Debian kernels have an ABI name for a release (6.1.0-54-amd64), so the real version is in the
    # build string (#1 SMP PREEMPT_DYNAMIC Debian 6.1.190-1). Raspberry Pi adds an epoch (1:6.12.109-1+rpt1).
    match = re.search(r"Debian (?:\d+:)?(\d+)\.(\d+)\.(\d+)", version)
    if not match:
        match = re.match(r"(\d+)\.(\d+)(?:\.(\d+))?", release)
    if not match:
        return None
    return tuple(int(part or 0) for part in match.groups())

def get_kernel_version():
    global cached_data
    if "kernel_version" in cached_data:
        return cached_data["kernel_version"]

    uname = os.uname()
    kernel_version = parse_kernel_version(uname.release, uname.version)
    cached_data["kernel_version"] = kernel_version
    return kernel_version

def get_tor_version():
    global cached_data
    if "tor_version" in cached_data:
        return cached_data["tor_version"]

    tor_version = to_string(subprocess.check_output("tor --version | head -n 1", shell=True).decode("utf-8").strip())
    tor_version = tor_version.replace("Tor version ", "")
    tor_version = tor_version.strip(".")
    cached_data["tor_version"] = tor_version
    return tor_version

def get_node_version():
    # Returns "" if NodeJS is not installed
    global cached_data
    if "node_version" in cached_data:
        return cached_data["node_version"]

    try:
        node_version = to_string(subprocess.check_output("node --version", shell=True, stderr=subprocess.DEVNULL).decode("utf-8").strip())
        node_version = node_version.lstrip("v")
    except Exception:
        node_version = ""
    cached_data["node_version"] = node_version
    return node_version

def get_device_ram():
    global cached_data
    if "ram" in cached_data:
        return cached_data["ram"]

    ram = to_string(subprocess.check_output("free --giga | grep Mem | awk '{print $2}'", shell=True).strip())
    cached_data["ram"] = ram
    return ram

def get_device_temp():
    if is_cached("device_temp", 60):
        return get_cached_data("device_temp")

    device_temp = "..."
    try:
        results = to_string(subprocess.check_output("cat /sys/class/thermal/thermal_zone0/temp", shell=True))
        temp = int(results) / 1000
        device_temp = "{:.1f}".format(temp)
        update_cached_data("device_temp", device_temp)
    except:
        return device_temp
    return device_temp

def get_ram_usage():
    if is_cached("ram_usage", 120):
        return get_cached_data("ram_usage")

    ram_usage = "..."
    try:
        ram_info = psutil.virtual_memory()
        ram_usage = "{:.1f}%".format(ram_info.percent)
    except:
        return ram_usage
    return ram_usage
    
def get_swap_usage():
    if is_cached("swap_usage", 120):
        return get_cached_data("swap_usage")

    swap_usage = "..."
    try:
        swap_info = psutil.swap_memory()
        swap_usage = "{:.1f}%".format(swap_info.percent)
    except:
        return swap_usage
    return swap_usage

def get_memory_info():
    # Sizes in bytes. "used" leaves out the file cache, which Linux gives back when it is needed.
    ram = psutil.virtual_memory()
    swap = psutil.swap_memory()
    return {"total": ram.total, "used": ram.used, "cache": ram.buffers + ram.cached,
            "available": ram.available, "percent": ram.percent,
            "swap_total": swap.total, "swap_used": swap.used, "swap_percent": swap.percent}

# Swapping and I/O wait over the last few minutes. The device info thread adds a sample each minute.
MEMORY_PRESSURE_WINDOW_SECONDS = 600
memory_pressure_samples = []

def add_memory_pressure_sample():
    global memory_pressure_samples
    pages = {}
    with open("/proc/vmstat") as f:
        for line in f:
            name, value = line.split()
            if name in ("pswpin", "pswpout"):
                pages[name] = int(value)
    cpu = psutil.cpu_times()
    # The guest times are already counted in user and nice
    cpu_total = sum(cpu) - getattr(cpu, "guest", 0) - getattr(cpu, "guest_nice", 0)
    now = time.time()
    sample = (now, pages.get("pswpin", 0), pages.get("pswpout", 0), getattr(cpu, "iowait", 0), cpu_total)
    memory_pressure_samples = [s for s in memory_pressure_samples if now - s[0] <= MEMORY_PRESSURE_WINDOW_SECONDS] + [sample]

def get_memory_pressure():
    # None until there are a couple of minutes of samples
    samples = memory_pressure_samples
    if len(samples) < 2 or samples[-1][0] - samples[0][0] < 120:
        return None
    first, last = samples[0], samples[-1]
    seconds = last[0] - first[0]
    page_size = os.sysconf("SC_PAGE_SIZE")
    cpu_seconds = last[4] - first[4]
    return {"minutes": int(round(seconds / 60)),
            "swap_in_mb_per_s": (last[1] - first[1]) * page_size / 1e6 / seconds,
            "swap_out_mb_per_s": (last[2] - first[2]) * page_size / 1e6 / seconds,
            "iowait_percent": 100.0 * (last[3] - first[3]) / cpu_seconds if cpu_seconds > 0 else 0.0}

def get_local_ip():
    local_ip = "unknown"
    try:
        local_ip = to_string(subprocess.check_output('/usr/bin/get_local_ip.py', shell=True).strip())
    except:
        local_ip = "error"

    return local_ip

def get_local_ip_subnet_conflict():
    ip = get_local_ip()
    if ip.startswith("172."):
        return True
    return False

def get_device_changelog():
    changelog = ""
    try:
        changelog = to_string(subprocess.check_output(["cat", "/usr/share/mynode/changelog"]))
    except:
        changelog = "ERROR"
    return changelog

def is_default_password_hash(password_hash):
    # True if a crypt(3) hash from /etc/shadow is a hash of the default password
    import crypt
    try:
        return crypt.crypt(DEFAULT_PASSWORD, password_hash) == password_hash
    except Exception:
        return False

# crypt is slow by design, so only check again when the admin password hash changes
default_password_check = {"hash": None, "is_default": False}
def is_admin_password_default():
    # True or False, or None if /etc/shadow cannot be read
    import spwd
    try:
        password_hash = spwd.getspnam("admin").sp_pwdp
    except Exception:
        return None
    if password_hash != default_password_check["hash"]:
        default_password_check["is_default"] = is_default_password_hash(password_hash)
        default_password_check["hash"] = password_hash
    return default_password_check["is_default"]

def has_changed_password():
    return is_admin_password_default() == False

def is_using_default_password():
    # Only report the default password if we can actually confirm it, so users
    # are never locked out of their device
    return is_admin_password_default() == True

def generate_app_password():
    # Letters and digits only, so the password copies with a double-click.
    # Must match generate_app_password() in mynode_functions.sh.
    alphabet = string.ascii_letters + string.digits
    return "".join(secrets.choice(alphabet) for i in range(24))

def is_password_complex_enough(password):
    # Returns (True, "") if the password meets the minimum requirements,
    # otherwise (False, "reason the password was rejected")
    if password == None or password == "":
        return (False, "Password cannot be empty")
    if len(password) < PASSWORD_MIN_LENGTH:
        return (False, "Password must be at least {} characters long".format(PASSWORD_MIN_LENGTH))
    if len(password.encode("utf-8")) > PASSWORD_MAX_LENGTH:
        return (False, "Password must be at most {} characters long".format(PASSWORD_MAX_LENGTH))

    has_capital = any(c.isupper() for c in password)
    has_number = any(c.isdigit() for c in password)
    has_special = any((not c.isalnum()) for c in password)

    if sum([has_capital, has_number, has_special]) < 2:
        return (False, "Password must contain at least two of the following: a capital letter, a number, or a special character")

    return (True, "")

def set_admin_password(password):
    # Returns True if the admin password (web UI and SSH) was changed
    result = subprocess.run(["/usr/bin/mynode_chpasswd.sh"], input=password + "\n", universal_newlines=True,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    if result.returncode != 0:
        log_message("Error changing admin password ({}): {}".format(result.returncode, result.stdout.strip()))
        return False
    return True

def hide_password_warning():
    if os.path.isfile("/mnt/hdd/mynode/settings/hide_password_warning"):
        return True
    return False

def is_mount_read_only(mnt):
    with open('/proc/mounts') as f:
        for line in f:
            device, mount_point, filesystem, flags, __, __ = line.split()
            flags = flags.split(',')
            if mount_point == mnt:
                return 'ro' in flags
    return False

def set_swap_size(size):
    size_mb = int(size) * 1024
    os.system("sed -i 's|CONF_SWAPSIZE=.*|CONF_SWAPSIZE={}|' /etc/dphys-swapfile".format(size_mb))
    return set_file_contents("/mnt/hdd/mynode/settings/swap_size", size)

def get_swap_size():
    return to_string( get_file_contents("/mnt/hdd/mynode/settings/swap_size") )

#==================================
# MyNode Status
#==================================
STATE_DRIVE_MISSING =         "drive_missing"
STATE_DRIVE_CONFIRM_FORMAT =  "drive_format_confirm"
STATE_DRIVE_FORMATTING =      "drive_formatting"
STATE_DRIVE_MOUNTED =         "drive_mounted"
STATE_DRIVE_CLONE =           "drive_clone"
STATE_DRIVE_FULL =            "drive_full"
STATE_DOCKER_RESET =          "docker_reset"
STATE_CHOOSE_NETWORK =        "choose_network"
STATE_STABLE =                "stable"
STATE_ROOTFS_READ_ONLY =      "rootfs_read_only"
STATE_HDD_READ_ONLY =         "hdd_read_only"
STATE_SHUTTING_DOWN =         "shutting_down"
STATE_UPGRADING =             "upgrading"
STATE_MEMORY_TEST =           "memory_test"
STATE_UNKNOWN =               "unknown"

def get_mynode_status():
    try:
        status_file = "/run/mynode/.mynode_status"
        status = STATE_UNKNOWN

        # Get status
        if (os.path.isfile(status_file)):
            try:
                with open(status_file, "r") as f:
                    status = f.read().strip()
            except:
                status = STATE_DRIVE_MISSING
        else:
            status = STATE_DRIVE_MISSING

        # If its been a while, check for error conditions
        uptime_in_sec = get_system_uptime_in_seconds()
        if uptime_in_sec > 120:
            # Check for read-only sd card
            if is_mount_read_only("/"):
                return STATE_ROOTFS_READ_ONLY
            # Check for read-only drive (unless cloning - it purposefully mounts read only)
            if is_mount_read_only("/mnt/hdd") and status != STATE_DRIVE_CLONE:
                return STATE_HDD_READ_ONLY
    except:
        status = STATE_UNKNOWN
    return status

#==================================
# MyNode Clone Tool
#==================================
CLONE_STATE_DETECTING       = "detecting"
CLONE_STATE_ERROR           = "error"
CLONE_STATE_NEED_CONFIRM    = "need_confirm"
CLONE_STATE_IN_PROGRESS     = "in_progress"
CLONE_STATE_COMPLETE        = "complete"

def get_clone_state():
    return to_string( get_file_contents("/run/mynode/.clone_state") )

def get_clone_error():
    return to_string( get_file_contents("/run/mynode/.clone_error") )

def get_clone_progress():
    return to_string( get_file_contents("/run/mynode/.clone_progress") )

def get_clone_source_drive():
    return to_string( get_file_contents("/run/mynode/.clone_source") )

def get_clone_target_drive():
    return to_string( get_file_contents("/run/mynode/.clone_target") )

def get_clone_target_drive_has_mynode():
    return os.path.isfile("/run/mynode/.clone_target_drive_has_mynode")

def get_drive_info(drive):
    data = {}
    data["name"] = "NOT_FOUND"
    if drive == None:
        return data
    # The name is turned into a path under /dev, so only allow a plain device name
    drive = to_string(drive).strip()
    if not is_safe_name(drive):
        log_message("Refusing to look up drive info for name: {}".format(drive))
        return data
    try:
        lsblk_output = to_string(subprocess.check_output(["lsblk", "-io", "KNAME,TYPE,SIZE,MODEL,VENDOR", "/dev/" + drive]))
        disk_lines = [line for line in lsblk_output.split("\n") if "disk" in line]
        parts = " ".join(disk_lines).split()
        data["name"] = parts[0]
        data["size"] = parts[2]
        data["model"] = parts[3]
        data["vendor"] = parts[4]
    except:
        pass
    return data


#==================================
# UI Functions
#==================================
def init_ui_setting_defaults(ui_settings):
    if "darkmode" not in ui_settings:
        ui_settings["darkmode"] = False
    if "price_ticker" not in ui_settings:
        ui_settings["price_ticker"] = False
    if "pinned_bitcoin_details" not in ui_settings:
        ui_settings["pinned_bitcoin_details"] = False
    if "pinned_lightning_details" not in ui_settings:
        ui_settings["pinned_lightning_details"] = False
    if "background" not in ui_settings:
        ui_settings["background"] = "none"
    return ui_settings

def read_ui_settings():
    global ui_settings
    if ui_settings != None:
        return ui_settings
    
    ui_hdd_file = '/mnt/hdd/mynode/settings/ui.json'
    ui_mynode_file = '/home/bitcoin/.mynode/ui.json'

    # read ui.json from HDD
    try:
        if os.path.isfile(ui_hdd_file):
            with open(ui_hdd_file, 'r') as fp:
                ui_settings = json.load(fp)
        # read ui.json from mynode
        elif os.path.isfile(ui_mynode_file):
            with open(ui_mynode_file, 'r') as fp:
                ui_settings = json.load(fp)
    except Exception as e:
        # Error reading ui settings
        pass

    # If no files were read, init variable and mark we need to write files
    need_file_write = False
    if ui_settings == None:
        ui_settings = {}
        ui_settings["background"] = "digital"
        need_file_write = True

    # Set reseller
    ui_settings["reseller"] = is_device_from_reseller()

    # Load defaults
    ui_settings = init_ui_setting_defaults(ui_settings)

    if need_file_write:
        write_ui_settings(ui_settings)

    return ui_settings

def write_ui_settings(ui_settings_new):
    global ui_settings
    ui_settings = ui_settings_new

    ui_hdd_file = '/mnt/hdd/mynode/settings/ui.json'
    ui_mynode_file = '/home/bitcoin/.mynode/ui.json'
    try:
        with open(ui_hdd_file, 'w') as fp:
            json.dump(ui_settings, fp)

        with open(ui_mynode_file, 'w') as fp:
            json.dump(ui_settings, fp)
    except:
        pass

def get_ui_setting(name):
    ui_settings = read_ui_settings()
    return ui_settings[name]

def set_ui_setting(name, value):
    ui_settings = read_ui_settings()
    ui_settings[name] = value
    write_ui_settings(ui_settings)

def toggle_ui_setting(name):
    set_ui_setting(name, not get_ui_setting(name))


# def get_background_choices():
#     choices = []
#     choices.append("none")
#     for filename in os.listdir("/var/www/mynode/static/images/backgrounds/"):
#         if filename.endswith(".png") or filename.endswith(".jpg"):
#             name = filename.replace(".png","").replace(".jpg","")
#             choices.append(name)
#     return choices

def is_https_forced():
    return settings_file_exists("https_forced")

# Regen cert
def regen_https_cert():
    # Issues a new certificate from the existing CA, so devices that trust the CA keep trusting it
    os.system("rm -rf /home/bitcoin/.mynode/https/mynode.local* /home/bitcoin/.mynode/https/myNode.local*")
    os.system("rm -rf /mnt/hdd/mynode/settings/https/mynode.local* /mnt/hdd/mynode/settings/https/myNode.local*")
    os.system("/usr/bin/mynode_gen_cert.sh https")
    os.system("sync")
    os.system("systemctl restart nginx")

# Name and SHA-256 fingerprint of the CA users install, or None until the drive is set up and the
# CA exists. The name has a random suffix, so users can tell apart the CAs of several devices.
def get_https_ca_info():
    ca_file = "/mnt/hdd/mynode/https_ca/mynode_ca.crt"
    if not os.path.isfile(ca_file):
        return None
    try:
        output = subprocess.check_output(["openssl", "x509", "-in", ca_file, "-noout", "-subject", "-fingerprint", "-sha256"]).decode("utf8")
    except Exception:
        return None
    name = re.search(r"CN\s*=\s*([^,\n]+)", output)
    fingerprint = re.search(r"Fingerprint=([0-9A-Fa-f:]+)", output)
    if not name or not fingerprint:
        return None
    return {"name": name.group(1).strip(), "fingerprint": fingerprint.group(1).upper()}

FLASK_SECRET_KEY_FILE = "/var/lib/mynode/flask_secret_key"
PREVIOUS_FLASK_SECRET_KEY_FILE = "/home/bitcoin/.mynode/flask_secret_key"

def read_flask_secret_key():
    try:
        with open(FLASK_SECRET_KEY_FILE, "r") as f:
            return f.read().strip()
    except Exception:
        return ""

# Written under another name and moved into place, so the key file is complete and
# private from the moment it exists
def write_flask_secret_key(key):
    tmp_file = FLASK_SECRET_KEY_FILE + ".new"
    try:
        os.makedirs(os.path.dirname(FLASK_SECRET_KEY_FILE), mode=0o755, exist_ok=True)
        if os.path.lexists(tmp_file):
            os.remove(tmp_file)
        fd = os.open(tmp_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write(key)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_file, FLASK_SECRET_KEY_FILE)
        return True
    except Exception as e:
        log_message("Unable to save {} - ({})".format(FLASK_SECRET_KEY_FILE, str(e)))
        return False

def get_flask_secret_key():
    # The key was kept here before. It is not carried over: the first start after an
    # upgrade makes a new one.
    delete_file(PREVIOUS_FLASK_SECRET_KEY_FILE)

    key = read_flask_secret_key()
    if key == "":
        return rotate_flask_secret_key()
    try:
        os.chmod(FLASK_SECRET_KEY_FILE, 0o600)
    except Exception:
        log_message("Unable to set permissions on {}".format(FLASK_SECRET_KEY_FILE))
    return key

def rotate_flask_secret_key():
    key = secrets.token_hex()
    write_flask_secret_key(key)
    return key

FLASK_SESSION_TIMEOUT_DAY_OPTIONS = [0,1,2,3,5,10,15,20,30]

def get_flask_session_timeout():
    try:
        if os.path.isfile("/home/bitcoin/.mynode/flask_session_timeout"):
            timeout = to_string( get_file_contents("/home/bitcoin/.mynode/flask_session_timeout") )
            parts = timeout.split(",")
            d = int(parts[0])
            h = int(parts[1])
            # 7 days was the old default and is no longer offered; longer times are capped
            if d == 7:
                d = 3
                set_flask_session_timeout(d, h)
            return min(d, max(FLASK_SESSION_TIMEOUT_DAY_OPTIONS)),h
        else:
            set_file_contents("/home/bitcoin/.mynode/flask_session_timeout", "3,0")
            return 3,0
    except:
        return 3,0

def set_flask_session_timeout(days, hours):
    set_file_contents("/home/bitcoin/.mynode/flask_session_timeout", "{},{}".format(days, hours))
    os.system("sync")


#==================================
# Web Server Functions
#==================================
def restart_flask():
    os.system("systemctl restart www")


#==================================
# Warning Message Functions
#==================================
def show_32_bit_warning():
    if not os.path.isfile("/run/mynode/hide_32_bit_warning"):
        if get_device_type() == "raspi4" and get_device_arch() != "aarch64":
            return True
    return False
def hide_32_bit_warning():
    touch("/run/mynode/hide_32_bit_warning")

def is_https_warning_hidden():
    return os.path.isfile("/run/mynode/hide_https_warning")
def hide_https_warning():
    touch("/run/mynode/hide_https_warning")

def show_old_debian_warning():
    if not os.path.isfile("/run/mynode/hide_old_debian_warning"):
        if get_debian_version() < 12:
            return True
    return False
def hide_old_debian_warning():
    touch("/run/mynode/hide_old_debian_warning")

def show_old_tor_warning():
    if not os.path.isfile("/run/mynode/hide_old_tor_warning"):
        if get_tor_version().startswith("0.4.8"):
            return True
    return False
def hide_old_tor_warning():
    touch("/run/mynode/hide_old_tor_warning")

# First patch level with the CVE-2026-98432 fix, for each kernel branch that received it
CVE_2026_98432_FIXED_PATCH_LEVELS = {
    (5, 10): 272,
    (5, 15): 223,
    (6, 1): 190,
    (6, 6): 159,
    (6, 12): 113,
    (6, 18): 56,
    (7, 2): 10,
}

def is_kernel_affected_by_cve_2026_98432(kernel_version):
    if kernel_version is None:
        return False
    if kernel_version < (4, 4, 0) or kernel_version >= (7, 3, 0):
        return False
    # Branches not listed went end of life without the fix
    fixed_patch_level = CVE_2026_98432_FIXED_PATCH_LEVELS.get(kernel_version[:2])
    return fixed_patch_level is None or kernel_version[2] < fixed_patch_level

def get_cve_2026_98432_fixed_kernel_version():
    kernel_version = get_kernel_version()
    if kernel_version is None or kernel_version[:2] not in CVE_2026_98432_FIXED_PATCH_LEVELS:
        return None
    return "{}.{}.{}".format(kernel_version[0], kernel_version[1], CVE_2026_98432_FIXED_PATCH_LEVELS[kernel_version[:2]])

def get_kernel_version_string():
    kernel_version = get_kernel_version()
    if kernel_version is None:
        return "unknown"
    return ".".join(str(part) for part in kernel_version)

def is_kernel_cve_mitigated_device():
    return get_device_type() in ["raspi4", "raspi5"]

def show_kernel_cve_warning():
    if not os.path.isfile("/run/mynode/hide_kernel_cve_warning"):
        return is_kernel_affected_by_cve_2026_98432(get_kernel_version())
    return False
def hide_kernel_cve_warning():
    touch("/run/mynode/hide_kernel_cve_warning")

# Created when an installed package, such as a new kernel, needs a reboot to take effect.
# It is in /run, so a reboot removes it.
def show_reboot_required_notice():
    if not os.path.isfile("/run/mynode/hide_reboot_required_notice"):
        return os.path.isfile("/var/run/reboot-required")
    return False
def hide_reboot_required_notice():
    touch("/run/mynode/hide_reboot_required_notice")

# Packages that bring in new kernels when they are upgraded. Automatic OS security updates
# don't install Raspberry Pi kernels or Debian kernels from point releases, but
# "Upgrade OS Packages" and MyNode upgrades do.
KERNEL_PACKAGES = ["raspberrypi-kernel", "linux-image-rpi-2712", "linux-image-rpi-v8",
                   "linux-image-amd64", "linux-image-arm64"]

# Runs in a background thread: apt-cache can take several seconds when it has to rebuild
# its cache after packages change
def update_kernel_update_cache():
    global cached_data
    # The package lists and installed packages decide the answer, so only check again
    # after one of them changes
    try:
        key = (os.path.getmtime("/var/lib/apt/lists"), os.path.getmtime("/var/lib/dpkg/status"))
    except OSError:
        return
    if cached_data.get("kernel_update_key") == key:
        return

    update_version = None
    update_from_security = False
    try:
        output = to_string(subprocess.check_output(["apt-cache", "policy"] + KERNEL_PACKAGES,
                                                   stderr=subprocess.DEVNULL, timeout=60))
    except Exception as e:
        log_message("Unable to check for kernel updates: {}".format(str(e)))
        return
    # For each package, apt-cache policy prints:
    #   linux-image-amd64:
    #     Installed: 6.1.192-2
    #     Candidate: 6.1.192-3
    #     Version table:
    #        6.1.192-3 500
    #           500 http://security.debian.org/debian-security bookworm-security/main amd64 Packages
    #    *** 6.1.192-2 100
    #           100 /var/lib/dpkg/status
    installed = None
    pending = None
    in_pending_version = False
    for line in output.splitlines():
        text = line.strip()
        version_line = re.match(r"^ (?:\*\*\*| {3}) (\S+) -?\d+$", line)
        source_line = re.match(r"^ {8}-?\d+ \S+ (\S+)", line)
        if not line.startswith(" ") and line.endswith(":"):
            installed = None
            pending = None
            in_pending_version = False
        elif text.startswith("Installed:"):
            installed = text.split(":", 1)[1].strip()
        elif text.startswith("Candidate:"):
            candidate = text.split(":", 1)[1].strip()
            if installed not in [None, "(none)"] and candidate not in ["(none)", installed]:
                update_version = candidate
                update_from_security = False
                pending = candidate
        elif version_line:
            in_pending_version = pending is not None and version_line.group(1) == pending
        elif source_line and in_pending_version:
            if source_line.group(1).split("/")[0].endswith("-security"):
                update_from_security = True

    cached_data["kernel_update_key"] = key
    cached_data["kernel_update_version"] = update_version
    cached_data["kernel_update_from_security"] = update_from_security

# Returns the version of a newer kernel package that can be installed, or None
def get_kernel_update_version():
    return cached_data.get("kernel_update_version")

# The kernel update version without its epoch or build suffix (1:6.12.47-1+rpt1~bookworm -> 6.12.47-1)
def get_kernel_update_version_string():
    update_version = get_kernel_update_version()
    if update_version is None:
        return None
    return re.split(r"[+~]", update_version.split(":", 1)[-1])[0]

def is_unattended_upgrades_enabled():
    # Buster's repos are archived, so mynode_unattended_upgrades.sh leaves them off there
    return get_debian_codename() != "buster" and not settings_file_exists("unattended_upgrades_disabled")

# Dismissing the notice hides it until a different kernel version is available
def show_kernel_update_notice():
    update_version = get_kernel_update_version()
    if update_version is None:
        return False
    # Automatic security updates install kernels from the Debian security archive on their own,
    # and the reboot notice follows
    if cached_data.get("kernel_update_from_security") and is_unattended_upgrades_enabled():
        return False
    if os.path.isfile("/run/mynode/hide_kernel_update_notice"):
        return to_string(get_file_contents("/run/mynode/hide_kernel_update_notice")) != update_version
    return True
def hide_kernel_update_notice():
    update_version = get_kernel_update_version()
    if update_version is not None:
        set_file_contents("/run/mynode/hide_kernel_update_notice", update_version)

# Oldest NodeJS release accepted for each maintained major version. Majors that are not
# listed and are older than the newest listed major are no longer maintained.
NODE_MIN_VERSIONS = {
    22: (22, 23, 4),
    24: (24, 22, 1),
    26: (26, 12, 1),
}

def get_node_version_warning():
    # Returns None, "upgrade" (a MyNode upgrade installs a newer NodeJS) or "reflash"
    # (MyNode keeps 32-bit and Debian 10 devices on NodeJS 18)
    version = get_node_version()
    try:
        parts = tuple(int(p) for p in version.split("."))
    except ValueError:
        return None
    major = parts[0]
    if major in NODE_MIN_VERSIONS:
        if parts >= NODE_MIN_VERSIONS[major]:
            return None
    elif major > max(NODE_MIN_VERSIONS):
        return None

    if get_device_bits() == 32 or get_debian_version() < 11:
        return "reflash"
    return "upgrade"


#==================================
# Product Key Functions
#==================================
def set_skipped_product_key():
    touch("/home/bitcoin/.mynode/.product_key_skipped")
    touch("/mnt/hdd/mynode/settings/.product_key_skipped")
def unset_skipped_product_key():
    delete_file("/home/bitcoin/.mynode/.product_key_skipped")
    delete_file("/mnt/hdd/mynode/settings/.product_key_skipped")
def skipped_product_key():
    return os.path.isfile("/home/bitcoin/.mynode/.product_key_skipped") or \
           os.path.isfile("/mnt/hdd/mynode/settings/.product_key_skipped")
def is_community_edition():
    return skipped_product_key()

def delete_product_key():
    delete_file("/home/bitcoin/.mynode/.product_key")
    delete_file("/mnt/hdd/mynode/settings/.product_key")
def has_product_key():
    return os.path.isfile("/home/bitcoin/.mynode/.product_key")
def get_product_key():
    product_key = "no_product_key"
    if skipped_product_key():
        return "community_edition"

    if not has_product_key():
        return "product_key_missing"

    try:
        with open("/home/bitcoin/.mynode/.product_key", "r") as f:
            product_key = f.read().strip()
    except:
        product_key = "product_key_error"
    return product_key
def is_valid_product_key():
    return not os.path.isfile("/home/bitcoin/.mynode/.product_key_error")
def save_product_key(product_key):
    pk = product_key.strip().replace("-","")
    if not is_safe_name(pk):
        return False
    set_private_file_contents("/home/bitcoin/.mynode/.product_key", pk + "\n")
    set_private_file_contents("/mnt/hdd/mynode/settings/.product_key", pk + "\n")
    return True
def mark_product_key_error():
    os.system("echo '{}' > /home/bitcoin/.mynode/.product_key_error".format("ERROR"))
def delete_product_key_error():
    os.system("rm -rf /home/bitcoin/.mynode/.product_key_error")
    os.system("rm -rf /mnt/hdd/mynode/settings/.product_key_error")

def recheck_product_key():
    delete_product_key_error()
    restart_check_in()

#==================================
# Check In Functions
#==================================
def restart_check_in():
    os.system("systemctl restart check_in")

def get_check_in_data():
    data = []
    try:
        with open("/run/mynode/check_in_response.json", "r") as f:
            data = json.load(f)
    except Exception as e:
        data = None
    return data

def dismiss_expiration_warning():
    touch("/run/mynode/dismiss_expiration_warning")

def is_expiration_warning_dismissed():
    return os.path.isfile("/run/mynode/dismiss_expiration_warning")

# Generic dismiss-by-id mechanism for server-pushed check-in notifications
# (see get_active_notifications() in mynode.py). Keyed by id+version so the
# server can force a notification to reappear by bumping its version.
NOTIFICATION_ID_REGEX = re.compile(r"^[a-zA-Z0-9_-]+$")

def dismiss_notification(notification_id, version):
    if not NOTIFICATION_ID_REGEX.match(str(notification_id)) or not str(version).isdigit():
        return
    touch("/run/mynode/dismiss_notification_{}_v{}".format(notification_id, version))

def is_notification_dismissed(notification_id, version):
    if not NOTIFICATION_ID_REGEX.match(str(notification_id)) or not str(version).isdigit():
        return True
    return os.path.isfile("/run/mynode/dismiss_notification_{}_v{}".format(notification_id, version))

def is_support_near_expiration():
    data = get_check_in_data()
    if data != None and "support" in data:
        support = data["support"]
        if "days_remaining" in support:
            days_remaining = int(support["days_remaining"])
            if days_remaining >= -60 and days_remaining <= 45:
                return True
    return False

def is_premium_plus_near_expiration():
    data = get_check_in_data()
    if data != None and "premium_plus" in data:
        premium_plus = data["premium_plus"]
        if "days_remaining" in premium_plus:
            days_remaining = int(premium_plus["days_remaining"])
            if days_remaining >= -60 and days_remaining <= 45:
                return True
    return False

#==================================
# Homepage Refresh Functions
#==================================
# ID that tells open home pages they need a full page reload. Each page renders
# the current ID and its ajax updates ask if it changed, so every open client reloads.
HOMEPAGE_REFRESH_ID_FILE = "/run/mynode/homepage_refresh_id"

def get_homepage_refresh_id():
    try:
        with open(HOMEPAGE_REFRESH_ID_FILE, "r") as f:
            return int(f.read().strip())
    except:
        return 0

def trigger_homepage_refresh():
    # Read the ID first - opening the file for writing truncates it
    next_refresh_id = get_homepage_refresh_id() + 1
    try:
        with open(HOMEPAGE_REFRESH_ID_FILE, "w") as f:
            f.write(str( next_refresh_id ))
    except Exception as e:
        log_message("trigger_homepage_refresh exception: {}".format(str(e)))

#==================================
# Premium+ Token Functions
#==================================
def delete_premium_plus_token():
    delete_file("/home/bitcoin/.mynode/.premium_plus_token")
    delete_file("/mnt/hdd/mynode/settings/.premium_plus_token")
def has_premium_plus_token():
    return os.path.isfile("/home/bitcoin/.mynode/.premium_plus_token") or \
           os.path.isfile("/mnt/hdd/mynode/settings/.premium_plus_token")
def get_premium_plus_token():
    token = "error_1"
    if not has_premium_plus_token():
        return ""

    try:
        if os.path.isfile("/home/bitcoin/.mynode/.premium_plus_token"):
            with open("/home/bitcoin/.mynode/.premium_plus_token", "r") as f:
                token = f.read().strip()
        elif os.path.isfile("/mnt/hdd/mynode/settings/.premium_plus_token"):
            with open("/mnt/hdd/mynode/settings/.premium_plus_token", "r") as f:
                token = f.read().strip()

                # Re-save to SD card since it was missing
                set_private_file_contents("/home/bitcoin/.mynode/.premium_plus_token", token)
    except:
        token = "error_2"
    return token
def reset_premium_plus_token_status():
    delete_file("/home/bitcoin/.mynode/.premium_plus_token_status")
def set_premium_plus_token_status(msg):
    set_file_contents("/home/bitcoin/.mynode/.premium_plus_token_status", str(msg))
def get_premium_plus_token_status():
    status = "UNKNOWN"
    if not has_premium_plus_token():
        return "No Token Set"
    if not os.path.isfile("/home/bitcoin/.mynode/.premium_plus_token_status"):
        return "Updating..."
    try:
        with open("/home/bitcoin/.mynode/.premium_plus_token_status", "r") as f:
            status = f.read().strip()
    except:
        status = "STATUS_ERROR_2"
    return status
def is_premium_plus_active():
    return get_premium_plus_is_connected()
def get_premium_plus_is_connected():
    status = get_premium_plus_token_status()
    if status == "OK":
        return True
    return False
def update_premium_plus_last_sync_time():
    t = int(round(time.time()))
    os.system("echo '{}' > /home/bitcoin/.mynode/.premium_plus_last_sync".format(t))
def get_premium_plus_last_sync():
    try:
        now = int(round(time.time()))
        last = int(get_file_contents("/home/bitcoin/.mynode/.premium_plus_last_sync"))
        diff_min = int((now - last) / 60)
        if diff_min == 0:
            return "Now"
        else:
            return "{} minutes(s) ago".format(diff_min)
    except Exception as e:
        return "Unknown"
def save_premium_plus_token(token):
    set_private_file_contents("/home/bitcoin/.mynode/.premium_plus_token", token)
    set_private_file_contents("/mnt/hdd/mynode/settings/.premium_plus_token", token)

def get_premium_plus_response_data():
    data = []
    try:
        with open("/run/mynode/premium_plus_response.json", "r") as f:
            data = json.load(f)
    except Exception as e:
        data = None
    return data

def recheck_premium_plus_token():
    reset_premium_plus_token_status()
    os.system("systemctl restart premium_plus_connect")

def get_premium_plus_setting_names():
    return ["sync_status","sync_bitcoin_and_lightning","backup_scb","watchtower"]
def get_premium_plus_settings():
    names = get_premium_plus_setting_names()
    settings = {}
    for n in names:
        settings[n] = False
    for n in names:
        settings[n] = settings_file_exists(n)
    return settings

#==================================
# Drive Repair Functions
#==================================
def is_drive_being_repaired():
    return os.path.isfile("/run/mynode/repairing_drive")
def has_fsck_error():
    return os.path.isfile("/run/mynode/fsck_error")
def clear_fsck_error():
    os.system("rm -f /run/mynode/fsck_error")
def get_fsck_results():
    try:
        with open("/run/mynode/fsck_results", "r") as f:
            return f.read()
    except:
        return "ERROR"
    return "ERROR"

def set_skip_fsck(skip):
    if skip:
        touch("/home/bitcoin/.mynode/skip_fsck")
    else:
        delete_file("/home/bitcoin/.mynode/skip_fsck")
def skip_fsck():
    return os.path.isfile("/home/bitcoin/.mynode/skip_fsck")

def request_full_fsck():
    touch("/home/bitcoin/.mynode/full_fsck")
def has_full_fsck_notice():
    return os.path.isfile("/home/bitcoin/.mynode/full_fsck_notice")
def clear_full_fsck_notice():
    delete_file("/home/bitcoin/.mynode/full_fsck_notice")
def get_full_fsck_results():
    try:
        with open("/home/bitcoin/.mynode/full_fsck_results", "r") as f:
            return f.read()
    except:
        return None
def get_full_fsck_time():
    try:
        mtime = os.path.getmtime("/home/bitcoin/.mynode/full_fsck_results")
        return time.strftime("%Y-%m-%d %H:%M", time.localtime(mtime))
    except:
        return None
def get_full_fsck_summary():
    results = get_full_fsck_results()
    if results == None:
        return {"error": False, "text": "No full drive filesystem check has been run."}
    codes = [int(c) for c in re.findall(r"^Code: (\d+)$", results, re.MULTILINE)]
    if len(codes) == 0:
        return {"error": True, "text": "No MyNode drive was found to check."}
    code = max(codes)
    if code == 0:
        return {"error": False, "text": "No errors were found."}
    if code < 4:
        return {"error": True, "text": "Errors were found and repaired."}
    if code == 8:
        return {"error": True, "text": "The drive check could not be run."}
    return {"error": True, "text": "Errors were found that could not be repaired. Back up your data and consider replacing the drive."}

#==================================
# Drive Health (SMART) Functions
#==================================
def is_smart_test_running():
    # The test script normally gives up within ~10 minutes, so an older marker was left behind
    try:
        return time.time() - os.path.getmtime("/run/mynode/smart_test_running") < 20 * 60
    except:
        return False
def start_smart_test():
    if is_smart_test_running():
        return
    delete_file("/run/mynode/smart_test_results")
    touch("/run/mynode/smart_test_running")
    os.system("/usr/bin/mynode_smart_test.sh > /dev/null 2>&1 &")
def get_smart_test_seconds_remaining():
    try:
        end_time = int(get_file_contents("/run/mynode/smart_test_running"))
        return max(0, end_time - int(time.time()))
    except:
        return None
def get_smart_test_percent_remaining():
    try:
        return int(get_file_contents("/run/mynode/smart_test_remaining"))
    except:
        return None
def get_smart_test_results():
    try:
        with open("/run/mynode/smart_test_results", "r") as f:
            return f.read()
    except:
        return None
def get_smart_test_summary(results):
    if results == None:
        return None
    if results.startswith("MyNode drive not found") or results.startswith("smartmontools is not installed"):
        return {"error": True, "text": results.splitlines()[0]}
    if re.search(r"self-assessment test result: FAILED", results):
        return {"error": True, "text": "The drive reports that it is failing. Back up your data and replace the drive."}
    passed = re.search(r"self-assessment test result: PASSED", results) != None
    if results.startswith("The short self-test could not be started") or results.startswith("The drive did not finish"):
        if passed:
            return {"error": False, "text": "A self-test could not be completed on this drive, but it reports its health as PASSED."}
        return {"error": True, "text": "SMART data could not be read from this drive. Some USB adapters do not support SMART."}
    # Latest self-test log entry: "# 1  Short offline ..." (ATA) or " 0   Short ..." (NVMe)
    latest = re.search(r"^(# ?1\s+Short.*|\s*0\s+Short.*)$", results, re.MULTILINE)
    if latest == None:
        return {"error": True, "text": "The test finished, but the drive did not record a result."}
    if "Completed without error" in latest.group(1):
        return {"error": False, "text": "The drive passed the SMART short test."}
    return {"error": True, "text": "The SMART short test reported a problem. Back up your data and consider replacing the drive."}

def has_sd_rw_error():
    return os.path.isfile("/run/mynode/sd_rw_error")


#==================================
# Dmesg Device Error Functions
#==================================
def has_oom_error():
    return os.path.isfile("/run/mynode/oom_error")
def clear_oom_error():
    delete_file("/run/mynode/oom_error")
    delete_file("/run/mynode/oom_info")
def set_oom_error(oom_error):
    touch("/run/mynode/oom_error")
    set_file_contents("/run/mynode/oom_info", oom_error)
def get_oom_error_info():
    try:
        with open("/run/mynode/oom_info", "r") as f:
            return f.read()
    except:
        return "ERROR"
    return "ERROR"

def has_usb_error():
    return os.path.isfile("/run/mynode/usb_error")
def set_usb_error():
    touch("/run/mynode/usb_error")
def clear_usb_error():
    clear_cached_data("dmesg_reset_usb_count")
    clear_cached_data("dmesg_io_error_count")
    delete_file("/run/mynode/usb_error")

#==================================
# Docker Functions
#==================================
def is_installing_docker_images():
    return os.path.isfile("/run/mynode/installing_docker_images")

def get_docker_image_build_status():
    status_code = get_service_status_code("docker_images")

    if status_code != 0:
        return "Failed... Retrying Later"

    if is_installing_docker_images():
        return "Installing..."
    else:
        return "Installation Complete"

    return "Unknown"

def get_docker_image_build_status_color():
    status_code = get_service_status_code("docker_images")
    if status_code != 0:
        return "red"
    return "green"

def reset_docker():
    # Delete docker data
    touch("/home/bitcoin/reset_docker")

    # Reset marker files
    os.system("rm -f /mnt/hdd/mynode/settings/mempool_version")
    os.system("rm -f /mnt/hdd/mynode/settings/dojo_version")
    os.system("rm -f /home/bitcoin/.mynode/lnbits_version")
    # Apps outside the built-in list are installed again when they have no version
    try:
        from application_info import clear_docker_app_versions
        clear_docker_app_versions()
    except Exception as e:
        log_message("ERROR: Could not clear the versions of Docker apps - {}".format(str(e)))

    # Delete Dojo files
    os.system("rm -rf /opt/download/dojo")
    os.system("rm -rf /mnt/hdd/mynode/dojo")

    os.system("sync")
    reboot_device()

def get_docker_running_containers():
    containers = []

    # If docker not running, return empty
    if get_service_status_code("docker") != 0:
        return containers

    try:
        text = subprocess.check_output("docker ps --format '{{.Names}}'", shell=True, timeout=3).decode("utf8")
        containers = text.splitlines()
    except Exception as e:
        containers = [str(e)]
    return containers


#==================================
# Allowed Host Names
#==================================
# The web interface and apps behind nginx answer to IP addresses, .onion names, the names below, and
# names the user adds in Settings (one per line in ALLOWED_HOSTS_FILE).
ALLOWED_HOSTS_FILE = "/mnt/hdd/mynode/settings/allowed_hosts"
LOCAL_HOST_SUFFIXES = ["", ".local", ".lan", ".home", ".home.arpa", ".localdomain", ".internal"]
HOSTNAME_REGEX = re.compile(r"^(?=.{1,253}\Z)[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?(\.[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?)*\Z")

def is_ip_address(value):
    import ipaddress
    try:
        ipaddress.ip_address(value)
        return True
    except ValueError:
        return False

def normalize_hostname(name):
    if name == None:
        return ""
    return name.strip().lower().rstrip(".")

def is_valid_hostname(name):
    return HOSTNAME_REGEX.match(name) != None

def get_builtin_hostnames():
    import socket
    names = ["localhost"]
    for name in ["mynode", socket.gethostname().lower()]:
        for suffix in LOCAL_HOST_SUFFIXES:
            if name + suffix not in names:
                names.append(name + suffix)
    return names

def get_allowed_hosts():
    hosts = []
    try:
        if os.path.isfile(ALLOWED_HOSTS_FILE):
            with open(ALLOWED_HOSTS_FILE) as f:
                for line in f:
                    name = normalize_hostname(line)
                    if name != "" and not name.startswith("#") and name not in hosts:
                        hosts.append(name)
    except Exception as e:
        log_message("Unable to read {}: {}".format(ALLOWED_HOSTS_FILE, str(e)))
    return hosts

def save_allowed_hosts(hosts):
    if len(hosts) == 0:
        delete_file(ALLOWED_HOSTS_FILE)
        saved = True
    else:
        saved = set_file_contents(ALLOWED_HOSTS_FILE, "\n".join(hosts) + "\n")
    # Apps behind nginx check the same names
    os.system("/usr/bin/mynode_gen_nginx_allowed_hosts.sh && systemctl reload nginx")
    return saved

# With several devices on one network, Avahi publishes all but the first as mynode-2.local,
# mynode-3.local and so on, and can rename the device at any time after boot
def is_avahi_renamed_hostname(hostname):
    import socket
    for name in ["mynode", socket.gethostname().lower()]:
        if re.match(r"^" + re.escape(name) + r"-[0-9]+\.local\Z", hostname):
            return True
    return False

def is_builtin_hostname(hostname):
    return hostname in get_builtin_hostnames() or is_avahi_renamed_hostname(hostname)

def is_allowed_host(hostname):
    if is_ip_address(hostname) or hostname.endswith(".onion"):
        return True
    return is_builtin_hostname(hostname) or hostname in get_allowed_hosts()


#==================================
# USB Extras Functions
#==================================
def get_usb_extras():
    devices = []
    json_path = "/run/mynode/usb_extras.json"
    if os.path.isfile(json_path):
        try:
            with open(json_path) as f:
                devices = json.load(f)
        except Exception as e:
            log_message("EXCEPTION in get_usb_extras: " + str(e))
            devices = []
    log_message("get_usb_extras: {}".format(len(devices)))
    return devices
    

#==================================
# Bitcoin Functions
#==================================
def get_bitcoin_rpc_password():
    try:
        with open("/mnt/hdd/mynode/settings/.btcrpcpw", "r") as f:
            return f.read()
    except:
        return "ERROR"
    return "ERROR"

def stop_bitcoin():
    os.system("systemctl stop bitcoin")

def get_bitcoin_log_file():
    if is_testnet_enabled():
        return "/mnt/hdd/mynode/bitcoin/testnet3/debug.log"
    return "/mnt/hdd/mynode/bitcoin/debug.log"

def reset_bitcoin_env_file():
    os.system("echo 'BTCARGS=' > "+BITCOIN_ENV_FILE)

def request_bitcoin_reindex(reindex_type):
    # mynode_gen_bitcoin_config.sh adds the option to bitcoin.conf for the next start only, so it
    # applies however long Bitcoin takes to stop
    if reindex_type not in ["full", "chainstate"]:
        return False
    with open(BITCOIN_REINDEX_REQUEST_FILE, "w") as f:
        f.write(reindex_type + "\n")
    os.system("sync")
    subprocess.call(["systemctl", "restart", "--no-block", "bitcoin"])
    return True

def delete_bitcoin_peer_database():
    os.system("rm -rf /mnt/hdd/mynode/bitcoin/peers.dat")
    os.system("rm -rf /mnt/hdd/mynode/bitcoin/testnet3/peers.dat")

def delete_bitcoin_data():
    # Remove block and chain data so Bitcoin syncs again from the genesis block. Wallets, config,
    # settings.json and the onion key are kept.
    for network_folder in ["", "testnet3", "testnet4", "signet", "regtest"]:
        folder = os.path.join("/mnt/hdd/mynode/bitcoin", network_folder)
        for name in ["blocks", "chainstate", "indexes"]:
            shutil.rmtree(os.path.join(folder, name), ignore_errors=True)
        for name in ["mempool.dat", "fee_estimates.dat", "anchors.dat"]:
            if os.path.isfile(os.path.join(folder, name)):
                os.remove(os.path.join(folder, name))
    os.system("rm -rf /mnt/hdd/mynode/.mynode_bitcoin_synced_at_least_once")
    for f in [BITCOIN_REINDEX_REQUEST_FILE, BITCOIN_REINDEX_RUNNING_FILE]:
        if os.path.isfile(f):
            os.remove(f)
    #os.system("rm -rf /mnt/hdd/mynode/settings/.btcrpc_environment")
    #os.system("rm -rf /mnt/hdd/mynode/settings/.btcrpcpw")

def reset_bitcoin_peers():
    stop_bitcoin()
    delete_bitcoin_peer_database()
    reboot_device()

def reset_blockchain():
    stop_bitcoin()
    delete_bitcoin_data()
    reboot_device()

def install_custom_bitcoin_version(version):
    mark_upgrade_started()
    touch("/run/mynode/skip_base_upgrades")

    # Install custom version
    os.system("mkdir -p /home/admin/upgrade_logs")
    file1 = "/home/admin/upgrade_logs/install_custom_bitcoin.txt"
    file2 = "/home/admin/upgrade_logs/upgrade_log_latest.txt"
    cmd = "/usr/bin/mynode-install-custom-bitcoin {} 2>&1 | tee {} {}".format(version,file1, file2)
    subprocess.call(cmd, shell=True)
    
    # Sync and Reboot
    os.system("sync")
    time.sleep(1)
    reboot_device()


#==================================
# LND Functions
#==================================
def delete_lnd_data():
    os.system("rm -rf "+LND_DATA_FOLDER)
    os.system("rm -rf /mnt/hdd/mynode/pool/*")
    os.system("rm -rf /mnt/hdd/mynode/loop/*")
    os.system("rm -rf /mnt/hdd/mynode/lit/*")
    os.system("rm -rf /mnt/hdd/mynode/faraday/*")
    os.system("rm -rf /run/mynode/lnd_deposit_address")
    os.system("rm -rf /home/bitcoin/.lnd-admin/credentials.json")
    os.system("rm -rf /mnt/hdd/mynode/settings/.lndpw")
    os.system("rm -rf /home/admin/.lnd/")
    return True

def delete_lnd_watchtower_client_data():
    os.system("rm -rf /mnt/hdd/mynode/lnd/data/graph/mainnet/wtclient.db")
    os.system("rm -rf /mnt/hdd/mynode/lnd/data/graph/mainnet/wtclient.db.last-compacted")
    return True

def delete_lnd_watchtower_server_data():
    os.system("rm -rf /mnt/hdd/mynode/lnd/data/watchtower")
    return True

def delete_lnd_macaroons():
    # Delete each root key store with the macaroons, so new root keys are made at the next start
    # and every earlier macaroon stops working. LND makes its own when the wallet unlocks; app
    # macaroons baked from LND's (LNbits, Alby Hub, Sphinx Relay) are baked again when the app
    # starts. LiT, Faraday, Loop and Pool have their own root key stores.
    for network in ["mainnet", "testnet"]:
        folders = ["/mnt/hdd/mynode/lnd/data/chain/bitcoin/{}".format(network)]
        folders += ["/mnt/hdd/mynode/{}/{}".format(app, network) for app in ["lit", "faraday", "loop", "pool"]]
        for folder in folders:
            if os.path.isdir(folder):
                subprocess.run(["find", folder, "-maxdepth", "1", "(", "-name", "*.macaroon", "-o",
                                "-name", "macaroons.db", "-o", "-name", "macaroons.db.last-compacted", ")",
                                "-delete"])
        # Admin's copies (mynode_lnd_admin_files.sh copies them again)
        admin_folders = ["/home/admin/.lnd/data/chain/bitcoin/{}".format(network)]
        admin_folders += ["/home/admin/.{}/{}".format(app, network) for app in ["loop", "pool"]]
        for folder in admin_folders:
            if os.path.isdir(folder) and not os.path.islink(folder):
                subprocess.run(["find", folder, "-maxdepth", "1", "-name", "*.macaroon", "-delete"])
    return True

#==================================
# Mainnet / Testnet Functions
#==================================
def is_testnet_enabled():
    return os.path.isfile("/mnt/hdd/mynode/settings/.testnet_enabled")
def enable_testnet():
    touch("/mnt/hdd/mynode/settings/.testnet_enabled")
def disable_testnet():
    delete_file("/mnt/hdd/mynode/settings/.testnet_enabled")
def toggle_testnet(): 
    if is_testnet_enabled():
        disable_testnet()
    else:
        enable_testnet()

#==================================
# Electrum Server Functions
#==================================
def stop_electrs():
    os.system("systemctl stop electrs")

def restart_electrs_actual():
    if is_service_enabled("electrs", force_refresh=True):
        os.system("systemctl restart electrs")

def restart_electrs():
    t = Timer(0.1, restart_electrs_actual)
    t.start()

def delete_electrs_data():
    os.system("rm -rf /mnt/hdd/mynode/electrs/bitcoin")
    os.system("rm -rf /mnt/hdd/mynode/electrs/testnet")
    os.system("rm -rf /mnt/hdd/mynode/electrs/index_lookup_limit")

def reset_electrs():
    stop_electrs()
    delete_electrs_data()
    # After the delete - the update thread can re-mark electrs up to date while it runs
    clear_electrs_info()
    restart_electrs()

def get_electrs_index_lookup_limit():
    if os.path.isfile("/mnt/hdd/mynode/electrs/index_lookup_limit"):
       return to_string( get_file_contents("/mnt/hdd/mynode/electrs/index_lookup_limit") )
    return "200"

def set_electrs_index_lookup_limit(limit):
    set_file_contents("/mnt/hdd/mynode/electrs/index_lookup_limit", limit)

#==================================
# RTL Functions
#==================================
def reset_rtl_config():
    os.system("rm -rf /mnt/hdd/mynode/rtl/RTL-Config.json")
    if is_service_enabled("rtl", force_refresh=True):
        os.system("systemctl restart rtl")

#==================================
# Thunderhub Functions
#==================================
def reset_thunderhub_config():
    os.system("rm -rf /mnt/hdd/mynode/thunderhub/thub_config.yaml")
    if is_service_enabled("thunderhub", force_refresh=True):
        os.system("systemctl restart thunderhub")

#==================================
# Sphinx Relay Server Functions
#==================================
def get_sphinxrelay_connection_string():
    s = to_string( get_file_contents("/opt/mynode/sphinxrelay/connection_string.txt") )
    if ".onion" in s and not is_tor_remote_access_enabled():
        return "Not available - Tor Remote Access is disabled"
    return s

#==================================
# Mempool Functions
#==================================
def clear_mempool_cache():
    os.system("systemctl stop mempool")
    os.system("rm -rf /mnt/hdd/mynode/mempool/data/*")
    os.system("rm -rf /mnt/hdd/mynode/mempool/mysql/data/*")
    os.system("sync")
    if is_service_enabled("mempool", force_refresh=True):
        os.system("systemctl restart mempool")

#==================================
# LNbits Functions
#==================================
def reset_lnbits_data():
    if is_service_enabled("lnbits"):
        stop_service("lnbits")
    
    os.system("rm -rf /mnt/hdd/mynode/lnbits/*")
    os.system("rm -rf /mnt/hdd/mynode/lnbits/.*")
    
    if is_service_enabled("lnbits"):
        restart_service("lnbits")

LNBITS_DATABASE = "/mnt/hdd/mynode/lnbits/database.sqlite3"

def open_lnbits_database_readonly():
    return sqlite3.connect(f"file:{LNBITS_DATABASE}?mode=ro", uri=True)

def is_lnbits_10(db):
    """
    Returns True if the LNbits database is version 1.0.x
    (i.e., the "system_settings" table exists), otherwise False.
    """
    row = db.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table' AND name = 'system_settings'"
    ).fetchone()
    return row is not None

def fetch_super_user_info():
    """
    Retrieves the super_user id and username for both LNbits versions.

    For LNbits 1.0.x:
      - The super_user id is obtained from the "system_settings" table via:
          SELECT value FROM system_settings WHERE id="super_user";

    For LNbits 0.12.x:
      - The super_user id is obtained from the "settings" table via:
          SELECT super_user FROM settings;

    In both cases, the account is then retrieved from the accounts table by its id.
    """
    try:
        db = open_lnbits_database_readonly()
        try:
            if is_lnbits_10(db):
                row = db.execute(
                    "SELECT value FROM system_settings WHERE id = 'super_user'"
                ).fetchone()
            else:
                row = db.execute("SELECT super_user FROM settings").fetchone()
            # 1.0.x stores the id JSON-encoded, with surrounding quotes
            super_user_id = str(row[0]).replace('"', '').strip() if row and row[0] else ""

            if not super_user_id:
                raise ValueError("Super_user ID not found in the database.")

            # Use the super_user id to retrieve the username from the accounts table.
            row = db.execute(
                "SELECT username FROM accounts WHERE id = ?", (super_user_id,)
            ).fetchone()
            super_user_username = str(row[0]).strip() if row and row[0] else ""
        finally:
            db.close()

        if not super_user_username:
            raise ValueError(f"Username for super_user id {super_user_id} not found.")
        return super_user_id, super_user_username
    except Exception as e:
        print(f"Error in fetch_super_user_info: {e}")
        raise

def reset_lnbits_super_user_pwd():
    """
    Gives the LNbits super_user a new password.

    The password itself is generated by pre_lnbits.sh on the next start, which is also where
    a fresh install gets one. Clearing the stored hash is what tells it to do so. The new
    password is shown on the LNbits app page.
    """
    try:
        super_user_id, super_user_username = fetch_super_user_info()
        print("LNbits super_user password reset")
        print(f"super_user ID: {super_user_id}")
        print(f"super_user username: {super_user_username}")

        # Keyed on running, not enabled: the password is only replaced when pre_lnbits.sh runs
        # again, so a running service has to be restarted either way
        was_active = is_service_active("lnbits")
        if was_active:
            stop_service("lnbits")

        delete_file("/mnt/hdd/mynode/lnbits/.app_password")

        db = sqlite3.connect("/mnt/hdd/mynode/lnbits/database.sqlite3")
        try:
            db.execute(
                "UPDATE accounts SET password_hash = NULL WHERE id = ?", (super_user_id,)
            )
            db.commit()
        finally:
            db.close()

        if was_active:
            start_service("lnbits")
    except Exception as e:
        print(f"Error in reset_lnbits_super_user_pwd: {e}")
        raise

#==================================
# BTCPay Server Functions
#==================================
BTCPAY_PASSWORD_FILE = "/mnt/hdd/mynode/btcpayserver/.app_password"

BTCPAY_PASSWORD_TOOL = [sys.executable, "/usr/share/mynode/btcpay_password.py"]

def get_btcpay_admins():
    """
    Every BTCPay server administrator, by the email it logs in with. The account may be one the
    user registered themselves rather than the one MyNode creates, so this asks BTCPay instead of
    assuming a name. Returns an empty list when BTCPay is not running or has no administrator.
    """
    try:
        result = subprocess.run(
            BTCPAY_PASSWORD_TOOL + ["admins"],
            capture_output=True,
            universal_newlines=True,
            timeout=20,
        )
    except Exception:
        return []
    if result.returncode != 0:
        return []
    return [line.strip() for line in result.stdout.splitlines() if line.strip()]

def change_btcpay_password(email=None):
    """
    Gives a BTCPay administrator a new password, and returns the account it changed.

    Written straight into BTCPay's database, so this also recovers an account whose password
    nobody knows any more. With no email it picks the account MyNode created, or the only
    administrator there is; it will not choose between several. The new password is shown on the
    BTCPay app page.
    """
    new_password = generate_app_password()
    result = subprocess.run(
        BTCPAY_PASSWORD_TOOL + ["reset"] + ([email] if email else []),
        input=new_password + "\n",
        capture_output=True,
        universal_newlines=True,
    )
    if result.returncode != 0:
        raise RuntimeError("BTCPay password reset failed: {}".format(result.stderr.strip()))

    set_file_contents(BTCPAY_PASSWORD_FILE, new_password + "\n")
    os.chmod(BTCPAY_PASSWORD_FILE, 0o600)
    return result.stdout.strip()

#==================================
# Specter Functions
#==================================
def reset_specter_config():
    os.system("rm -rf /mnt/hdd/mynode/specter/config.json")
    if is_service_enabled("specter", force_refresh=True):
        os.system("systemctl restart specter")

#==================================
# BTC RPC Explorer Functions
#==================================
def is_btcrpcexplorer_token_enabled():
    if os.path.isfile("/mnt/hdd/mynode/settings/.btcrpcexplorer_disable_token"):
        return False
    return True

def enable_btcrpcexplorer_token():
    delete_file("/mnt/hdd/mynode/settings/.btcrpcexplorer_disable_token")
    if is_service_enabled("btcrpcexplorer"):
        restart_service("btcrpcexplorer")


def disable_btcrpcexplorer_token():
    touch("/mnt/hdd/mynode/settings/.btcrpcexplorer_disable_token")
    if is_service_enabled("btcrpcexplorer"):
        restart_service("btcrpcexplorer")

#==================================
# Tor Functions
#==================================
def reset_tor():
    os.system("rm -rf /var/lib/tor/*")
    os.system("rm -rf /mnt/hdd/mynode/tor_backup/*")
    os.system("rm -rf /mnt/hdd/mynode/bitcoin/onion_private_key")
    os.system("rm -rf /mnt/hdd/mynode/lnd/v2_onion_private_key")
    os.system("rm -rf /mnt/hdd/mynode/lnd/v3_onion_private_key")

def reset_tor_connections():
    # Clear guards and cached directory info, but keep the onion service keys
    stop_service("tor@default")
    os.system("rm -f /var/lib/tor/state /var/lib/tor/cached-*")
    start_service("tor@default")

def is_tor_remote_access_enabled():
    return not settings_file_exists("tor_remote_access_disabled")

def apply_tor_remote_access_setting():
    from application_info import trigger_application_refresh

    os.system("/usr/bin/mynode_gen_tor_config.sh")
    os.system("systemctl reload tor@default")

    # Regenerate the lndconnect pairing codes with or without the tor address
    os.system("systemctl try-restart lndconnect")

    # Regenerate the Sphinx Relay connection string with the tor or local address
    os.system("systemctl try-restart sphinxrelay")

    # App data holds each app's tor address
    trigger_application_refresh()

def get_onion_url_ssh():
    if is_community_edition(): return "not_available"
    if not is_tor_remote_access_enabled(): return "not_available"
    try:
        if os.path.isfile("/var/lib/tor/mynode_ssh/hostname"):
            with open("/var/lib/tor/mynode_ssh/hostname") as f:
                return f.read()
    except:
        pass
    return "error"

def get_onion_url_general():
    if is_community_edition(): return "not_available"
    if not is_tor_remote_access_enabled(): return "not_available"
    try:
        if os.path.isfile("/var/lib/tor/mynode/hostname"):
            with open("/var/lib/tor/mynode/hostname") as f:
                return f.read().strip()
    except:
        pass
    return "error"

def get_onion_url_btc():
    if is_community_edition(): return "not_available"
    if not is_tor_remote_access_enabled(): return "not_available"
    try:
        if os.path.isfile("/var/lib/tor/mynode_btc/hostname"):
            with open("/var/lib/tor/mynode_btc/hostname") as f:
                return f.read().strip()
    except:
        pass
    return "error"

def get_onion_url_lnd():
    if is_community_edition(): return "not_available"
    if not is_tor_remote_access_enabled(): return "not_available"
    try:
        if os.path.isfile("/var/lib/tor/mynode_lnd/hostname"):
            with open("/var/lib/tor/mynode_lnd/hostname") as f:
                return f.read().strip()
    except:
        pass
    return "error"

def get_onion_url_electrs():
    if is_community_edition(): return "not_available"
    if not is_tor_remote_access_enabled(): return "not_available"
    try:
        if os.path.isfile("/var/lib/tor/mynode_electrs/hostname"):
            with open("/var/lib/tor/mynode_electrs/hostname") as f:
                return f.read().strip()
    except:
        pass
    return "error"

def get_onion_url_lnbits():
    if is_community_edition(): return "not_available"
    if not is_tor_remote_access_enabled(): return "not_available"
    try:
        if os.path.isfile("/var/lib/tor/mynode_lnbits/hostname"):
            with open("/var/lib/tor/mynode_lnbits/hostname") as f:
                return f.read().strip()
    except:
        pass
    return "error"

def get_onion_url_btcpay():
    if is_community_edition(): return "not_available"
    if not is_tor_remote_access_enabled(): return "not_available"
    try:
        if os.path.isfile("/var/lib/tor/mynode_btcpay/hostname"):
            with open("/var/lib/tor/mynode_btcpay/hostname") as f:
                return f.read().strip()
    except:
        pass
    return "error"

def get_onion_url_for_service(short_name):
    if is_community_edition(): return "not_available"
    if not is_tor_remote_access_enabled(): return "not_available"
    try:
        if os.path.isfile("/var/lib/tor/mynode_{}/hostname".format(short_name)):
            with open("/var/lib/tor/mynode_{}/hostname".format(short_name)) as f:
                return f.read().strip()
    except:
        pass
    return "error"

def get_onion_info_btc_v2():
    info = {}
    info["url"] = "unknown"
    info["pass"] = "unknown"
    try:
        if os.path.isfile("/var/lib/tor/mynode_btc_v2/hostname"):
            with open("/var/lib/tor/mynode_btc_v2/hostname") as f:
                content = f.read().strip()
                parts = content.split(" ")
                info["url"] = parts[0]
                info["pass"] = parts[1]
                return info
    except:
        pass
    return info

def get_tor_version():
    global cached_data
    if "tor_version" in cached_data:
        return cached_data["tor_version"]

    v = to_string( subprocess.check_output("tor --version | head -n 1 | egrep -o '[0-9\\.]+[0-9]'", shell=True) )
    v = v.strip()
    cached_data["tor_version"] = v
    return cached_data["tor_version"]


#==================================
# Firewall Functions
#==================================
def reset_firewall():
    # Back to ufw's defaults, so stray or duplicate rules go too. The firewall service adds
    # MyNode's rules again at boot, and the VPN service its NAT rule. Same lock as firewall_info.py's
    # updates; ufw loses rules when two ufw commands overlap.
    subprocess.call(["flock", "/run/mynode_firewall.lock", "ufw", "--force", "reset"])
    reboot_device()

def get_firewall_rules():
    try:
        rules = to_string(subprocess.check_output("ufw status", shell=True).decode("utf8"))
    except:
        rules = "ERROR"
    return rules


#==================================
# SSO Functions
#==================================
def get_sso_token(short_name):
    if short_name == "btcrpcexplorer":
        token = get_file_contents("/opt/mynode/btcrpcexplorer/token")
    elif short_name == "thunerhub":
        token = get_file_contents("/opt/mynode/thunderhub/.cookie")
    else:
        token = "UNKNOWN_APP"
    return to_string(token)

def get_sso_token_enabled(short_name):
    enabled = False
    if short_name == "btcrpcexplorer":
        enabled = is_btcrpcexplorer_token_enabled()
    return enabled


#==================================
# QR Code Functions
#==================================
def generate_qr_code(url):
    try:
        qr = qrcode.QRCode(version=1,
                        error_correction=qrcode.constants.ERROR_CORRECT_H,
                        box_size=5,
                        border=1)

        qr.add_data(url)
        qr.make(fit=True)
        img = qr.make_image()
        return img
    except Exception as e:
        log_message("generate_qr_code exception: {}".format(str(e)))
        return None

#==================================
# General Settings Functions
#==================================
def custom_settings_file_handler(name, enabled):
    if name == "ipv6_disabled":
        if enabled:
            os.system("cp -f /usr/share/mynode/sysctl_noipv6.conf /etc/sysctl.d/10-disableipv6.conf")
            os.system("sync")
        else:
            os.system("rm -f /etc/sysctl.d/10-disableipv6.conf")
            os.system("sync")
    elif name == "tor_remote_access_disabled":
        apply_tor_remote_access_setting()
    elif name == "unattended_upgrades_disabled":
        os.system("/usr/bin/mynode_unattended_upgrades.sh")
    else:
        log_message("No custom setting handler for: "+name)
#==================================
# Timezone Functions
#==================================
# Zones browsers report when they hide the real one (Tor Browser always reports UTC)
UTC_TIMEZONES = ["UTC", "Etc/UTC", "Etc/Universal", "Universal", "Etc/Zulu", "Zulu", "GMT", "Etc/GMT",
                 "Etc/GMT0", "Etc/GMT+0", "Etc/GMT-0", "GMT0", "GMT+0", "GMT-0", "Etc/Greenwich", "Greenwich"]

def get_timezone():
    try:
        zone = to_string(subprocess.check_output(["timedatectl", "show", "-p", "Timezone", "--value"])).strip()
        if zone != "":
            return zone
    except Exception:
        pass
    return "UTC"

def get_timezone_list():
    if is_cached("timezone_list"):
        return get_cached_data("timezone_list")
    try:
        zones = to_string(subprocess.check_output(["timedatectl", "list-timezones"])).split()
        update_cached_data("timezone_list", zones)
        return zones
    except Exception:
        return []

def set_timezone(zone):
    if zone not in get_timezone_list():
        return False
    if subprocess.call(["timedatectl", "set-timezone", zone]) != 0:
        return False
    time.tzset()

    # Saved on both drives so startup can re-apply it
    set_file_contents("/home/bitcoin/.mynode/timezone", zone)
    if os.path.isdir("/mnt/hdd/mynode/settings"):
        set_file_contents("/mnt/hdd/mynode/settings/timezone", zone)
    delete_file("/run/mynode/timezone_from_browser")
    return True

def should_set_timezone_from_browser():
    # Marked at startup when no timezone has been saved in MyNode
    return os.path.isfile("/run/mynode/timezone_from_browser")

def set_timezone_from_browser(zone):
    if not should_set_timezone_from_browser() or zone in UTC_TIMEZONES:
        return False
    return set_timezone(zone)
