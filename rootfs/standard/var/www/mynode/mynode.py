
import secrets
import urllib.parse
from config import *
from flask import Flask, render_template, Markup, redirect, request, url_for, flash, session, g, has_request_context
from flask.sessions import SecureCookieSessionInterface
from user_management import *
from api import mynode_api
from bitcoin import mynode_bitcoin
from whirlpool import mynode_whirlpool
from dojo import mynode_dojo
from joinmarket import mynode_joinmarket
from generic_app import mynode_generic_app
from manage_apps import mynode_manage_apps
from marketplace import mynode_marketplace
from usb_extras import mynode_usb_extras
from premium_plus import mynode_premium_plus
from tor import mynode_tor
from vpn import mynode_vpn
from electrum_server import *
from lnd import mynode_lnd, lnd_wallet_exists, is_lnd_logged_in, lnd_get, get_lnd_status
from settings import *
from pprint import pprint
from background_thread import BackgroundThread
from prometheus_client.parser import text_string_to_metric_families
from bitcoin_info import *
from lightning_info import *
from messages import get_message
from thread_functions import *
from datetime import timedelta
from device_info import *
from memtest_info import get_manual_memtest_view, get_memory_test_seconds_this_boot
from auto_upgrade import *
from drive_info import *
from device_warnings import *
from health_info import get_health_checks, get_health_summary, HEALTH_CHECKS_HOME_MAX_AGE
from systemctl_info import *
from os_upgrade import get_os_release_upgrade_info
from application_info import *
from price_info import *
from utilities import *
import pam
import re
import glob
import json
import random
import logging
import logging.handlers
import requests
import threading
import signal
import subprocess
import os.path
import psutil
import time
import socket

# Proxy class to redirect to HTTP or HTTPS depending on connection
class ReverseProxied(object):
    TRUSTED_PROXY_IPS = ["127.0.0.1", "::1"]

    def __init__(self, app):
        self.app = app

    def __call__(self, environ, start_response):
        scheme = environ.get('HTTP_X_FORWARDED_PROTO')
        if scheme and environ.get('REMOTE_ADDR') in self.TRUSTED_PROXY_IPS:
            environ['wsgi.url_scheme'] = scheme
        return self.app(environ, start_response)


# The session cookie is named for the kind of connection it was issued on: an encrypted one gets a
# Secure cookie under its own name, a plain one keeps the original name. Browsers do not let an
# http:// response replace a cookie held with Secure, so a single shared name would strand a browser
# that moves between the two. Both are decided when the cookie is read and written, so they follow
# the connection rather than any setting.
SESSION_COOKIE_NAME = "mynode_session_id"
SESSION_COOKIE_NAME_ENCRYPTED = "__Secure-" + SESSION_COOKIE_NAME
SESSION_COOKIE_NAMES = [SESSION_COOKIE_NAME, SESSION_COOKIE_NAME_ENCRYPTED]

def is_onion_request():
    return has_request_context() and get_request_hostname().endswith(".onion")

def is_encrypted_request():
    if not has_request_context():
        return False
    # The shared proxy params always say https, so the locations that need the scheme the client
    # really used pass it separately
    scheme = request.headers.get("X-MyNode-Client-Scheme", "") or request.scheme
    if scheme != "https":
        return False
    # Onion addresses bring their own encryption and are reached over http://, so a Secure cookie
    # there would only keep the browser from storing it. nginx claims https for an app's onion.
    return not is_onion_request()

def is_plaintext_request():
    # Neither TLS nor an onion, so anything sent on it is readable on the way
    return has_request_context() and not is_encrypted_request() and not is_onion_request()

def get_session_cookie_domain():
    # Older Flask stores False here once it has worked out there is no domain to set, and a
    # cookie cannot be written with that. Either way it means the host the browser asked for.
    return app.config["SESSION_COOKIE_DOMAIN"] or None

def is_insecure_request():
    # Readable on the way AND sent across the network: the desktop on the node itself, and a
    # tunnel ending on it, both arrive from this device and have nothing in between to listen in
    return is_plaintext_request() and not is_local_client()


class MyNodeSessionInterface(SecureCookieSessionInterface):
    def get_cookie_name(self, app):
        if is_encrypted_request():
            return SESSION_COOKIE_NAME_ENCRYPTED
        return SESSION_COOKIE_NAME

    def get_cookie_secure(self, app):
        return is_encrypted_request()

    def open_session(self, app, request):
        session = super().open_session(app, request)
        if session is None or session:
            return session
        # Nothing stored under this name. An encrypted connection takes over a session held under
        # the plain name, so an upgrade keeps the owner signed in. A browser only offers the plain
        # name here when it arrives on its own, such as a typed address or a bookmark: a link or a
        # redirect from the plain port counts as a different site to it, and the cookie stays home.
        if not is_encrypted_request():
            return session
        value = request.cookies.get(SESSION_COOKIE_NAME)
        if not value:
            return session
        try:
            data = self.get_signing_serializer(app).loads(
                value, max_age=int(app.permanent_session_lifetime.total_seconds()))
        except Exception:
            return session
        session = self.session_class(data)
        session.modified = True
        return session

    def save_session(self, app, session, response):
        super().save_session(app, session, response)
        # While HTTPS is forced the plain name is not used, so take it back from the browser. Only an
        # encrypted response can, and the browser is on its way to one whenever it has this cookie.
        if (is_https_forced()
                and is_encrypted_request()
                and request.cookies.get(SESSION_COOKIE_NAME)):
            response.delete_cookie(SESSION_COOKIE_NAME,
                                   path=app.config["SESSION_COOKIE_PATH"] or "/",
                                   domain=get_session_cookie_domain(),
                                   httponly=True,
                                   samesite=app.config["SESSION_COOKIE_SAMESITE"])


app = Flask(__name__)
app.config['DEBUG'] = False
app.config['TEMPLATES_AUTO_RELOAD'] = True
app.config['MAX_CONTENT_LENGTH'] = 32 * 1024 * 1024     # 32 MB upload file max
app.config['UPLOAD_FOLDER'] = "/run/mynode/flask_uploads"
app.config['SESSION_PERMANENT'] = True
app.config["SESSION_COOKIE_NAME"] = SESSION_COOKIE_NAME
app.config["SESSION_COOKIE_SAMESITE"] = "Strict"
app.session_interface = MyNodeSessionInterface()
app.secret_key = get_flask_secret_key()
timeout_days, timeout_hours = get_flask_session_timeout()
app.permanent_session_lifetime = timedelta(days=timeout_days, hours=timeout_hours)
app.register_error_handler(LoginError, handle_login_exception)

app.wsgi_app = ReverseProxied(app.wsgi_app)

my_logger = logging.getLogger('FlaskLogger')
my_logger.setLevel(logging.DEBUG)
handler = logging.handlers.RotatingFileHandler(filename='/var/log/flask', maxBytes=2000000, backupCount=2)
my_logger.addHandler(handler)
app.logger.addHandler(my_logger)
app.logger.setLevel(logging.INFO)

app.register_blueprint(mynode_bitcoin)
app.register_blueprint(mynode_lnd)
app.register_blueprint(mynode_api)
app.register_blueprint(mynode_whirlpool)
app.register_blueprint(mynode_dojo)
app.register_blueprint(mynode_joinmarket)
app.register_blueprint(mynode_manage_apps)
app.register_blueprint(mynode_marketplace)
app.register_blueprint(mynode_generic_app)
app.register_blueprint(mynode_tor)
app.register_blueprint(mynode_premium_plus)
app.register_blueprint(mynode_electrum_server)
app.register_blueprint(mynode_vpn)
app.register_blueprint(mynode_usb_extras)
app.register_blueprint(mynode_settings)


### Definitions
MYNODE_DIR =    "/mnt/hdd/mynode"
BITCOIN_DIR =   "/mnt/hdd/mynode/bitcoin"
LN_DIR =        "/mnt/hdd/mynode/lnd"

### Global Variables
need_to_stop = False
threads = []

# Exception to throw on exit
class ServiceExit(Exception):
    pass

# Function to run on exit
def on_shutdown(signum, frame):
    app.logger.info('Caught signal %d' % signum)
    raise ServiceExit


### Server-Pushed Notifications (from check-in response)
# Domains allowed for a notification's "Learn More" link, so a compromised or
# buggy check-in backend can't turn a notification into a phishing link.
NOTIFICATION_URL_ALLOWED_HOSTS = ["mynodebtc.com", "www.mynodebtc.com"]

NOTIFICATION_SEVERITY_CSS_CLASS = {
    "critical": "error_block",
    "warning": "warning_block",
    "info": "info_block",
}

NOTIFICATION_MAX_TITLE_LENGTH = 100
NOTIFICATION_MAX_MESSAGE_LENGTH = 1024

def _notification_version_tuple(version_string):
    try:
        base_version = str(version_string).split("-")[0]
        return tuple(int(part) for part in base_version.split("."))
    except (ValueError, AttributeError):
        return None

def _notification_url_allowed(url):
    try:
        parsed = urllib.parse.urlparse(url)
    except ValueError:
        return False
    return parsed.scheme == "https" and parsed.hostname in NOTIFICATION_URL_ALLOWED_HOSTS

def _notification_conditions_met(conditions):
    if not isinstance(conditions, dict):
        return True

    device_types = conditions.get("device_types")
    if device_types and get_device_type() not in device_types:
        return False

    # Accepts ints or strings ("64" / 64) and a bare value instead of a list.
    # Fails closed if the device's architecture isn't recognized.
    device_bits = conditions.get("device_bits")
    if device_bits:
        if not isinstance(device_bits, list):
            device_bits = [device_bits]
        if str(get_device_bits()) not in [str(bits) for bits in device_bits]:
            return False

    current_version = _notification_version_tuple(get_current_version())
    min_version = _notification_version_tuple(conditions.get("min_mynode_version"))
    max_version = _notification_version_tuple(conditions.get("max_mynode_version"))
    if min_version is not None and (current_version is None or current_version < min_version):
        return False
    if max_version is not None and (current_version is None or current_version > max_version):
        return False

    debian_version = get_debian_version()
    if conditions.get("min_debian_version") is not None and debian_version < conditions["min_debian_version"]:
        return False
    if conditions.get("max_debian_version") is not None and debian_version > conditions["max_debian_version"]:
        return False

    affected_app = conditions.get("affected_app")
    if affected_app and not is_installed(affected_app):
        return False

    return True

def get_active_notifications():
    check_in_data = get_check_in_data()
    if not check_in_data:
        return []

    active_notifications = []
    for notification in check_in_data.get("notifications", []):
        notification_id = notification.get("id", "")
        version = notification.get("version", "")
        if not NOTIFICATION_ID_REGEX.match(str(notification_id)) or not str(version).isdigit():
            continue
        if is_notification_dismissed(notification_id, version):
            continue
        if not _notification_conditions_met(notification.get("conditions")):
            continue

        url = notification.get("url")
        if url and not _notification_url_allowed(url):
            url = None

        active_notifications.append({
            "id": notification_id,
            "version": version,
            "title": str(notification.get("title", ""))[:NOTIFICATION_MAX_TITLE_LENGTH],
            "message": str(notification.get("message", ""))[:NOTIFICATION_MAX_MESSAGE_LENGTH],
            "css_class": NOTIFICATION_SEVERITY_CSS_CLASS.get(notification.get("severity"), "warning_block"),
            "url": url,
        })

    return active_notifications


### Request Host Check
def get_request_hostname():
    host = request.host.lower()
    if host.startswith("["):
        host = host[1:].split("]")[0]
    else:
        host = host.split(":")[0]
    return host.rstrip(".")

@app.before_request
def check_request_host():
    hostname = get_request_hostname()
    if not is_allowed_host(hostname):
        app.logger.warning("Blocked request for unknown host {}".format(hostname))
        return "Unknown host name. Open MyNode using its IP address, then add this name in Settings under Networking, Allowed Host Names.", 421


### Force HTTPS
# Registered before the other request checks, so no page - including the login and
# password pages - is ever served over HTTP while HTTPS is forced
HTTPS_AVAILABLE_CACHE_SECONDS = 5
https_available_cache = {"time": 0, "available": False}

def is_https_available():
    # nginx serves HTTPS on 443 and proxies to this server
    now = time.time()
    if now - https_available_cache["time"] > HTTPS_AVAILABLE_CACHE_SECONDS:
        available = False
        try:
            with socket.create_connection(("127.0.0.1", 443), timeout=0.5):
                available = True
        except OSError:
            pass
        https_available_cache["available"] = available
        https_available_cache["time"] = now
    return https_available_cache["available"]

HTTPS_WAIT_STATE_TEXT = {
    STATE_DRIVE_MISSING: "Looking for drive...",
    STATE_DRIVE_CONFIRM_FORMAT: "Drive needs to be formatted",
    STATE_DRIVE_FORMATTING: "Formatting drive...",
    STATE_DRIVE_MOUNTED: "Starting...",
    STATE_DRIVE_CLONE: "Clone tool is running",
    STATE_DRIVE_FULL: "Drive is full",
    STATE_CHOOSE_NETWORK: "Waiting to choose network",
    STATE_ROOTFS_READ_ONLY: "SD card is read only",
    STATE_HDD_READ_ONLY: "Drive is read only",
    STATE_SHUTTING_DOWN: "Shutting down...",
    STATE_UPGRADING: "Upgrading...",
    STATE_MEMORY_TEST: "Testing memory...",
    STATE_STABLE: "Running",
}

# Reachable over plain HTTP while HTTPS is forced: the two pages that explain how to reach the node
# over HTTPS, and the files they are drawn with. Those files are the interface's own stylesheets and
# images, and a browser that has not trusted the certificate yet cannot fetch them over HTTPS - the
# pages would arrive as unstyled text, which is no way to meet someone's first connection.
HTTPS_FORCED_ALLOWED_ENDPOINTS = [
    "static",
    "page_https_info",
    "page_https_is_forced",
]

def wants_html_page():
    # A page someone navigated to, rather than a file that page asks for or a program's request
    return "text/html" in request.headers.get("Accept", "")

@app.before_request
def force_https():
    if not is_https_forced():
        return None
    if not request.url.startswith('http://'):
        return None
    # Onion addresses are encrypted already, and the certificate does not cover them
    if is_onion_request():
        return None
    if request.endpoint in HTTPS_FORCED_ALLOWED_ENDPOINTS:
        return None

    if is_https_available():
        # A browser is sent to the page that says why the link did not work. Going straight to the
        # address in HTTPS instead leaves a first-time visitor looking at the certificate warning
        # with nothing explaining it. Anything that is not a page still moves to HTTPS.
        if wants_html_page():
            return redirect("/https-is-forced", code=302)
        url = request.url.replace('http://', 'https://', 1)
        app.logger.info("Redirecting to HTTPS ({})".format(url))
        return redirect(url, code=302)

    # HTTPS is not up yet, which is normal early in boot. Show only the device status,
    # and keep reloading this same address so it moves to HTTPS once available.
    templateData = {
        "title": "Waiting for HTTPS",
        "status_text": HTTPS_WAIT_STATE_TEXT.get(get_mynode_status(), "Starting..."),
        "ssh_host": get_request_hostname(),
        "refresh_rate": 10,
        "ui_settings": read_ui_settings()
    }
    return render_template('https_wait.html', **templateData), 503


### Force Default Password Change
# Endpoints that stay reachable while the device is still using the default
# password. Everything else redirects to the change password page.
DEFAULT_PASSWORD_ALLOWED_ENDPOINTS = [
    "static",
    "page_login",
    "page_app_login",
    "page_logout",
    "page_https_info",
    "page_https_is_forced",
]

# Created by startup after its first USB driver check, which can reboot the device
USB_DRIVER_CHECKED_FILE = "/run/mynode/.usb_driver_checked"

@app.before_request
def block_default_password():
    # Users who are not logged in can only reach the login page anyway
    if not is_logged_in():
        return None

    if request.endpoint in DEFAULT_PASSWORD_ALLOWED_ENDPOINTS:
        return None

    if not is_using_default_password():
        return None

    # Wait to ask for the new password until the device can no longer reboot during startup
    if not os.path.isfile(USB_DRIVER_CHECKED_FILE) or is_shutting_down():
        templateData = {
            "title": "Starting",
            "header_text": "Starting...",
            "subheader_text": "",
            "refresh_rate": 5,
            "ui_settings": read_ui_settings()
        }
        return render_template('state.html', **templateData)

    if request.endpoint == "page_change_default_password":
        return None

    return redirect("/change-default-password")

@app.route("/change-default-password", methods=["GET","POST"])
def page_change_default_password():
    check_logged_in()

    # Nothing to do if the default password is no longer in use
    if not is_using_default_password():
        return redirect("/")

    templateData = {
        "title": "Set Password",
        "header_text": "Set Your Password",
        "password_requirements": PASSWORD_REQUIREMENTS_TEXT,
        "ui_settings": read_ui_settings()
    }

    if request.method == 'GET':
        return render_template('change_default_password.html', **templateData)

    p1 = request.form.get('password1')
    p2 = request.form.get('password2')
    if p1 == None or p2 == None or p1 != p2:
        flash("Passwords did not match!", category="error")
        return redirect("/change-default-password")

    is_valid, error_message = is_password_complex_enough(p1)
    if not is_valid:
        flash(error_message, category="error")
        return redirect("/change-default-password")

    # Change password
    if not set_admin_password(p1):
        flash("Error setting password - password was not changed", category="error")
        return redirect("/change-default-password")

    # Existing sessions are signed with the old key, so they stop being valid.
    # Re-establish this one so the person changing the password stays signed in.
    app.secret_key = rotate_flask_secret_key()
    session.clear()
    session["logged_in"] = True
    session.permanent = True

    flash("Password Updated!", category="message")
    return redirect("/")


### Flask Page Processing
@app.route("/")
def index():
    check_logged_in()
    status = get_mynode_status()

    # Time since startup began, leaving out a memory test that held it up
    uptime_in_seconds = get_system_uptime_in_seconds() - get_memory_test_seconds_this_boot()
    product_key_skipped = skipped_product_key()
    product_key_error = not is_valid_product_key()

    if status == STATE_UNKNOWN:
        templateData = {
            "title": "Error",
            "header_text": "Status Unknown",
            "subheader_text": "An error has occurred. You may want to reboot the device.",
            "ui_settings": read_ui_settings()
        }
        return render_template('state.html', **templateData)
    elif status == STATE_ROOTFS_READ_ONLY:
        templateData = {
            "title": "Error",
            "header_text": "OS Drive Error",
            "subheader_text": "The root filesystem is read only. Your SD card or USB thumbdrive may be corrupt.",
            "ui_settings": read_ui_settings()
        }
        return render_template('state.html', **templateData)
    elif status == STATE_HDD_READ_ONLY:
        templateData = {
            "title": "Error",
            "header_text": "Drive Error",
            "subheader_text": "The external drive filesystem is read only. Try rebooting the device.",
            "ui_settings": read_ui_settings()
        }
        return render_template('state.html', **templateData)
    elif status == STATE_MEMORY_TEST:
        templateData = {
            "title": "Testing Memory",
            "progress": get_manual_memtest_view(),
            "ui_settings": read_ui_settings()
        }
        return render_template('memory_test.html', **templateData)
    elif is_warning_present():
        warning = get_current_warning()
        templateData = {
            "title": "Warning",
            "header_text": "Warning",
            "subheader_text": get_warning_header(warning),
            "description_text": get_warning_description(warning),
            "warning_name": warning,
            "ui_settings": read_ui_settings()
        }
        return render_template('warning.html', **templateData)
    elif status == STATE_DRIVE_MISSING:
        # Drive may be getting repaired
        if is_drive_being_repaired():
            templateData = {
                "title": "Repairing Drive",
                "header_text": "Repairing Drive",
                "subheader_text": Markup("Drive is being checked and repaired...<br/><br/>This may take several hours."),
                "ui_settings": read_ui_settings()
            }
            return render_template('state.html', **templateData)

        templateData = {
            "title": "Looking for Drive",
            "header_text": "Looking for Drive",
            "subheader_text": "Please attach a drive to your MyNode",
            "ui_settings": read_ui_settings()
        }
        return render_template('state.html', **templateData)
    elif status == STATE_DRIVE_CONFIRM_FORMAT:
        if request.args.get('format'):
            touch("/run/mynode/format_ok")
            os.system("rm -f /home/bitcoin/.mynode/force_format_prompt")
            time.sleep(1)
            return redirect("/")

        templateData = {
            "title": "Confirm Drive Format",
            "ui_settings": read_ui_settings()
        }
        return render_template('confirm_drive_format.html', **templateData)
    elif status == STATE_DRIVE_FORMATTING:
        templateData = {
            "title": "Drive Formatting",
            "header_text": "Drive Formatting",
            "subheader_text": "MyNode is preparing the drive for use...",
            "ui_settings": read_ui_settings()
        }
        return render_template('state.html', **templateData)
    elif status == STATE_DRIVE_MOUNTED:
        templateData = {
            "title": "Starting",
            "header_text": "Starting...",
            "subheader_text": "Drive Mounted",
            "ui_settings": read_ui_settings()
        }
        return render_template('state.html', **templateData)
    elif status == STATE_CHOOSE_NETWORK:
        templateData = {
            "title": "Choose Network",
            "ui_settings": read_ui_settings()
        }
        return render_template('choose_network.html', **templateData)
    elif status == STATE_DOCKER_RESET:
        templateData = {
            "title": "MyNode",
            "header_text": "Resetting Docker Data",
            "subheader_text": "This will take several minutes...",
            "ui_settings": read_ui_settings()
        }
        return render_template('reboot.html', **templateData)
    elif status == STATE_DRIVE_FULL:
        message = Markup("Your drive is full!<br/><br/>"
                         "<p style='font-size: 16px; width: 800px; margin: auto;'>"
                         "To prevent corrupting any data, your device has stopped running most apps until more free space is available. "
                         "Please free up some space or attach a larger drive.<br/><br/>"
                         "To move to larger drive, try the <a href='/settings#clone_tool'>Clone Tool</a>."
                         "</p>")
        templateData = {
            "title": "Drive Full",
            "header_text": "Drive Full",
            "subheader_text": message,
            "ui_settings": read_ui_settings()
        }
        return render_template('state.html', **templateData)
    elif status == STATE_DRIVE_CLONE:
        clone_state = get_clone_state()
        log_message("CLONE_STATE")
        log_message(clone_state)
        if clone_state == CLONE_STATE_DETECTING:
            templateData = {
                "title": "Clone Tool",
                "header_text": "Cloning Tool",
                "subheader_text": Markup("Detecting Drives..."),
                "ui_settings": read_ui_settings(),
                "refresh_rate": 10
            }
            return render_template('state.html', **templateData)
        elif clone_state == CLONE_STATE_ERROR:
            # Error is being cleared
            if request.args.get('clone_clear_error'):
                os.system("rm /run/mynode/.clone_error")
                time.sleep(3)
                return redirect("/")

            # Show Error
            error = get_clone_error()
            msg = Markup("Clone Error<br/><br/>{}<br/><br/><br/>"
                         "<a class='ui-button ui-widget ui-corner-all mynode_button_small' style='width: 120px;' href='/?clone_clear_error=1'>Try Again</a>"
                         "<br/><br/>"
                         "<a class='ui-button ui-widget ui-corner-all mynode_button_small' style='width: 120px;' href='/settings/reboot-device'>Exit Clone Tool</a>").format(error)
            templateData = {
                "title": "Clone Tool",
                "header_text": "Cloning Tool",
                "subheader_text": msg,
                "ui_settings": read_ui_settings(),
                "refresh_rate": 10
            }
            return render_template('state.html', **templateData)
        elif clone_state == CLONE_STATE_NEED_CONFIRM:
            # Clone was confirmed
            if request.args.get('clone_confirm'):
                touch("/run/mynode/.clone_confirm")
                time.sleep(3)
                return redirect("/")
            if request.args.get('clone_rescan'):
                touch("/run/mynode/.clone_rescan")
                time.sleep(3)
                return redirect("/")

            source_drive = get_clone_source_drive()
            target_drive = get_clone_target_drive()
            target_drive_has_mynode = get_clone_target_drive_has_mynode()
            source_drive_info = get_drive_info(source_drive)
            target_drive_info = get_drive_info(target_drive)
            templateData = {
                "title": "Clone Tool",
                "header_text": "Cloning Tool",
                "target_drive_has_mynode": target_drive_has_mynode,
                "source_drive_info": source_drive_info,
                "target_drive_info": target_drive_info,
                "ui_settings": read_ui_settings(),
            }
            return render_template('clone_confirm.html', **templateData)
        elif clone_state == CLONE_STATE_IN_PROGRESS:
            progress = get_clone_progress()
            templateData = {
                "title": "Clone Tool",
                "header_text": "Cloning Tool",
                "subheader_text": Markup("Cloning...<br/><br/>") + Markup("<br/>").join(progress.split("\n")),
                "ui_settings": read_ui_settings(),
                "refresh_rate": 5
            }
            return render_template('state.html', **templateData)
        elif clone_state == CLONE_STATE_COMPLETE:
            templateData = {
                "title": "Clone Tool",
                "header_text": "Cloning Tool",
                "subheader_text": Markup("Clone Complete!"),
                "ui_settings": read_ui_settings(),
            }
            return render_template('clone_complete.html', **templateData)
        else:
            templateData = {
                "title": "Clone Tool",
                "header_text": "Cloning Tool",
                "subheader_text": "Unknown Clone State: " + clone_state,
                "ui_settings": read_ui_settings()
            }
            return render_template('state.html', **templateData)
    elif not has_product_key() and not skipped_product_key():
        # Show product key page if key not set
        return redirect("/product-key")
    elif status == STATE_UPGRADING:
        templateData = {
            "title": "Upgrading",
            "header_text": "Upgrading...",
            "subheader_text": "This may take a while...",
            "refresh_rate": 120,
            "ui_settings": read_ui_settings()
        }
        return render_template('state.html', **templateData)
    elif status == STATE_SHUTTING_DOWN or is_shutting_down():
        return redirect("/rebooting")
    elif status == STATE_STABLE:
        bitcoin_status_code = get_service_status_code("bitcoin")
        bitcoin_status_color = "red"
        lnd_status_color = "red"
        lnd_ready = is_lnd_ready()
        electrs_active = is_electrs_active()
        bitcoin_status = "Inactive"
        lnd_status = "Inactive"
        current_block = 1234

        if not get_has_updated_btc_info() or uptime_in_seconds < 180:
            error_message = ""
            if bitcoin_status_code != 0 and uptime_in_seconds > 600:
                error_message = "Bitcoin has experienced an error. Please check the Bitcoin log on the status page."
            templateData = {
                "title": "Starting",
                "header_text": "Starting...",
                "subheader_text": Markup("Launching MyNode Services<div class='small_message'>{}</div>").format(get_message(include_funny=True)),
                "error_message": Markup("{}<br/><br/>").format(error_message),
                "ui_settings": read_ui_settings()
            }
            return render_template('state.html', **templateData)

        # Display sync info if not synced
        if not is_bitcoin_synced():
            templateData = {
                "title": "Sync",
                "header_text": "Bitcoin Blockchain",
                "sync": get_bitcoin_sync_display(),
                "message": get_message(include_funny=True),
                "ui_settings": read_ui_settings()
            }
            return render_template('syncing.html', **templateData)

        # Find bitcoid status
        if bitcoin_status_code != 0:
            bitcoin_status_color = "red"
        else:
            bitcoin_status_color = "yellow" if is_bitcoin_stuck() else "green"
            bitcoin_status = get_bitcoin_status()
            current_block = get_mynode_block_height()

        # Find lnd status
        lnd_status = get_lnd_status()
        lnd_status_color = get_lnd_status_color()

        # Find drive / SD card usage
        os_drive_usage = get_os_drive_usage()
        data_drive_usage = get_data_drive_usage()
        low_drive_space_error = False
        low_os_drive_space_error = False
        if int(re.sub("[^0-9]", "", data_drive_usage)) >= 95:
            low_drive_space_error = True
        if int(re.sub("[^0-9]", "", os_drive_usage)) >= 95:
            low_os_drive_space_error = True

        # Check for new version of software
        upgrade_available = False
        current = get_current_version()
        latest = get_latest_version()
        if current != "0.0" and latest != "0.0" and current != latest:
            upgrade_available = True

        # Refresh rate
        refresh_rate = 3600 * 24
        if bitcoin_status_color == "red" or lnd_status_color == "red":
            refresh_rate = 60
        elif bitcoin_status_color == "yellow" or lnd_status_color == "yellow":
            refresh_rate = 120

        templateData = {
            "title": "Home",
            "refresh_rate": refresh_rate,
            "config": CONFIG,
            "apps": get_all_applications(order_by="homepage"),
            "bitcoin_status_color": bitcoin_status_color,
            "bitcoin_status": bitcoin_status,
            "current_block": current_block,
            "bitcoin_peer_count": get_bitcoin_peer_count(),
            "bitcoin_difficulty": get_bitcoin_difficulty(),
            "bitcoin_mempool_size": get_bitcoin_mempool_info()["display_bytes"],
            "bitcoin_version": get_bitcoin_version(),
            "lnd_status_color": lnd_status_color,
            "lnd_status": lnd_status,
            "lnd_ready": lnd_ready,
            "lnd_peer_count": get_lightning_peer_count(),
            "lnd_channel_count": get_lightning_channel_count(),
            "lnd_balance_info": get_lightning_balance_info(),
            "lnd_wallet_exists": lnd_wallet_exists(),
            "lnd_version": get_lnd_version(),
            "lnd_deposit_address": get_lnd_deposit_address(),
            "lnd_transactions": get_lightning_transactions(),
            "lnd_payments_and_invoices": get_lightning_payments_and_invoices(),
            "lnd_tx_display_limit": 6,
            "lnd_channels": get_lightning_channels(),
            "electrs_active": electrs_active,
            "btcpayserver_onion": get_onion_url_btcpay(),
            "is_testnet_enabled": is_testnet_enabled(),
            "is_installing_docker_images": is_installing_docker_images(),
            "is_device_from_reseller": is_device_from_reseller(),
            "is_expiration_warning_dismissed": is_expiration_warning_dismissed(),
            "check_in_data": get_check_in_data(),
            "product_key_skipped": product_key_skipped,
            "product_key_error": product_key_error,
            "premium_plus_has_access_token": has_premium_plus_token(),
            "premium_plus_is_connected": get_premium_plus_is_connected(),
            "fsck_error": has_fsck_error(),
            "fsck_results": get_fsck_results(),
            "full_fsck_notice": has_full_fsck_notice(),
            "full_fsck_results": get_full_fsck_results(),
            "full_fsck_summary": get_full_fsck_summary(),
            "sd_rw_error": has_sd_rw_error(),
            "data_drive_usage": data_drive_usage,
            "os_drive_usage": os_drive_usage,
            "low_drive_space_error": low_drive_space_error,
            "low_os_drive_space_error": low_os_drive_space_error,
            "usb_error": has_usb_error(),
            "show_32_bit_warning": show_32_bit_warning(),
            "show_old_debian_warning": show_old_debian_warning(),
            "debian_version": get_debian_version(),
            "os_release_upgrade": get_os_release_upgrade_info(),
            "show_old_tor_warning": show_old_tor_warning(),
            "tor_version": get_tor_version(),
            "show_kernel_cve_warning": show_kernel_cve_warning(),
            "kernel_version": get_kernel_version_string(),
            "kernel_cve_fixed_version": get_cve_2026_98432_fixed_kernel_version(),
            "kernel_cve_mitigated_device": is_kernel_cve_mitigated_device(),
            "show_reboot_required_notice": show_reboot_required_notice(),
            "show_kernel_update_notice": show_kernel_update_notice(),
            "kernel_update_version": get_kernel_update_version_string(),
            "node_version_warning": get_node_version_warning(),
            "node_version": get_node_version(),
            "notifications": get_active_notifications(),
            "homepage_refresh_id": get_homepage_refresh_id(),
            "usb_extras": get_usb_extras(),
            "cpu_usage": get_cpu_usage(),
            "ram_usage": get_ram_usage(),
            "swap_usage": get_swap_usage(),
            "device_temp": get_device_temp(),
            "upgrade_available": upgrade_available,
            "health_summary": get_health_summary(get_health_checks(max_age=HEALTH_CHECKS_HOME_MAX_AGE)),
            "auto_upgrade": get_auto_upgrade_status(),
            "set_timezone_from_browser": should_set_timezone_from_browser(),
            "show_https_warning": is_plaintext_request() and not is_https_warning_hidden(),
            "hide_password_warning": settings_file_exists("hide_password_warning"),
            "has_changed_password": has_changed_password(),
            "ui_settings": read_ui_settings()
        }
        return render_template('main.html', **templateData)
    else:
        templateData = {
            "title": "Error",
            "header_text": "Error",
            "subheader_text": "Unknown State ("+status+"). Please restart your MyNode.",
            "ui_settings": read_ui_settings()
        }
        return render_template('state.html', **templateData)

@app.route("/product-key", methods=['GET','POST'])
def page_product_key():
    check_logged_in()

    # If get, just display page
    if request.method == 'GET':
        # Check if recheck was specified
        if request.args.get("recheck"):
            recheck_product_key()
            flash("Your key will be re-checked shortly...", category="message")
            return redirect("/")
        else:
            templateData = {
                "title": "Product Key",
                "header_text": "Product Key",
                "ui_settings": read_ui_settings()
            }
            return render_template('product_key.html', **templateData)
    elif request.method == 'POST':
        skip = request.form.get('pk_skip')
        submit = request.form.get('pk_submit')
        product_key = request.form.get('product_key')

        # Skip product key, redirect to home page
        # Community edition was chosen!
        if skip != None:
            delete_product_key_error()
            set_skipped_product_key()
            return redirect("/")
        
        # Save product key
        if submit != None and product_key != None:
            if not save_product_key(product_key):
                flash("Invalid product key", category="error")
                return redirect("/product-key")

            unset_skipped_product_key()
            delete_product_key_error()

            t = Timer(1.0, restart_check_in)
            t.start()

            return redirect("/")

        return "Error"

@app.route("/ignore-warning")
def page_ignore_warning():
    check_logged_in()
    if request.method == 'GET':
        warning = request.args.get('warning')
        skip_warning(warning)
    return redirect("/")

# Return page must be a local path
def get_safe_return_page(return_page):
    # Normalize the same way a URL parser would before checking it
    return_page = return_page.translate({9: None, 10: None, 13: None})
    if not return_page.startswith("/"):
        return "/"
    if return_page.startswith("//") or return_page.startswith("/\\"):
        return "/"
    return return_page

@app.route("/toggle-enabled")
def page_toggle_app():
    check_logged_in()

    return_page = "/"
    if request.args.get("return_page"):
        return_page = get_safe_return_page(request.args.get("return_page"))

    # Check application specified
    if not request.args.get("app"):
        flash("No application specified", category="error")
        return redirect(return_page)
    
    # Check application name is valid
    app_short_name = request.args.get("app")
    if not is_application_valid(app_short_name):
        flash("Application is invalid", category="error")
        return redirect(return_page)

    # Toggle enabled/disabled
    if is_service_enabled(app_short_name):
        disable_service(app_short_name)
    else:
        block_reason = get_app_block_reason(app_short_name)
        if block_reason != "":
            flash("{} can't be enabled: {}".format(get_application(app_short_name)["name"], block_reason), category="error")
            return redirect(return_page)
        enable_service(app_short_name)
    return redirect(return_page)

@app.route("/clear-fsck-error")
def page_clear_fsck_error():
    check_logged_in()
    clear_fsck_error()
    return redirect("/")

@app.route("/clear-full-fsck-notice")
def page_clear_full_fsck_notice():
    check_logged_in()
    clear_full_fsck_notice()
    clear_fsck_error()
    return redirect("/")

@app.route("/clear-32-bit-warning")
def page_clear_32_bit_warning():
    check_logged_in()
    hide_32_bit_warning()
    return redirect("/")

@app.route("/clear-old-debian-warning")
def page_clear_old_debian_warning():
    check_logged_in()
    hide_old_debian_warning()
    return redirect("/")

@app.route("/clear-https-warning")
def page_clear_https_warning():
    check_logged_in()
    hide_https_warning()
    return redirect("/")

@app.route("/clear-old-tor-warning")
def page_clear_old_tor_warning():
    check_logged_in()
    hide_old_tor_warning()
    return redirect("/")

@app.route("/clear-kernel-cve-warning")
def page_clear_kernel_cve_warning():
    check_logged_in()
    hide_kernel_cve_warning()
    return redirect("/")

@app.route("/clear-reboot-required-notice")
def page_clear_reboot_required_notice():
    check_logged_in()
    hide_reboot_required_notice()
    return redirect("/")

@app.route("/clear-kernel-update-notice")
def page_clear_kernel_update_notice():
    check_logged_in()
    hide_kernel_update_notice()
    return redirect("/")

@app.route("/dismiss-expiration-warning")
def page_dismiss_expiration_warning():
    check_logged_in()
    dismiss_expiration_warning()
    return redirect("/")

@app.route("/dismiss-notification")
def page_dismiss_notification():
    check_logged_in()
    notification_id = request.args.get("id", "")
    version = request.args.get("version", "")
    dismiss_notification(notification_id, version)
    return redirect("/")

def get_session_login_ports():
    # Ports of the nginx servers in front of apps that use the web UI login, with their scheme
    ports = {}
    for conf_file in glob.glob("/etc/nginx/sites-enabled/*.conf"):
        try:
            with open(conf_file) as f:
                conf = f.read()
        except Exception:
            continue
        if "mynode_session_auth.conf" in conf:
            for m in re.finditer(r"^\s*listen\s+(?:\S+:)?(\d+)\b(.*)", conf, re.MULTILINE):
                ports[m.group(1)] = "https" if "ssl" in m.group(2).split("#")[0] else "http"
    return ports

# Services behind the web UI login that are not in the app list, by port
LOGIN_BUILTIN_APP_NAMES = {
    "8443": "Lightning Terminal",
    "61208": "Glances",
    "61209": "Glances",
}
for opendime_port in range(8010, 8020):
    LOGIN_BUILTIN_APP_NAMES[str(opendime_port)] = "Opendime"

def get_login_app_name(app_port):
    # The app the user is logging in to open, for the app login page
    if app_port == "":
        return ""
    if app_port in LOGIN_BUILTIN_APP_NAMES:
        return LOGIN_BUILTIN_APP_NAMES[app_port]
    for app in get_all_applications():
        if app_port in [str(app.get("http_port")), str(app.get("https_port"))]:
            return app["name"]
    return ""

# Onion addresses of services that are not in the app list, by port
BUILTIN_APP_ONIONS = {
    "8443": ("https", "lit"),
    "61208": ("http", "glances"),
    "61209": ("https", "glances"),
    "62601": ("http", "obwatcher"),
    "62602": ("https", "obwatcher"),
}

def get_app_onion_url(app_port):
    # The app behind this port, on its own onion address, or "" when it has none
    scheme, onion = "", ""
    if app_port in BUILTIN_APP_ONIONS:
        scheme, service = BUILTIN_APP_ONIONS[app_port]
        onion = get_onion_url_for_service(service)
    else:
        for app in get_all_applications():
            if app_port in [str(app.get("http_port")), str(app.get("https_port"))]:
                scheme = "https" if app_port == str(app.get("https_port")) else "http"
                onion = app["tor_address"]
                break
    return "{}://{}".format(scheme, onion) if onion.endswith(".onion") else ""

# The HTTPS port of the same nginx server, for the services above that are not in the app list
LOGIN_BUILTIN_HTTPS_PORTS = {
    "5010": "5011",
    "61208": "61209",
}
# Each Opendime slot gets an HTTP port and the next one for HTTPS (mynode_usb_extras.py)
for opendime_port in range(8010, 8020, 2):
    LOGIN_BUILTIN_HTTPS_PORTS[str(opendime_port)] = str(opendime_port + 1)

def get_login_https_port(app_port):
    # The HTTPS port in front of the same app, read from the app's own definition so apps added
    # later need no change here
    if app_port in LOGIN_BUILTIN_HTTPS_PORTS:
        return LOGIN_BUILTIN_HTTPS_PORTS[app_port]
    for app in get_all_applications():
        if app_port == str(app.get("http_port")) and app.get("https_port") not in [None, ""]:
            return str(app["https_port"])
    return ""

def is_app_login_skipped(app_port):
    # The owner can turn off the MyNode login for some apps that have their own. That counts on the
    # local network only, not over Tor or from the internet.
    if app_port == "" or is_onion_request() or not is_client_on_local_network():
        return False
    builtin_name = BUILTIN_APP_ONIONS.get(app_port, ("", ""))[1]
    for app in get_applications_list():
        if app["short_name"] == builtin_name or app_port in [str(app.get("http_port")), str(app.get("https_port"))]:
            return is_app_login_turned_off(app)
    return False

def get_url_on_this_host(scheme, port, path):
    # The name or address this request used, on another port
    host = get_request_hostname()
    if ":" in host:
        host = "[" + host + "]"
    return "{}://{}{}{}".format(scheme, host, ":" + port if port else "", path)

def get_login_next_page(source, app_port):
    next_page = get_safe_return_page(source.get("next", "") or "/")
    return next_page if len(next_page) <= 2048 and not is_opened_at_start_page(app_port) else "/"

def is_opened_at_start_page(app_port):
    # Apps with "links": false in their nginx setting
    for app in get_all_applications():
        if app_port != "" and app_port in [str(app.get("http_port")), str(app.get("https_port"))]:
            settings = app.get("nginx")
            return isinstance(settings, dict) and settings.get("links", True) == False
    return False

def get_login_return_url(app_port, next_page):
    # The app a login leads back to, on this same host, or "" when it is not for an app. Ports share
    # the session cookie, but a login over HTTPS counts only on HTTPS ports. Onion addresses do not
    # share it, so apps there have their own login page.
    ports = get_session_login_ports()
    if app_port not in ports or is_onion_request():
        return ""
    if is_encrypted_request() and ports[app_port] == "http":
        app_port = get_login_https_port(app_port)
        if app_port not in ports:
            return ""
    return get_url_on_this_host(ports[app_port], app_port, next_page)

@app.route("/login", methods=["GET","POST"])
def page_login():
    # An app without a session leads here with its port and the page to return to
    source = request.args if request.method == 'GET' else request.form
    app_port = source.get("app", "")
    next_page = get_login_next_page(source, app_port)
    return_url = get_login_return_url(app_port, next_page)
    if return_url != "":
        g.csp_form_action = " " + urllib.parse.urljoin(return_url, "/")

    if request.method == 'POST' and not login(request.form.get('password')):
        flash(get_login_error_message(), category="error")
        return redirect(url_for("page_login", app=app_port, next=next_page) if return_url != "" else "/login")

    if request.method == 'GET' and return_url != "" and is_https_forced() and \
            get_session_login_ports()[app_port] == "http" and is_app_login_skipped(app_port):
        # Here only because HTTPS is forced, and return_url is the app's HTTPS port
        return redirect(return_url)

    if request.method == 'POST' or (return_url != "" and is_logged_in()):
        # Apps refuse the session until the default password is changed, which the home page asks for
        return redirect(return_url if return_url != "" and not is_using_default_password() else "/")

    templateData = {
        "has_changed_password": has_changed_password(),
        "app_name": get_login_app_name(app_port) if return_url != "" else "",
        "login_app": app_port if return_url != "" else "",
        "login_next": next_page,
        "ui_settings": read_ui_settings()
    }
    return render_template('login.html', **templateData)

def get_app_ports(app_port):
    # Both ports of the app, as its onion address has one session for HTTP and HTTPS
    pairs = list(LOGIN_BUILTIN_HTTPS_PORTS.items())
    pairs += [(str(app.get("http_port")), str(app.get("https_port"))) for app in get_all_applications()]
    for pair in pairs:
        if app_port in pair:
            return list(pair)
    return [app_port]

# Where the buttons that open an app lead over Tor, as every app has an onion address of its own. The
# token logs in to that app. It is made here, so a page can stay open for any time before the click.
@app.route("/open-app/<app_port>")
def page_open_app(app_port):
    check_logged_in()
    app_url = get_app_onion_url(app_port)
    if app_url == "":
        flash("This app has no onion address", category="error")
        return redirect("/")
    next_page = get_login_next_page(request.args, app_port)
    if app_port in get_session_login_ports():
        query = urllib.parse.urlencode({"token": make_tor_access_token(app_port), "next": next_page})
        next_page = "/mynode_ui/login?" + query
    response = redirect(app_url + next_page)
    response.headers["Referrer-Policy"] = "no-referrer"
    return response

# Login for apps behind the web UI login. nginx serves this path on each app's own port and onion, and
# no app uses it. It leads to the login page above, which returns to the app. Over an onion address,
# where the web UI's session does not count, it is a login page for the Tor access password.
@app.route("/mynode_ui/login", methods=["GET","POST"])
def page_app_login():
    # Set by nginx in front of the app. Not offered on the web UI's own ports.
    app_port = request.headers.get("X-MyNode-App-Port", "")
    if app_port not in get_session_login_ports():
        return "Not found", 404
    next_page = get_login_next_page(request.args if request.method == 'GET' else request.form, app_port)

    if not is_onion_request():
        # The shared proxy params always say https, so nginx passes this page the real scheme
        scheme = "https" if is_https_forced() else request.headers.get("X-MyNode-Client-Scheme", "https")
        query = urllib.parse.urlencode({"app": app_port, "next": next_page})
        return redirect(get_url_on_this_host(scheme, "", "/login?" + query))

    templateData = {
        "app_name": get_login_app_name(app_port),
        "login_next": next_page,
        "ui_settings": read_ui_settings()
    }

    if request.method == 'POST':
        if not is_tor_access_password_valid(request.form.get('password')):
            flash("Invalid Tor Access Password", category="error")
            return redirect(url_for("page_app_login", next=next_page))
        start_tor_access(get_app_ports(app_port))

    if is_tor_access_token_valid(request.args.get("token", ""), app_port):
        start_tor_access(get_app_ports(app_port))
        # A page rather than a redirect: the browser holds back the new cookie for as long as it
        # follows a link from another site, and sends it with what this page opens
        return render_template('app_open.html', **templateData)

    if is_logged_in() or has_tor_access(app_port):
        return redirect(next_page)
    return render_template('app_login.html', **templateData)

@app.route("/logout")
def page_logout():
    logout()
    response = redirect("/")
    # The session clears the cookie for this connection itself. Clear the other name as well, so one
    # logout ends both where the browser takes it - an http response cannot touch a Secure cookie.
    current_name = app.session_interface.get_cookie_name(app)
    for name in SESSION_COOKIE_NAMES:
        if name == current_name:
            continue
        response.delete_cookie(name,
                               path=app.config["SESSION_COOKIE_PATH"] or "/",
                               domain=get_session_cookie_domain(),
                               secure=(name == SESSION_COOKIE_NAME_ENCRYPTED),
                               httponly=True,
                               samesite=app.config["SESSION_COOKIE_SAMESITE"])
    return response

def is_app_request_from_other_page():
    # Other pages may link to an app and lead back to it after a login, which opens it in the whole
    # window. Everything else in an app is for the app's own pages.
    origin = request.headers.get("Origin")
    site = request.headers.get("Sec-Fetch-Site")
    if site != None:
        # This check is always a GET. A form that is sent opens a page too, but names its origin.
        opens_app = request.headers.get("Sec-Fetch-Mode") == "navigate" and \
                    request.headers.get("Sec-Fetch-Dest", "document") == "document" and origin == None
        return site not in ["same-origin", "none"] and not opens_app
    # Browsers leave that header out over plain HTTP. They still name the origin of a form that is
    # sent, of a WebSocket, and of a script that wants to read the answer.
    return origin != None and urllib.parse.urlparse(origin).netloc.lower() != request.host.lower()

def is_app_request_from_own_page():
    origin = request.headers.get("Origin")
    site = request.headers.get("Sec-Fetch-Site")
    if site == "same-origin":
        return True
    if site != None and origin == None:
        return False
    # Over plain HTTP, browsers name the page a request comes from, unless that page hides it
    source = origin if origin != None else request.headers.get("Referer", "")
    return urllib.parse.urlparse(source).netloc.lower() == request.host.lower()

# Answers nginx auth_request checks for apps that share the web UI login
@app.route("/auth/check")
def page_auth_check():
    # Before the login, as a 401 would lead a logged in browser back here
    if is_app_request_from_other_page():
        return "", 403
    # nginx asks this as https so the forced-HTTPS redirect stays out of a subrequest, so the check
    # looks at the client's own connection itself. While HTTPS is forced, a session is not accepted
    # on a plaintext one; the login page the 401 leads to moves the browser onto HTTPS.
    if is_https_forced() and is_plaintext_request():
        return "", 401
    app_port = request.headers.get("X-MyNode-App-Port", "")
    if request.headers.get("X-MyNode-App-Uri") != "/" and not is_app_request_from_own_page() and is_opened_at_start_page(app_port):
        # The login page leads to the start page of this app
        return "", 401
    if is_logged_in() or (is_onion_request() and has_tor_access(app_port)):
        return "", 204
    if is_app_login_skipped(app_port):
        return "", 204
    return "", 401

@app.route("/about")
def page_about():
    check_logged_in()
    templateData = {"ui_settings": read_ui_settings()}
    return render_template('about.html', **templateData)

@app.route("/help")
def page_help():
    check_logged_in()
    templateData = {"ui_settings": read_ui_settings()}
    return render_template('help.html', **templateData)

@app.route("/https-info")
def page_https_info():
    # No login check - this page explains how to reach the node over HTTPS and
    # must work before a user is able to log in
    templateData = {
        "is_https": request.is_secure,
        "is_onion": is_onion_request(),
        "is_https_forced": is_https_forced(),
        "is_logged_in": is_logged_in(),
        "https_url": get_https_url(),
        "ca_info": get_https_ca_info(),
        "ui_settings": read_ui_settings()
    }
    return render_template('https_info.html', **templateData)

def get_https_url():
    # The interface's HTTPS address for the name this request used. An onion address needs no HTTPS.
    hostname = get_request_hostname()
    if ":" in hostname:
        hostname = "[{}]".format(hostname)
    return "{}://{}/".format("http" if is_onion_request() else "https", hostname)

@app.route("/https-is-forced")
def page_https_is_forced():
    # No login check - this page is where an http:// link lands while HTTPS is forced, and it has
    # to work before anyone can log in. It is served over that same plain connection on purpose.
    templateData = {
        "title": "HTTPS Required",
        "https_url": get_https_url(),
        "is_https": False,
        "is_https_forced": True,
        "is_logged_in": False,
        "ca_info": get_https_ca_info(),
        "ui_settings": read_ui_settings()
    }
    return render_template('https_is_forced.html', **templateData)

@app.route("/rebooting")
def page_rebooting():
    check_logged_in()
    
    # Show that device is rebooting and use JS to refresh once back online
    templateData = {
        "title": "Rebooting",
        "header_text": "Restarting",
        "subheader_text": "This will take several minutes...",
        "ui_settings": read_ui_settings()
    }
    return render_template('reboot.html', **templateData)

## Error handlers
@app.errorhandler(404)
def not_found_error(error):
    templateData = {
        "title": "404 Error",
        "header_text": "Page not found",
        "subheader_text": "Click on the MyNode logo to reach the home page",
        "ui_settings": read_ui_settings()
    }
    return render_template('state.html', **templateData), 404

@app.errorhandler(500)
def internal_error(error):
    templateData = {
        "title": "500 Error",
        "header_text": "Internal server error",
        "subheader_text": "If you were manually upgrading MyNode, please try again.",
        "ui_settings": read_ui_settings()
    }
    return render_template('state.html', **templateData), 500

# Endpoints that may be entered from another site. A top-level navigation to one of
# these only displays a page to the user, so allowing them keeps ordinary links and
# bookmarks working. Everything else is reachable only from the interface itself.
CROSS_SITE_ENTRY_ENDPOINTS = set([
    "static",
    "index",
    "mynode_settings.page_settings",
    "page_login",
    "page_app_login",
    "page_logout",
    "page_https_info",
    "page_https_is_forced",
    # Only reports whether the session is logged in, for nginx in front of apps on
    # other ports. Over plain HTTP those arrive with a Referer from the main UI port.
    "page_auth_check",
])

def get_request_site():
    # Returns "same-origin", "cross-site" or "unknown".
    # Modern browsers state the relationship directly. Our own pages moving between http:// and
    # https:// are another site too, so those moves lead to one of the endpoints above.
    fetch_site = request.headers.get("Sec-Fetch-Site")
    if fetch_site == "same-origin":
        return "same-origin"
    if fetch_site not in [None, "", "none"]:
        return "cross-site"

    # Otherwise compare what the browser claims as the origin against the host asked for.
    # Over plain HTTP browsers do not send Sec-Fetch-Site at all. Our apps on other ports
    # include the port, so they do not match - they have no need to drive the interface.
    for header_name in ["Origin", "Referer"]:
        value = request.headers.get(header_name)
        if value != None and value != "":
            if urllib.parse.urlparse(value).netloc != request.host:
                return "cross-site"
            return "same-origin"

    # "none" means no page started the request: a typed address, a bookmark, or a link opened
    # from another program. Like no header at all, it starts from the home page. Reloading or
    # going back to one of our pages keeps the Referer from our own page, checked above.
    return "unknown"

@app.before_request
def before_request():
    # Only the interface itself may drive the interface. The home page acts on some
    # query parameters, so only a plain link to it may come from elsewhere.
    if request.endpoint not in CROSS_SITE_ENTRY_ENDPOINTS or (request.endpoint == "index" and len(request.args) > 0):
        site = get_request_site()
        if site == "cross-site":
            app.logger.warning("Blocked cross-site request to {}".format(request.path))
            return "Cross-site requests are not allowed", 403
        if site == "unknown":
            # Start from the home page, the same as following a link in from elsewhere
            if request.method in ["GET", "HEAD"]:
                app.logger.info("Request to {} without origin, going to home page".format(request.path))
                return redirect("/")
            app.logger.warning("Blocked request without origin to {}".format(request.path))
            return "Cross-site requests are not allowed", 403

### Content Security Policy
# Scripts run only from our own files, or from inline <script> blocks that carry this
# response's nonce: <script nonce="{{ csp_nonce() }}">. Inline event handlers (onclick=...)
# never run; attach handlers with .on() in a script instead.
# Forms lead back to the interface, and the login page's also to the app it was opened for.
CSP_ENFORCED = True
CSP_POLICY = "; ".join([
    "default-src 'self'",
    "script-src 'self' 'nonce-{nonce}'",
    "style-src 'self' 'unsafe-inline'",
    "img-src 'self' data:",
    "connect-src 'self' https://raw.githubusercontent.com https://www.mynodebtc.com",
    "object-src 'none'",
    "base-uri 'none'",
    "form-action 'self'{form_action}",
    "frame-ancestors 'none'",
])

def get_csp_nonce():
    if "csp_nonce" not in g:
        g.csp_nonce = secrets.token_urlsafe(16)
    return g.csp_nonce

@app.context_processor
def inject_csp_nonce():
    return {"csp_nonce": get_csp_nonce}

@app.context_processor
def inject_connection_info():
    # The login page on an app's own port cannot reach the interface with a relative link, so
    # the whole address is given here. HTTPS has its own port, which this page does not know.
    hostname = get_request_hostname()
    if ":" in hostname:
        hostname = "[{}]".format(hostname)
    return {
        "insecure_connection": is_insecure_request(),
        "https_info_url": "http://{}/https-info".format(hostname),
    }

@app.after_request
def set_response_headers(response):
    # The interface is never shown inside a frame, and files are used as the type we send
    response.headers['X-Frame-Options'] = 'DENY'
    response.headers['X-Content-Type-Options'] = 'nosniff'
    # Only our own pages are told which page a request comes from, unless a page decides otherwise
    response.headers.setdefault('Referrer-Policy', 'same-origin')

    csp_header = "Content-Security-Policy" if CSP_ENFORCED else "Content-Security-Policy-Report-Only"
    response.headers[csp_header] = CSP_POLICY.format(
        nonce=get_csp_nonce(), form_action=g.get("csp_form_action", ""))

    # Disable browser caching.
    # Static files keep Flask's own headers, so the browser keeps them and checks for
    # changes. Everything else - pages, downloads, generated images - is not stored.
    if request.endpoint == "static" and response.status_code in [200, 304]:
        return response
    response.headers['Cache-Control'] = 'no-store'
    return response

# DEPRECATED IN FLASK 2.3 - IF EVER NEEDED, LOOK HERE
# https://stackoverflow.com/questions/73570041/flask-deprecated-before-first-request-how-to-update
#@app.before_first_request
#def before_first_request():
#    app.logger.info("BEFORE_FIRST_REQUEST START")
#
#    # Need to do anything here?
#
#    app.logger.info("BEFORE_FIRST_REQUEST END")
    

def start_threads():
    global threads
    app.logger.info("STARTING THREADS")

    # Start threads
    btc_thread1 = BackgroundThread(update_bitcoin_main_info_thread, 60) # Restart after 60, thread manages timing
    btc_thread1.start()
    threads.append(btc_thread1)
    btc_thread2 = BackgroundThread(update_bitcoin_other_info_thread, 60)
    btc_thread2.start()
    threads.append(btc_thread2)
    electrs_info_thread = BackgroundThread(update_electrs_info_thread, 10) # Thread manages timing
    electrs_info_thread.start()
    threads.append(electrs_info_thread)
    lnd_thread = BackgroundThread(update_lnd_info_thread, 60)
    lnd_thread.start()
    threads.append(lnd_thread)
    price_thread = BackgroundThread(update_price_info_thread, 300)
    price_thread.start()
    threads.append(price_thread)
    drive_thread = BackgroundThread(update_device_info, 60)
    drive_thread.start()
    threads.append(drive_thread)
    public_ip_thread = BackgroundThread(find_public_ip, 60*60*12) # 12-hour repeat
    public_ip_thread.start()
    threads.append(public_ip_thread)
    dmesg_thread = BackgroundThread(monitor_dmesg, 60) # Runs forever, restart after 60 if it fails 
    dmesg_thread.start()
    threads.append(dmesg_thread)
    app_data_cache_thread = BackgroundThread(update_application_json_cache, 300)
    app_data_cache_thread.start()
    threads.append(app_data_cache_thread)
    service_status_thread = BackgroundThread(refresh_service_status_cache, 60)
    service_status_thread.start()
    threads.append(service_status_thread)
    kernel_update_thread = BackgroundThread(update_kernel_update_cache, 60*10)
    kernel_update_thread.start()
    threads.append(kernel_update_thread)

    app.logger.info("STARTED {} THREADS".format(len(threads)))

def stop_threads():
    global threads

    # Stop threads
    app.logger.info("STOPPING {} THREADS".format(len(threads)))
    for t in threads:
        app.logger.info("Killing {}".format(t.pid))
        os.kill(t.pid, signal.SIGKILL)

def stop_app():
    app.logger.info("STOP_APP START")

    stop_threads()

    # Shutdown Flask (if used)
    func = request.environ.get('werkzeug.server.shutdown')
    if func is None:
        raise RuntimeError('Not running with the Werkzeug Server')
    else:
        func()

    app.logger.info("STOP_APP END")

if __name__ == "__main__":

    # Handle signals
    signal.signal(signal.SIGTERM, on_shutdown)
    signal.signal(signal.SIGINT, on_shutdown)

    set_logger(app.logger)

    # Setup and start threads
    start_threads()

    try:
        app.run(host='0.0.0.0', port=80)
    except ServiceExit:
        # Stop background threads
        stop_app()

    app.logger.info("Service www exiting...")
