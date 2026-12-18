from flask import Blueprint, render_template, redirect
from user_management import check_logged_in
from enable_disable_functions import *
from device_info import *
from application_info import *
from systemctl_info import *
import subprocess
import os


mynode_btcrpcexplorer = Blueprint('mynode_btcrpcexplorer',__name__)


### Page functions (have prefix /app/<app name/)
@mynode_btcrpcexplorer.route("/info")
def btcrpcexplorer_page():
    check_logged_in()

    app = get_application("btcrpcexplorer")
    app_status = get_application_status("btcrpcexplorer")
    app_status_color = get_application_status_color("btcrpcexplorer")

    # Load page
    templateData = {
        "title": app["name"],
        "ui_settings": read_ui_settings(),
        "app_status": app_status,
        "app_status_color": app_status_color,
        "app_password_state": get_application_password_state("btcrpcexplorer"),
        "app": app
    }
    return render_template('/app/generic_app.html', **templateData)

