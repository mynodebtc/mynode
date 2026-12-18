from flask import Blueprint, render_template, redirect
from user_management import check_logged_in
from enable_disable_functions import *
from device_info import *
from application_info import *
from systemctl_info import *
import subprocess
import os


mynode_ckbunker = Blueprint('mynode_ckbunker',__name__)


### Page functions (have prefix /app/<app name/)
@mynode_ckbunker.route("/info")
def ckbunker_page():
    check_logged_in()

    app = get_application("ckbunker")
    app_status = get_application_status("ckbunker")
    app_status_color = get_application_status_color("ckbunker")

    # Load page
    templateData = {
        "title": app["name"],
        "ui_settings": read_ui_settings(),
        "app_status": app_status,
        "app_status_color": app_status_color,
        "app_password_state": get_application_password_state("ckbunker"),
        "app": app
    }
    return render_template('/app/generic_app.html', **templateData)

