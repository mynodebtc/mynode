from flask import Blueprint, render_template, session, abort, Markup, request, redirect, flash
from pprint import pprint, pformat
from bitcoin_info import *
from device_info import get_local_ip, skipped_product_key, get_onion_url_electrs, read_ui_settings, restart_electrs, is_testnet_enabled, is_tor_remote_access_enabled
from user_management import check_logged_in
from electrum_info import *
from application_info import get_application
import json
import time

mynode_electrum_server = Blueprint('mynode_electrum_server',__name__)


### Page functions
@mynode_electrum_server.route("/electrum-server")
def electrum_server_page():
    check_logged_in()

    # The indexed height is refreshed by update_electrs_info_thread every 60s. Do not query it
    # here - electrs v0.12+ only answers the Electrum RPC between index batches, so refreshing
    # on page load held the page for as long as a batch took (15s during a reindex).
    current_block = get_electrum_server_current_block()
    if current_block == None:
        current_block = "Unknown"
    status = get_electrs_status()
    db_size = get_electrs_db_size( is_testnet_enabled() )

    #server_url = get_local_ip() + ":50002:s"
    server_ip = get_local_ip()
    server_standard_port = "50001"
    server_secure_port = "50002"

    # Get IP URLs
    electrs_command = "./electrum -1 -s {}:50002:s".format(server_ip)

    # Get Onion URLs
    electrs_onion_hostname = get_onion_url_electrs()
    electrs_onion_command = "./electrum -1 -s {}:50002:s -p socks5:localhost:9050".format(electrs_onion_hostname)


    # Load page
    templateData = {
        "title": "Electrum Server",
        "port": 50002,
        "status": status,
        "db_size": db_size,
        "product_key_skipped": skipped_product_key(),
        "current_block": current_block,
        #"server_url": server_url,
        "server_ip": server_ip,
        "server_standard_port": server_standard_port,
        "server_secure_port": server_secure_port,
        "electrs_version": get_electrs_version(),
        "bitcoin_version_too_old": get_bitcoin_version_too_old_for_electrs(),
        "electrs_command": electrs_command,
        "is_tor_remote_access_enabled": is_tor_remote_access_enabled(),
        "electrs_onion_hostname": electrs_onion_hostname,
        "electrs_onion_command": electrs_onion_command,
        "app": get_application("electrs"),
        "ui_settings": read_ui_settings()
    }
    return render_template('electrum_server.html', **templateData)

@mynode_electrum_server.route("/restart-electrs")
def page_restart_electrs():
    check_logged_in()
    restart_electrs()
    flash("Restarting electrum server...", category="message")
    return redirect("/electrum-server")
