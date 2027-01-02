from flask import Blueprint, render_template, session, abort, Markup, request, redirect, url_for, flash
from pprint import pprint, pformat
from threading import Timer
from bitcoin_info import *
from lightning_info import *
from settings import reboot_device, read_ui_settings
from device_info import *
from utilities import *
from user_management import check_logged_in, is_admin_password_valid, get_admin_password_error
from werkzeug.utils import secure_filename
import urllib
import traceback
import hashlib
import base64
import subprocess
import json
import time
import re
import requests
import os


mynode_lnd = Blueprint('mynode_lnd',__name__)

# Helper functions
def get_text_contents(filename):
    try:
        with open(filename) as f:
            return f.read()
    except:
        return "EXCEPTION"
    return "ERROR"

def get_image_contents(filename):
    try:
        with open(filename, "rb") as image_file:
            encoded_string = base64.b64encode(image_file.read())
            return to_string(encoded_string)
    except:
        return "EXCEPTION"
    return "ERROR"

def get_image_src_b64(filename):
    return "data:image/png;base64," + get_image_contents(filename)

# Flask Pages
@mynode_lnd.route("/lnd")
def page_lnd():
    check_logged_in()

    height = 0
    refresh_rate = 3600
    alias = get_lnd_alias_file_data()
    num_peers = "0"
    num_active_channels = "TODO"
    num_pending_channels = "TODO"
    num_inactive_channels = "TODO"
    pubkey = "abcd"
    uri = ""
    ip = ""
    status = "Starting..."
    lnd_deposit_address = get_lnd_deposit_address()
    channel_balance = "N/A"
    channel_pending = "0"
    wallet_balance = "N/A"
    wallet_pending = "0"

    wallet_exists = lnd_wallet_exists()
    wallet_logged_in = is_lnd_logged_in()
    channel_backups = get_channel_backup_list()

    lnd_has_error = get_service_status_code("lnd") != 0

    if not lnd_wallet_exists():
        templateData = {
            "title": "Lightning Wallet",
            "wallet_exists": wallet_exists,
            "wallet_logged_in": wallet_logged_in,
            "channel_backups": channel_backups,
            "lnd_has_error": lnd_has_error,
            "using_lnd_custom_config": using_lnd_custom_config(),
            "version": get_lnd_version(),
            "loop_version": get_loop_version(),
            "pool_version": get_pool_version(),
            "status": "Please Create Wallet",
            "ui_settings": read_ui_settings()
        }
        return render_template('lnd.html', **templateData)

    if not is_lnd_logged_in():
        templateData = {
            "title": "Lightning Wallet",
            "wallet_exists": wallet_exists,
            "wallet_logged_in": wallet_logged_in,
            "channel_backups": channel_backups,
            "lnd_has_error": lnd_has_error,
            "alias": alias,
            "status": get_lnd_status(),
            "version": get_lnd_version(),
            "loop_version": get_loop_version(),
            "pool_version": get_pool_version(),
            "refresh_rate": 10,
            "ui_settings": read_ui_settings()
        }
        return render_template('lnd.html', **templateData)

    try:
        data = get_lightning_info()

        # If lightning data is still None, show message
        if data == None:
            templateData = {
                "title": "Lightning Wallet",
                "wallet_exists": wallet_exists,
                "wallet_logged_in": False,
                "channel_backups": channel_backups,
                "lnd_has_error": lnd_has_error,
                "alias": alias,
                "status": "Waiting on LND data...",
                "version": get_lnd_version(),
                "loop_version": get_loop_version(),
                "pool_version": get_pool_version(),
                "refresh_rate": 10,
                "ui_settings": read_ui_settings()
            }
            return render_template('lnd.html', **templateData)

        if "block_height" in data:
            height = data['block_height']
        if "identity_pubkey" in data:
            pubkey = data['identity_pubkey']
        if "num_peers" in data:
            num_peers = data['num_peers']
        if "synced_to_chain" in data and data['synced_to_chain']:
            status = "Active"
        else:
            status = get_lnd_status()
        if "uris" in data and len(data['uris']) > 0:
            uri = ""
            first_uri = True
            for u in data['uris']:
                if first_uri:
                    first_uri = False
                else:
                    uri += "\n"
                uri += u
        else:
            uri = "..."

        peers = get_lightning_peers()
        channels = get_lightning_channels()
        balance_info = get_lightning_balance_info()

        channel_balance_data = get_lightning_channel_balance()
        if channel_balance_data != None and "balance" in channel_balance_data:
            channel_balance = channel_balance_data["balance"]
        if channel_balance_data != None and "pending_open_balance" in channel_balance_data:
            channel_pending = channel_balance_data["pending_open_balance"]
        
        wallet_balance_data = get_lightning_wallet_balance()
        if wallet_balance_data != None and "confirmed_balance" in wallet_balance_data:
            wallet_balance = wallet_balance_data["confirmed_balance"]
        if wallet_balance_data != None and "unconfirmed_balance" in wallet_balance_data:
            wallet_pending = wallet_balance_data["unconfirmed_balance"]

        # Update TX info
        update_lightning_tx_info()
        transactions = get_lightning_transactions()
        payments = get_lightning_payments()
        invoices = get_lightning_invoices()

    except Exception as e:
        log_message("ERROR loading lightning status: {}".format(traceback.format_exc()))
        templateData = {
            "title": "Lightning Status",
            "header": "Lightning Status",
            "message": "Error communicating with lnd. Node may be busy syncing. See /var/log/mynode.log for details.",
            "refresh_rate": 10,
            "ui_settings": read_ui_settings()
        }
        return render_template('error.html', **templateData)

    if not is_lnd_ready():
        refresh_rate = 15

    templateData = {
        "title": "Lightning Status",
        "is_community_edition": is_community_edition(),
        "wallet_exists": wallet_exists,
        "wallet_logged_in": wallet_logged_in,
        "lnd_has_error": lnd_has_error,
        "using_lnd_custom_config": using_lnd_custom_config(),
        "version": get_lnd_version(),
        "loop_version": get_loop_version(),
        "pool_version": get_pool_version(),
        "is_testnet_enabled": is_testnet_enabled(),
        "channel_backups": channel_backups,
        "status": status,
        "height": height,
        "alias": alias,
        "num_peers": num_peers,
        "num_active_channels": num_active_channels,
        "num_pending_channels": num_pending_channels,
        "num_inactive_channels": num_inactive_channels,
        "pubkey": pubkey,
        "uri": uri,
        "channel_db_size": lnd_get_channel_db_size(),
        "lnd_deposit_address": lnd_deposit_address,
        "channel_balance": format_sat_amount(balance_info["channel_balance"]),
        "channel_pending": format_sat_amount(balance_info["channel_pending"]),
        "wallet_balance": format_sat_amount(balance_info["wallet_balance"]),
        "wallet_pending": format_sat_amount(balance_info["wallet_pending"]),
        "closing_balance": balance_info["closing_balance"],
        "peers": peers,
        "channels": channels,
        "transactions": transactions,
        "payments": payments,
        "invoices": invoices,
        "tx_display_limit": 8,
        "refresh_rate": refresh_rate,
        "ui_settings": read_ui_settings()
    }
    return render_template('lnd.html', **templateData)

@mynode_lnd.route("/lnd/regen_tls_cert")
def lnd_regen_tls_cert():
    check_logged_in()

    # Use -rf because the docker bind mount can accidentally cause a folder
    # to be made in place of these files in rare race conditions.
    os.system("rm -rf /mnt/hdd/mynode/lnd/tls.cert")
    os.system("rm -rf /mnt/hdd/mynode/lnd/tls.key")

    t = Timer(3.0, restart_lnd_with_new_cert)
    t.start()

    flash("TLS Certificate Regenerated!", category="message")
    return redirect(url_for(".page_lnd"))

@mynode_lnd.route("/lnd/tls.cert")
def lnd_tls_cert():
    check_logged_in()
    return download_file(directory="/mnt/hdd/mynode/lnd/", filename="tls.cert")

@mynode_lnd.route("/lnd/<name>.macaroon", methods=["POST"])
def lnd_download_macaroon(name):
    check_logged_in()
    pw = request.form.get('password_macaroon')
    if not is_admin_password_valid(pw):
        flash(get_admin_password_error(), category="error")
        return redirect(url_for(".page_lnd"))


    folder = "mainnet"
    if is_testnet_enabled():
        folder = "testnet"

    # Download macaroon
    return download_file(directory="/mnt/hdd/mynode/lnd/data/chain/bitcoin/{}/".format(folder), filename="{}.macaroon".format(name))

@mynode_lnd.route("/lnd/channel.backup")
def lnd_channel_backup():
    check_logged_in()

    scb_location = get_lnd_channel_backup_file()
    parts = os.path.split(scb_location)

    return download_file(directory=parts[0]+"/", filename=parts[1])

@mynode_lnd.route("/lnd/saved_channel_backup/<name>")
def lnd_saved_channel_backup(name):
    check_logged_in()

    for filename in get_saved_lnd_channel_backups():
        folder, saved_name = os.path.split(filename)
        if saved_name == name:
            return download_file(directory=folder+"/", filename=saved_name)
    abort(404)

def get_channel_backup_details(filename, url=None):
    size = "no channels"
    if lnd_channel_backup_has_channels(filename):
        size = "{:.1f} KB".format(os.path.getsize(filename) / 1000)
    return {"url": url, "date": get_lnd_channel_backup_date(filename), "size": size}

# The current channel backup, then the older ones
def get_channel_backup_list():
    backups = []
    if lnd_channel_backup_exists():
        backups.append(get_channel_backup_details(get_lnd_channel_backup_file(), "/lnd/channel.backup"))
    for filename in get_saved_lnd_channel_backups():
        backups.append(get_channel_backup_details(filename, "/lnd/saved_channel_backup/" + os.path.basename(filename)))
    return backups

def hash_wallet_seed(seed):
    return hashlib.sha256(seed.strip().encode()).hexdigest()

@mynode_lnd.route("/lnd/create_wallet")
def page_lnd_create_wallet():
    check_logged_in()

    try:
        seed = gen_new_wallet_seed()
        session.pop('seed', None)
        session['seed_hash'] = hash_wallet_seed(seed)
    except:
        templateData = {
            "title": "Lightning Wallet",
            "show_lightning_back_button": True,
            "header": "Lightning Status",
            "message": Markup("Waiting on Lightning...<br/>Please try again in a minute."),
            "ui_settings": read_ui_settings()
        }
        return render_template('error.html', **templateData)

    templateData = {
        "title": "Lightning Wallet",
        "seed": seed,
        "ui_settings": read_ui_settings()
    }
    return render_template('lnd_wallet_create.html', **templateData)

@mynode_lnd.route("/lnd/create_wallet_with_seed", methods=['GET','POST'])
def page_lnd_create_wallet_with_seed():
    check_logged_in()

    # Load page
    device_backup = get_newest_lnd_channel_backup_with_channels()
    if request.method == 'GET':
        templateData = {
            "title": "Lightning Wallet",
            "device_backup": get_channel_backup_details(device_backup) if device_backup else None,
            "ui_settings": read_ui_settings()
        }
        return render_template('lnd_wallet_create_with_seed.html', **templateData)

    # Get seed
    seed = request.form.get('seed', '').strip()

    # Check for channel backup
    channel_backup_filename = "/run/mynode/lnd_channel_backup"
    os.system("rm -f " + channel_backup_filename)

    source = request.form.get('channel_backup_source')
    channel_backup = None
    if source == "device" and device_backup:
        channel_backup = read_regular_file(device_backup, 32 * 1024 * 1024)
        if not channel_backup:
            flash("The channel backup on this device could not be read", category="error")
            return redirect(url_for(".page_lnd"))
    elif source != "none" and 'channel_backup' in request.files and request.files['channel_backup'].filename != "":
        channel_backup = request.files['channel_backup'].read()
    elif source != "none" and device_backup:
        flash("Please choose a channel backup", category="error")
        return redirect(url_for(".page_lnd"))

    if channel_backup:
        with open(channel_backup_filename, "wb") as f:
            f.write(channel_backup)
    wallet_created = create_wallet(seed)
    os.system("rm -f " + channel_backup_filename)

    if wallet_created:
        backup_fits = is_lnd_channel_backup_for_this_wallet(channel_backup) if channel_backup else True
        if backup_fits == False:
            flash("The wallet was created, but its channels were not restored. The channel backup is damaged or from a different seed. "
                  "To try again, delete the wallet on the Settings page and restore it with the matching seed and backup.", category="error")
        elif backup_fits == None:
            flash("The wallet was created, but LND is still starting, so the channel backup could not be checked. "
                  "Please check in a few minutes that your channels show up on this page.", category="error")
        else:
            flash("Wallet Created!", category="message")
        return redirect(url_for(".page_lnd"))
    
    # Error creating wallet
    flash("Error Creating Wallet!", category="error")
    return redirect(url_for(".page_lnd"))


@mynode_lnd.route("/lnd/create_wallet_confirm", methods=['GET','POST'])
def page_lnd_create_wallet_confirm():
    check_logged_in()

    # Load page
    if request.method == 'GET':
        templateData = {
            "title": "Lightning Wallet",
            "ui_settings": read_ui_settings()
        }
        return render_template('lnd_wallet_create_confirm.html', **templateData)

    # Parse submission
    seed = request.form.get('seed', '').strip()
    if hash_wallet_seed(seed) != session.get('seed_hash'):
        session.pop("seed_hash", None)
        flash("Incorrect Seed", category="error")
        return redirect(url_for(".page_lnd"))
    session.pop("seed_hash", None)

    # Seed matches, create wallet!
    if create_wallet(seed):
        flash("Wallet Created!", category="message")
        return redirect(url_for(".page_lnd"))
    
    # Error creating wallet
    flash("Error Creating Wallet!", category="error")
    return redirect(url_for(".page_lnd"))


def create_pair(name, image_src, text, premium):
    pair = {}
    pair["name"] = name
    pair["id"] = name.replace(" ","").replace("+","").replace("(","").replace(")","").lower()
    pair["image_src"] = image_src.strip()
    pair["text"] = text.strip()
    pair["premium"] = premium
    if is_community_edition() and premium:
        pair["image_src"] = get_image_src_b64("/var/www/mynode/static/images/dots.png")
        pair["text"] = "Premium Feature"
    return pair

@mynode_lnd.route("/lnd/pair_wallet", methods=["GET","POST"])
def page_lnd_pair_wallet():
    check_logged_in()

    # Load page
    if request.method == 'GET':
        return redirect(url_for(".page_lnd"))

    pw = request.form.get('password_pair_wallet')
    from_homepage = request.form.get('pair_wallet_from_homepage')
    if not is_admin_password_valid(pw):
        if from_homepage != None:
            flash(get_admin_password_error(), category="error")
            return redirect("/")
        else:
            flash(get_admin_password_error(), category="error")
            return redirect(url_for(".page_lnd"))

    # Lndconnect Data
    lndconnect_local_grpc_text = get_text_contents("/run/mynode/mynode_lndconnect/lndconnect_local_grpc.txt")
    lndconnect_local_rest_text = get_text_contents("/run/mynode/mynode_lndconnect/lndconnect_local_rest.txt")
    lndconnect_tor_grpc_text = get_text_contents("/run/mynode/mynode_lndconnect/lndconnect_tor_grpc.txt")
    lndconnect_tor_rest_text = get_text_contents("/run/mynode/mynode_lndconnect/lndconnect_tor_rest.txt")
    zap_tor_text = get_text_contents("/run/mynode/mynode_lndconnect/zap_tor.txt")

    lndconnect_local_grpc_img = get_image_src_b64("/run/mynode/mynode_lndconnect/lndconnect_local_grpc.png")
    lndconnect_local_rest_img = get_image_src_b64("/run/mynode/mynode_lndconnect/lndconnect_local_rest.png")
    lndconnect_tor_grpc_img = get_image_src_b64("/run/mynode/mynode_lndconnect/lndconnect_tor_grpc.png")
    lndconnect_tor_rest_img = get_image_src_b64("/run/mynode/mynode_lndconnect/lndconnect_tor_rest.png")
    zap_tor_img = get_image_src_b64("/run/mynode/mynode_lndconnect/zap_tor.png")

    # Blue Wallet Data
    electrs_onion_url = get_onion_url_electrs()
    lndhub_onion_url = get_onion_url_for_service("lndhub")
    local_ip = get_local_ip()
    #LNDhub QR:
    #bluewallet:setlndhuburl?url=http%3A%2F%2Fg45wix2qhsxtoz2k675ikmlt5ypmcoz4nyhy44teku7amb7vqoh7jyyd.onion:3001

    #Electrum QR:
    #bluewallet:setelectrumserver?server=v7gtzf7nua6hdmb2wtqaqioqmesdb4xrlly4zwr7bvayxv2bpg665pqd.onion%3A50001%3At
    # The wallet is pointed at LNDHub's HTTPS port when this page is being read over HTTPS, so the
    # QR matches the connection the owner chose. The Tor address below stays on http - an onion is
    # encrypted already, and only the plain port is published as an onion service.
    if request.scheme == "https":
        bluewallet_lndhub_local_text = "bluewallet:setlndhuburl?url=https://"+local_ip+":3001"
    else:
        bluewallet_lndhub_local_text = "bluewallet:setlndhuburl?url=http://"+local_ip+":3000"
    bluewallet_lndhub_local_img = "/api/get_qr_code_image?url="+quote_plus(bluewallet_lndhub_local_text)
    bluewallet_lndhub_tor_text = "bluewallet:setlndhuburl?url=http://"+lndhub_onion_url+":3000"
    bluewallet_lndhub_tor_img = "/api/get_qr_code_image?url="+quote_plus(bluewallet_lndhub_tor_text)
    bluewallet_electrs_local_text = "bluewallet:setelectrumserver?server="+local_ip+":50002:s"
    bluewallet_electrs_local_img = "/api/get_qr_code_image?url="+quote_plus(bluewallet_electrs_local_text)
    bluewallet_electrs_tor_text = "bluewallet:setelectrumserver?server="+electrs_onion_url+":50001:t"     # Use non-SSL for Tor (scans in Bluewallet better)
    bluewallet_electrs_tor_img = "/api/get_qr_code_image?url="+quote_plus(bluewallet_electrs_tor_text)


    # Pairing options
    tor_pairing_enabled = is_tor_remote_access_enabled()
    pairs = []
    pairs.append( create_pair(name="Lightning (gRPC + Local IP)", image_src=lndconnect_local_grpc_img,text=lndconnect_local_grpc_text,premium=False) )
    if tor_pairing_enabled:
        pairs.append( create_pair(name="Lightning (gRPC + Tor)", image_src=lndconnect_tor_grpc_img,text=lndconnect_tor_grpc_text,premium=True) )
    pairs.append( create_pair(name="Lightning (REST + Local IP)", image_src=lndconnect_local_rest_img,text=lndconnect_local_rest_text,premium=False) )
    if tor_pairing_enabled:
        pairs.append( create_pair(name="Lightning (REST + Tor)", image_src=lndconnect_tor_rest_img,text=lndconnect_tor_rest_text,premium=True) )
    pairs.append( create_pair(name="Blue Wallet (LNDHub + Local IP)", image_src=bluewallet_lndhub_local_img,text=bluewallet_lndhub_local_text,premium=False) )
    if tor_pairing_enabled:
        pairs.append( create_pair(name="Blue Wallet (LNDHub + Tor)", image_src=bluewallet_lndhub_tor_img,text=bluewallet_lndhub_tor_text,premium=True) )
    pairs.append( create_pair(name="Blue Wallet (Electrum + Local IP)", image_src=bluewallet_electrs_local_img,text=bluewallet_electrs_local_text,premium=False) )
    if tor_pairing_enabled:
        pairs.append( create_pair(name="Blue Wallet (Electrum + Tor)", image_src=bluewallet_electrs_tor_img,text=bluewallet_electrs_tor_text,premium=True) )
    #pairs.append( create_pair(name="Fully Noded (Tor)", image_src="",text="",premium=True) ) # Maybe not? pairs diff wallet
    pairs.append( create_pair(name="Zap (Local IP)", image_src=lndconnect_local_grpc_img,text=lndconnect_local_grpc_text,premium=False) )
    if tor_pairing_enabled:
        pairs.append( create_pair(name="Zap (Tor)", image_src=zap_tor_img,text=zap_tor_text,premium=True) )

    # Show lndconnect page
    templateData = {
        "title": "Lightning Wallet",
        "dots_img": get_image_src_b64("/var/www/mynode/static/images/dots.png"),
        "pairs": pairs,
        "ui_settings": read_ui_settings()
    }
    return render_template('pair_wallet.html', **templateData)


@mynode_lnd.route("/lnd/change_alias", methods=["POST"])
def page_lnd_change_alias():
    check_logged_in()

    # Change alias
    alias = request.form.get('alias')
    if alias == None or alias == "":
        flash("Empty Alias", category="error")
        return redirect(url_for(".page_lnd"))
    alias_bytes = alias.encode('utf-8', 'ignore')
    # LND refuses to start with an alias over 32 bytes
    if len(alias_bytes) > 32 or any(ord(c) < 32 or ord(c) == 127 for c in alias):
        flash("Invalid Alias: use up to 32 bytes (emoji and accented letters count as more than one)", category="error")
        return redirect(url_for(".page_lnd"))
    with open("/mnt/hdd/mynode/settings/.lndalias", "w") as f:
        f.write(alias_bytes.decode('utf-8'))

    # Restart LND
    restart_lnd()

    flash("Alias updated!", category="message")
    return redirect(url_for(".page_lnd"))

@mynode_lnd.route("/lnd/reset_config")
def lnd_reset_config_page():
    check_logged_in()

    delete_lnd_custom_config()
        
    # Trigger reboot
    t = Timer(1.0, reboot_device)
    t.start()

    # Wait until device is restarted
    templateData = {
        "title": "Rebooting",
        "header_text": "Restarting",
        "subheader_text": "This will take several minutes...",
        "ui_settings": read_ui_settings()
    }
    return render_template('reboot.html', **templateData)

@mynode_lnd.route("/lnd/config", methods=['GET','POST'])
def lnd_config_page():
    check_logged_in()

    custom_config = request.form.get('custom_config')
    extra_lnd_config = request.form.get('extra_lnd_config')

    # Handle form
    pw = request.form.get('password')
    if request.method == 'POST' and not is_admin_password_valid(pw):
        flash(get_admin_password_error(), category="error")
    elif request.method == 'POST':
        if extra_lnd_config != None:
            set_lnd_extra_config(extra_lnd_config)
        if custom_config != None:
            set_lnd_custom_config(custom_config)
        
        # Trigger reboot
        t = Timer(1.0, reboot_device)
        t.start()

        # Wait until device is restarted
        templateData = {
            "title": "Rebooting",
            "header_text": "Restarting",
            "subheader_text": "This will take several minutes...",
            "ui_settings": read_ui_settings()
        }
        return render_template('reboot.html', **templateData)

    # Keep anything typed before a rejected password
    lnd_config = custom_config
    if lnd_config == None:
        lnd_config = get_lnd_custom_config()
        if lnd_config == "ERROR":
            lnd_config = get_lnd_config()
    if extra_lnd_config == None:
        extra_lnd_config = get_lnd_extra_config()

    templateData = {
        "title": "LND Config",
        "using_lnd_custom_config": using_lnd_custom_config(),
        "lnd_config": lnd_config,
        "extra_lnd_config": extra_lnd_config,
        "ui_settings": read_ui_settings()
    }
    return render_template('lnd_config.html', **templateData)

@mynode_lnd.route("/lnd/watchtower/set_watchtower_server_enabled")
def lnd_set_watchtower_server_enabled_page():
    check_logged_in()

    if request.args.get("enabled") and request.args.get("enabled") == "1":
        enable_watchtower_server()
    else:
        disable_watchtower_server()

    restart_lnd()

    flash("Watchtower settings updated!", category="message")
    return redirect(url_for(".page_lnd_watchtower"))

@mynode_lnd.route("/lnd/watchtower/set_watchtower_client_enabled")
def lnd_set_watchtower_client_enabled_page():
    check_logged_in()

    if request.args.get("enabled") and request.args.get("enabled") == "1":
        enable_watchtower_client()
    else:
        disable_watchtower_client()

    restart_lnd()

    flash("Watchtower settings updated!", category="message")
    return redirect(url_for(".page_lnd_watchtower"))

@mynode_lnd.route("/lnd/watchtower")
def page_lnd_watchtower():
    check_logged_in()

    watchtower_server_info = get_lightning_watchtower_server_info() 
    watchtower_client_towers = get_lightning_watchtower_client_towers() 
    watchtower_client_stats = get_lightning_watchtower_client_stats() 
    watchtower_client_policy = get_lightning_watchtower_client_policy() 

    templateData = {
        "title": "Lightning Watchtower",
        "watchtower_server_enabled": is_watchtower_server_enabled(),
        "watchtower_server_uri": watchtower_server_info["watchtower_server_uri"],
        "watchtower_client_enabled": is_watchtower_client_enabled(),
        "premium_plus_watchtower_enabled": get_premium_plus_settings()["watchtower"],
        "watchtower_client_towers": watchtower_client_towers,
        "watchtower_client_stats": watchtower_client_stats,
        "watchtower_client_policy": watchtower_client_policy,
        "header": "Lightning Watchtower",
        "ui_settings": read_ui_settings()
    }
    return render_template('lnd_watchtower.html', **templateData)

@mynode_lnd.route("/lnd/watchtower/add_tower", methods=["POST"])
def page_lnd_watchtower_add_tower():
    check_logged_in()

    if request.form.get("new_tower"):
        new_tower = request.form.get("new_tower")
        if not is_safe_tower(new_tower):
            flash("Error adding tower - invalid tower", category="error")
            return redirect(url_for(".page_lnd_watchtower"))
        r = run_lncli_command_args(["wtclient", "add", new_tower])
        if r == None:
            flash("Error adding tower!", category="error")
            return redirect(url_for(".page_lnd_watchtower"))
    else:
        flash("Error adding tower - missing tower", category="error")
        return redirect(url_for(".page_lnd_watchtower"))

    # Update Lightning Info
    update_lightning_info()

    flash("Tower added!", category="message")
    return redirect(url_for(".page_lnd_watchtower"))

@mynode_lnd.route("/lnd/watchtower/remove_tower", methods=["GET"])
def page_lnd_watchtower_remove_tower():
    check_logged_in()

    if request.args.get("tower"):
        tower = request.args.get("tower")
        if not is_safe_tower(tower):
            flash("Error removing tower - invalid tower", category="error")
            return redirect(url_for(".page_lnd_watchtower"))
        r = run_lncli_command_args(["wtclient", "remove", tower])
        if r == None:
            flash("Error removing tower!", category="error")
            return redirect(url_for(".page_lnd_watchtower"))
    else:
        flash("Error removing tower - missing tower", category="error")
        return redirect(url_for(".page_lnd_watchtower"))

    # Update Lightning Info
    update_lightning_info()

    flash("Tower removed!", category="message")
    return redirect(url_for(".page_lnd_watchtower"))

##############################################
## LND API Calls
##############################################
@mynode_lnd.route("/lnd/api/get_new_lnd_deposit_address", methods=['GET'])
def lnd_api_get_new_lnd_deposit_address_page():
    check_logged_in()

    address = get_new_lnd_deposit_address()
    return address