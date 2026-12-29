
from flask import Blueprint, render_template, redirect, jsonify, request, send_file, make_response, flash
from flask import current_app as app
from user_management import check_logged_in, is_admin_password_valid, get_admin_password_error
from bitcoin_info import *
from lightning_info import *
from electrum_info import *
from device_info import *
from thread_functions import *
from systemctl_info import *
from application_info import *
from drive_info import *
from price_info import *
from messages import *
from memtest_info import get_manual_memtest_view
if isPython3():
    from io import StringIO, BytesIO
else:
    import cStringIO
import json
import subprocess
import stat
import re
import os

mynode_api = Blueprint('mynode_api',__name__)

### API Helper Functions
def generate_api_json_response(data):
    json_data = jsonify(data)
    resp = make_response(json_data)

    # Don't cache API requests
    resp.headers['Cache-Control'] = 'no-cache, no-store, must-revalidate'
    resp.headers['Pragma'] = 'no-cache'
    resp.headers['Expires'] = '0'

    return resp

### Page functions
@mynode_api.route("/api/ping")
def api_ping():
    check_logged_in()

    data = {}
    data["status"] = get_mynode_status()
    data["uptime_seconds"] = get_system_uptime_in_seconds()
    return generate_api_json_response(data)

@mynode_api.route("/api/get_memtest_progress")
def api_get_memtest_progress():
    check_logged_in()

    data = get_manual_memtest_view()
    data["status"] = get_mynode_status()
    return generate_api_json_response(data)

@mynode_api.route("/api/get_bitcoin_info")
def api_get_bitcoin_info():
    check_logged_in()

    data = {}
    data["current_block"] = get_mynode_block_height()
    data["block_height"] = get_bitcoin_block_height()
    data["progress"] = get_bitcoin_sync_progress()
    data["peer_count"] = get_bitcoin_peer_count()
    #data["difficulty"] = get_bitcoin_difficulty() # Dont send difficulty, it causes errors in jsonify
    data["mempool_size"] = get_bitcoin_mempool_info()["display_bytes"]
    data["recommended_fees"] = get_bitcoin_recommended_fees()
    data["sync"] = get_bitcoin_sync_display()

    # Add blocks
    data["recent_blocks"] = None
    blocks = get_bitcoin_recent_blocks()
    if blocks != None:
        for b in blocks:
            # Remove TX list for faster processing
            b["tx"] = None
            # Remove difficulty since JSON can't parse large floats (???)
            b["difficulty"] = None
        data["recent_blocks"] = blocks

    #log_message("api_get_bitcoin_info data: "+json.dumps(data))
    return generate_api_json_response(data)

@mynode_api.route("/api/get_lightning_info")
def api_get_lightning_info():
    check_logged_in()

    data = {}
    data["peer_count"] = get_lightning_peer_count()
    data["channel_count"] = get_lightning_channel_count()
    data["lnd_ready"] = is_lnd_ready()
    data["balances"] = get_lightning_balance_info()
    data["channels"] = get_lightning_channels()
    data["transactions"] = get_lightning_transactions()
    data["payments_and_invoices"] = get_lightning_payments_and_invoices()

    return generate_api_json_response(data)

@mynode_api.route("/api/get_price_info")
def api_get_price_info():
    check_logged_in()

    data = {}
    data["price"] = get_latest_price()
    data["delta"] = get_price_diff_24hrs()
    data["direction"] = get_price_up_down_flat_24hrs()

    return generate_api_json_response(data)

@mynode_api.route("/api/get_service_status")
def api_get_service_status():
    check_logged_in()

    data = {}
    data["status"] = "gray"
    data["color"] = ""
    data["sso_token"] = ""

    service = request.args.get('service')
    if not is_application_valid(service):
        data["status"] = "unknown_service"
        return generate_api_json_response(data)

    # Try standard status API
    data["status"] = get_application_status(service)
    data["status_basic"] = get_service_status_basic_text(service)
    data["color"] = get_application_status_color(service)
    data["sso_token"] = get_application_sso_token(service)
    data["sso_token_enabled"] = get_application_sso_token_enabled(service)
    return generate_api_json_response(data)

@mynode_api.route("/api/get_app_info")
def api_get_app_info():
    check_logged_in()

    data = {}
    data["status"] = "ERROR"

    if request.args.get('app'):
        name = request.args.get('app')
        if is_application_valid(name):
            data = get_application( name )
        else:
            data["status"] = "INVALID APPLICATION"
    else:
        data = get_all_applications()

    return generate_api_json_response(data)

@mynode_api.route("/api/restart_app")
def api_restart_app():
    check_logged_in()

    app = request.args.get("app")
    if not app:
        return "NO_APP_SPECIFIED"
    if not is_application_valid(app):
        return "INVALID_APP_NAME"
    if not restart_application(app):
        return "ERROR"

    return "OK"

@mynode_api.route("/api/backup_data_folder")
def api_backup_data_folder():
    check_logged_in()

    app = request.args.get("app")
    if not app:
        return "NO_APP_SPECIFIED"
    if not is_application_valid(app):
        return "INVALID_APP_NAME"
    if not backup_data_folder(app):
        return "ERROR"
    return "OK"

@mynode_api.route("/api/restore_data_folder")
def api_restore_data_folder():
    check_logged_in()

    app = request.args.get("app")
    if not app:
        return "NO_APP_SPECIFIED"
    if not is_application_valid(app):
        return "INVALID_APP_NAME"
    if not restore_data_folder(app):
        return "ERROR"
    return "OK"

@mynode_api.route("/api/reset_data_folder", methods=["POST"])
def api_reset_data_folder():
    check_logged_in()

    app_name = request.form.get("app")
    if not is_application_valid(app_name) or not get_application(app_name)["data_manageable"]:
        flash("Invalid application", category="error")
        return redirect("/apps")
    pw = request.form.get("password")
    if not is_admin_password_valid(pw):
        flash(get_admin_password_error(), category="error")
        return redirect("/app/{}/info".format(app_name))
    if not reset_data_folder(app_name):
        flash("Error resetting app data", category="error")
    else:
        flash("App data reset", category="message")
    return redirect("/app/{}/info".format(app_name))

@mynode_api.route("/api/reveal_secret", methods=["POST"])
def api_reveal_secret():
    check_logged_in()

    pw = request.form.get("password")
    if not is_admin_password_valid(pw):
        return jsonify({"error": get_admin_password_error()})

    secret = request.form.get("secret")
    value = None
    if secret == "bitcoin_rpc_password":
        value = get_bitcoin_rpc_password()
    elif secret == "lit_password":
        value = get_lnd_lit_password()
    elif secret == "app_page_secret":
        value = get_application_page_secret(request.form.get("app"))
    elif secret == "app_password":
        app_name = request.form.get("app")
        if get_application_password_state(app_name) == "hidden":
            value = get_application_password(app_name)
    elif secret == "tor_access_password":
        value = get_tor_access_password()
    if not value:
        return jsonify({"error": "Not available"})
    return jsonify({"value": value})

@mynode_api.route("/api/get_device_info")
def api_get_device_info():
    check_logged_in()

    data = {}
    data["data_drive_usage"] = get_data_drive_usage()
    data["cpu"] = get_cpu_usage()
    data["ram"] = get_ram_usage()
    data["temp"] = get_device_temp()
    data["uptime"] = get_system_uptime()
    data["is_installing_docker_images"] = is_installing_docker_images()
    data["is_electrs_active"] = is_electrs_active()

    return generate_api_json_response(data)

@mynode_api.route("/api/get_homepage_refresh_id")
def api_get_homepage_refresh_id():
    check_logged_in()

    # Check for various states that would require a homepage reload
    if get_mynode_status() != STATE_STABLE:
        trigger_homepage_refresh()
    if not has_product_key() and not skipped_product_key():
        trigger_homepage_refresh()
    if not get_has_updated_btc_info():
        trigger_homepage_refresh()
    if not is_bitcoin_synced():
        trigger_homepage_refresh()

    data = {}
    data["refresh_id"] = str(get_homepage_refresh_id())

    return generate_api_json_response(data)

@mynode_api.route("/api/get_log")
def api_get_log():
    check_logged_in()

    data = {}
    data["log"] = "LOG MISSING"

    if not request.args.get("app"):
        data["log"] = "NO APP SPECIFIED"
        return generate_api_json_response(data)

    app_name = request.args.get("app")
    data["log"] = get_application_log(app_name)
    
    return generate_api_json_response(data)

@mynode_api.route("/api/get_qr_code_image")
def api_get_qr_code_image():
    check_logged_in()

    url = "ERROR_URL"
    if request.args.get("url"):
        url = request.args.get("url")
    
    if isPython3():
        img_buf = BytesIO()
        img = generate_qr_code(url)
        img.save(img_buf)
        img_buf.seek(0)
        return send_file(img_buf, mimetype='image/png')
    else:
        img_buf = cStringIO.StringIO()
        img = generate_qr_code(url)
        img.save(img_buf)
        img_buf.seek(0)
        return send_file(img_buf, mimetype='image/png')

@mynode_api.route("/api/get_message")
def api_get_message():
    check_logged_in()
    
    funny = False
    if request.args.get("funny"):
        funny = True
    
    data = {}
    data["message"] = get_message(funny)
    return generate_api_json_response(data)

@mynode_api.route("/api/toggle_setting")
def api_toggle_setting():
    check_logged_in()

    data = {}
    data["status"] = "unknown"

    if not request.args.get("setting"):
        data["status"] = "no_setting_specified"
        return generate_api_json_response(data)

    setting = request.args.get("setting")
    if setting == "pinned_bitcoin_details":
        toggle_ui_setting("pinned_bitcoin_details")
        data["status"] = "success"
    elif setting == "pinned_lightning_details":
        toggle_ui_setting("pinned_lightning_details")
        data["status"] = "success"
    else:
        data["status"] = "unknown_setting"
    
    return generate_api_json_response(data)

@mynode_api.route("/api/set_setting")
def api_set_setting():
    check_logged_in()

    data = {}
    data["status"] = "unknown"

    if not request.args.get("setting"):
        data["status"] = "no_setting_specified"
        return generate_api_json_response(data)
    if not request.args.get("value"):
        data["status"] = "no_value_specified"
        return generate_api_json_response(data)

    setting = request.args.get("setting")
    value = request.args.get("value")
    if setting == "format_filesystem_type":
        set_drive_filesystem_type(value)
        data["status"] = "success"
    else:
        data["status"] = "unknown_setting"
    
    return generate_api_json_response(data)

def get_benchmark_drive():
    drive = to_string( get_file_contents("/run/mynode/.mynode_drive") ).strip()
    # Rebuild the path from the base name so it can only ever point inside /dev
    path = "/dev/" + os.path.basename(drive)
    if path != drive:
        return None
    if not os.path.exists(path) or not stat.S_ISBLK(os.stat(path).st_mode):
        return None
    return path

@mynode_api.route("/api/get_drive_benchmark")
def api_get_drive_benchmark():
    check_logged_in()

    data = {}
    data["status"] = "error"
    data["data"] = "UNKNOWN"

    drive = get_benchmark_drive()
    if drive == None:
        data["data"] = "Drive not found"
        return generate_api_json_response(data)

    try:
        data["data"] = to_string(subprocess.check_output(["hdparm", "-Tt", drive]))
        data["status"] = "success"
    except Exception as e:
        data["data"] = str(e)
    return generate_api_json_response(data)

@mynode_api.route("/api/start_smart_test")
def api_start_smart_test():
    check_logged_in()

    start_smart_test()
    data = {}
    data["status"] = "success"
    return generate_api_json_response(data)

@mynode_api.route("/api/get_smart_test_status")
def api_get_smart_test_status():
    check_logged_in()

    results = get_smart_test_results()
    data = {}
    data["status"] = "success"
    data["running"] = is_smart_test_running()
    data["seconds_remaining"] = get_smart_test_seconds_remaining()
    data["percent_remaining"] = get_smart_test_percent_remaining()
    data["results"] = results
    data["summary"] = get_smart_test_summary(results)
    return generate_api_json_response(data)

@mynode_api.route("/api/get_usb_info")
def api_get_usb_info():
    check_logged_in()

    data = {}
    data["status"] = "error"
    data["data"] = "UNKNOWN"
    try:
        info = ""
        info += to_string(subprocess.check_output("lsusb", shell=True))
        info += "\n\n"
        info += to_string(subprocess.check_output("lsusb -t", shell=True))
        data["data"] = info
        data["status"] = "success"
    except Exception as e:
        data["data"] = str(e)
    return generate_api_json_response(data)
