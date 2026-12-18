from flask import Blueprint, render_template, redirect
from user_management import check_logged_in
from enable_disable_functions import *
from device_info import *
from application_info import *
from systemctl_info import *
import subprocess
import os


mynode_wardenterminal = Blueprint('mynode_wardenterminal',__name__)


### Page functions (have prefix /app/<app name/)
@mynode_wardenterminal.route("/info")
def wardenterminal_page():
    check_logged_in()

    app = get_application("wardenterminal")
    app_status = get_application_status("wardenterminal")
    app_status_color = get_application_status_color("wardenterminal")

    # Load page
    templateData = {
        "title": app["name"],
        "ui_settings": read_ui_settings(),
        "app_status": app_status,
        "app_status_color": app_status_color,
        "app": app
    }
    return render_template('/app/generic_app.html', **templateData)

