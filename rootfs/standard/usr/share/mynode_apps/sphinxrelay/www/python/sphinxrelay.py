from flask import Blueprint, render_template, redirect, flash
from user_management import check_logged_in
from device_info import read_ui_settings, get_onion_url_for_service, is_tor_remote_access_enabled
from application_info import get_application
from utilities import *
from systemctl_info import *
import time
import os

mynode_sphinxrelay = Blueprint('mynode_sphinxrelay',__name__)

### Functions
def reset_sphinxrelay():
    os.system("systemctl stop sphinxrelay")
    os.system("rm -rf /mnt/hdd/mynode/sphinxrelay/sphinx.db")
    os.system("rm -rf /opt/mynode/sphinxrelay/connection_string.txt")
    if is_service_enabled("sphinxrelay", force_refresh=True):
        os.system("systemctl restart --no-block sphinxrelay")


### Page functions (have prefix /app/<app name/)
@mynode_sphinxrelay.route("/info")
def sphinxrelay_page():
    check_logged_in()

    sphinxrelay_status = "Error"
    if get_service_status_code("sphinxrelay") == 0:
        sphinxrelay_status = "Running"

    # Load page
    templateData = {
        "title": "Sphinx Relay",
        "ui_settings": read_ui_settings(),
        "sphinxrelay_status": sphinxrelay_status,
        "is_tor_remote_access_enabled": is_tor_remote_access_enabled(),
        "sphinxrelay_onion_url": get_onion_url_for_service("sphinx"),
        "app": get_application("sphinxrelay"),
    }
    return render_template('/app/sphinxrelay/sphinxrelay.html', **templateData)

@mynode_sphinxrelay.route("/reset")
def sphinxrelay_reset_page():
    check_logged_in()

    reset_sphinxrelay()
    time.sleep(3)

    flash("Sphinx Relay Data Reset", category="message")
    return redirect("/app/sphinxrelay/info")
