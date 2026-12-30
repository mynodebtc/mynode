"""Dev-only state switcher for the mocked UI dev container.

Registered by dev_server.py (never by the real app). Provides:
  - /dev/* endpoints that flip the same files/globals the real code reads
  - a floating overlay panel injected into every HTML page (inject_overlay)
No auth: the /dev/* endpoints (and DEV_AUTOLOGIN) only answer requests from
a page on localhost itself, see is_local_request()."""
import glob
import json
import os
import time
from urllib.parse import urlsplit

from flask import Blueprint, Response, abort, current_app, jsonify, request, send_from_directory, session
from werkzeug.security import safe_join

from _mockutil import real, get_knob, set_knob

import seed_fixture_fs
import bitcoin_info
import lightning_info
import electrum_info
import price_info
import thread_functions
import application_info
import device_info
import systemctl_info

mynode_dev = Blueprint("mynode_dev", __name__)

LOCAL_HOSTNAMES = ("localhost", "127.0.0.1", "::1")


def is_local_request():
    """True for requests from a page served by this container, or from a
    non-browser client (curl, Playwright scripts) on the host.

    The Host check stops DNS rebinding (the browser sends the attacker's
    hostname). The Sec-Fetch-Site / Origin checks stop other sites, including
    other localhost ports, from driving the UI through the visitor's browser."""
    if urlsplit("//" + request.host).hostname not in LOCAL_HOSTNAMES:
        return False
    if request.headers.get("Sec-Fetch-Site") in ("cross-site", "same-site"):
        return False
    origin = request.headers.get("Origin")
    if origin and origin.rstrip("/") != request.host_url.rstrip("/"):
        return False
    return True


@mynode_dev.before_request
def _dev_local_only():
    if not is_local_request():
        abort(403)


@mynode_dev.after_request
def _dev_no_cache(resp):
    # The app applies a 24h Cache-Control to 200 responses (mynode.py); that
    # would make the browser serve /dev/status, /dev/apps and the action
    # endpoints from cache, so the panel would read stale state. Force
    # no-store on every /dev/* response. This runs before the app-level
    # header hook, which only sets a cache header when one isn't already set.
    resp.headers["Cache-Control"] = "no-store, must-revalidate"
    return resp


BITCOIN_SYNCED_FILE = "/mnt/hdd/mynode/.mynode_bitcoin_synced"
BITCOIN_REINDEX_REQUEST_FILE = "/mnt/hdd/mynode/settings/.bitcoin_reindex"
BITCOIN_REINDEX_RUNNING_FILE = "/mnt/hdd/mynode/.bitcoin_reindex_running"

DEVICE_STATES = [
    "stable", "drive_missing", "drive_format_confirm", "drive_formatting",
    "drive_mounted", "drive_clone", "drive_full", "docker_reset",
    "gen_dhparam", "choose_network", "quicksync_download", "quicksync_copy",
    "quicksync_reset", "rootfs_read_only", "hdd_read_only", "shutting_down",
    "upgrading", "memory_test", "unknown",
]

THROTTLE_BITS = {
    "undervoltage": 0x10000,  # HAS_UNDERVOLTED
    "capped": 0x20000,        # HAS_CAPPED
    "throttled": 0x40000,     # HAS_THROTTLED
}


def seed_runtime_data(log_errors=False):
    """Populate/refresh the module-global caches the pages read. The real
    update functions run against the mocked data sources."""
    steps = [
        bitcoin_info.update_bitcoin_main_info,
        bitcoin_info.update_bitcoin_other_info,
        lightning_info.update_lightning_info,
        electrum_info.update_electrs_info,
        price_info.update_price_info,
        thread_functions.update_device_info,
        thread_functions.find_public_ip,
        application_info.update_application_json_cache,
    ]
    for step in steps:
        try:
            step()
        except Exception as e:
            if log_errors:
                print("[dev seed] {} failed: {}".format(step.__name__, e))
            else:
                raise
    if not get_knob("misc", {}).get("starting"):
        real("thread_functions").has_updated_btc_info = True


def autologin():
    if not is_local_request():
        return
    session["logged_in"] = True
    session.permanent = True


def serve_app_assets():
    """before_request hook: serve a dynamic app's icon and screenshots from its
    folder under /usr/share/mynode_apps when the static folder lacks them."""
    parts = request.path.split("/")
    if request.path.startswith("/static/images/app_icons/") and len(parts) == 5 and parts[4].endswith(".png"):
        app_name, rel = parts[4][:-len(".png")], parts[4]
    elif request.path.startswith("/static/images/screenshots/") and len(parts) == 6:
        app_name, rel = parts[4], "screenshots/" + parts[5]
    else:
        return None
    static_file = safe_join(current_app.static_folder, request.path[len("/static/"):])
    if static_file and os.path.isfile(static_file):
        return None
    app_dir = safe_join(application_info.get_dynamic_app_dir(), app_name)
    if not app_dir or not os.path.isfile(safe_join(app_dir, rel) or ""):
        return None
    return send_from_directory(app_dir, rel)


def inject_overlay(response):
    """after_request hook: append the dev overlay script to HTML pages."""
    try:
        content_type = response.content_type or ""
        if content_type.startswith("text/html") and not response.direct_passthrough:
            body = response.get_data(as_text=True)
            if "</body>" in body and "/dev/overlay.js" not in body:
                body = body.replace("</body>", '<script src="/dev/overlay.js"></script></body>', 1)
                response.set_data(body)
    except Exception:
        pass
    return response


def _ok(**extra):
    data = {"result": "ok"}
    data.update(extra)
    return jsonify(data)


@mynode_dev.route("/dev/status")
def dev_status():
    status = "unknown"
    try:
        with open("/run/mynode/.mynode_status") as f:
            status = f.read().strip()
    except Exception:
        pass
    version = "?"
    latest = "?"
    try:
        with open("/usr/share/mynode/version") as f:
            version = f.read().strip()
        with open("/usr/share/mynode/latest_version") as f:
            latest = f.read().strip()
    except Exception:
        pass
    return jsonify({
        "device_state": status,
        "device_states": DEVICE_STATES,
        "bitcoin_synced": os.path.isfile(BITCOIN_SYNCED_FILE),
        "bitcoin_knob": get_knob("bitcoin", {"behind_blocks": 0}),
        "bitcoin_reindex": bitcoin_info.read_bitcoin_reindex_type(),
        "tx_index": get_knob("tx_index", {}).get("height"),
        "starting": bool(get_knob("misc", {}).get("starting")),
        "lnd_ready": bool(get_knob("lnd", {"ready": True}).get("ready", True)),
        "lnd_wallet": lightning_info.lnd_wallet_exists(),
        "drive": get_knob("drive", {"data": "61%", "os": "34%"}),
        "upgrade_available": version != latest,
        "warning": _current_warning_file(),
        "autologin": os.environ.get("DEV_AUTOLOGIN") == "1",
        "premium": not device_info.is_community_edition(),
        "premium_plus_warning": _premium_plus_warning_state(),
    })


def _current_warning_file():
    try:
        with open("/run/mynode/get_throttled_data") as f:
            value = int(f.read().strip(), 16)
        for name, bit in THROTTLE_BITS.items():
            if value & bit:
                return name
    except Exception:
        pass
    if get_knob("kernel", {}).get("version"):
        return "kernel"
    if get_knob("rejected_chain", {}).get("enabled"):
        return "rejected_chain"
    return "none"


def _set_rejected_chain(enabled):
    """Bitcoin Chain health check. The fixture's newest block is old, so the real code looks at the
    chain tips; clear its timer so it does that now."""
    set_knob("rejected_chain", {"enabled": enabled})
    real("bitcoin_info").bitcoin_rejected_chain_check_time = 0
    real("bitcoin_info").update_bitcoin_rejected_chain()


CHECK_IN_FILE = "/run/mynode/check_in_response.json"


def _load_check_in():
    try:
        with open(CHECK_IN_FILE) as f:
            return json.load(f)
    except Exception:
        return {"status": "OK", "support": {"active": True, "days_remaining": 300}}


def _premium_plus_warning_state():
    pp = _load_check_in().get("premium_plus")
    if isinstance(pp, dict) and "active" in pp and "days_remaining" in pp:
        try:
            days = int(pp["days_remaining"])
        except (TypeError, ValueError):
            return "off"
        if -45 <= days <= 45:
            return "expiring" if pp["active"] else "expired"
    return "off"


@mynode_dev.route("/dev/state")
def dev_state():
    value = request.args.get("value", "")
    if value not in DEVICE_STATES:
        return jsonify({"result": "error", "message": "unknown state", "valid": DEVICE_STATES}), 400
    with open("/run/mynode/.mynode_status", "w") as f:
        f.write(value)
    if value == "drive_clone":
        clone_state = request.args.get("clone", "detecting")
        with open("/run/mynode/.clone_state", "w") as f:
            f.write(clone_state)
        with open("/run/mynode/.clone_progress", "w") as f:
            f.write("42.00% complete (289 GB / 689 GB) - mocked")
    if value == "memory_test":
        # A 2 pass memory test 42% done, with errors found if ?failures=N
        now = int(time.time())
        with open("/run/mynode/memtest_progress.json", "w") as f:
            json.dump({"passes": 2, "pass": 1, "test": "Bit Flip", "percent": 42, "start": now - 58 * 60,
                       "remaining_seconds": 81 * 60, "updated": now, "tested_mb": 14800,
                       "failures": int(request.args.get("failures", "0") or 0),
                       "bad_pages": [], "running": True}, f)
    return _ok(state=value)


@mynode_dev.route("/dev/sync")
def dev_sync():
    synced = request.args.get("synced", "1") == "1"
    _clear_reindex()
    if synced:
        set_knob("bitcoin", {"behind_blocks": 0})
        if not os.path.isfile(BITCOIN_SYNCED_FILE):
            open(BITCOIN_SYNCED_FILE, "a").close()
    else:
        knob = {"behind_blocks": int(request.args.get("behind", 340000))}
        if request.args.get("progress"):
            knob["progress"] = float(request.args.get("progress"))
        set_knob("bitcoin", knob)
        if os.path.isfile(BITCOIN_SYNCED_FILE):
            os.remove(BITCOIN_SYNCED_FILE)
    bitcoin_info.update_bitcoin_main_info()
    open("/tmp/homepage_needs_refresh", "a").close()
    return _ok(synced=synced)


@mynode_dev.route("/dev/wallet")
def dev_wallet():
    """Put a wallet on the drive that Bitcoin has not loaded, like one an app left behind.
      name=specter/savings            a wallet Specter no longer has
      name=specter/savings&in_use=1   a wallet Specter still has (its file in Specter's data folder)
      name=specter/savings&loaded=1   a wallet Bitcoin has loaded"""
    name = request.args.get("name", "specter/savings")
    if not bitcoin_info.is_safe_wallet_path(name):
        return jsonify({"result": "error", "message": "name must be a wallet name, or folder/name"}), 400
    loaded = [w for w in get_knob("wallets", {}).get("loaded", []) if w != name]
    if request.args.get("loaded", "0") == "1":
        loaded.append(name)
    else:
        folder = os.path.join(bitcoin_info.get_bitcoin_wallet_folder(), name)
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, "wallet.dat"), "w") as f:
            f.write("(mock wallet file of {})\n".format(name))
    set_knob("wallets", {"loaded": loaded})
    specter_file = "/mnt/hdd/mynode/specter/wallets/main/{}.json"
    if "_hotstorage/" in name:
        specter_file = "/mnt/hdd/mynode/specter/devices/{}.json"
    specter_file = specter_file.format(os.path.basename(name))
    if request.args.get("in_use", "0") == "1":
        os.makedirs(os.path.dirname(specter_file), exist_ok=True)
        open(specter_file, "a").close()
    elif os.path.isfile(specter_file):
        os.remove(specter_file)
    bitcoin_info.update_bitcoin_other_info()
    return _ok(wallet=name)


REINDEX_BLOCKS_FOLDER = "/mnt/hdd/mynode/bitcoin/blocks"
REINDEX_DEBUG_LOG = "/mnt/hdd/mynode/bitcoin/debug.log"


def _clear_reindex():
    for path in [BITCOIN_REINDEX_REQUEST_FILE, BITCOIN_REINDEX_RUNNING_FILE]:
        if os.path.isfile(path):
            os.remove(path)
    for path in glob.glob(os.path.join(REINDEX_BLOCKS_FOLDER, "blk*.dat")):
        os.remove(path)
    knob = get_knob("bitcoin", {"behind_blocks": 0})
    knob.pop("ibd", None)
    set_knob("bitcoin", knob)


@mynode_dev.route("/dev/reindex")
def dev_reindex():
    """Mock a reindex started from Settings. The real code reads the running file, the debug.log
    tail and the blk*.dat count, so this writes those rather than patching the parser.
      type=full&file=1234&total=5000  reading block files (stage "reindex")
      type=full&finished=1            files read, connecting blocks again (stage "sync_blocks")
      type=chainstate                 rebuilding the chainstate (stage "sync_blocks")
      type=none                       back to synced"""
    reindex_type = request.args.get("type", "full")
    if reindex_type not in ["full", "chainstate", "none"]:
        return jsonify({"result": "error", "message": "type must be full, chainstate or none"}), 400
    _clear_reindex()
    if reindex_type == "none":
        set_knob("bitcoin", {"behind_blocks": 0})
        open(BITCOIN_SYNCED_FILE, "a").close()
    else:
        with open(BITCOIN_REINDEX_RUNNING_FILE, "w") as f:
            f.write(reindex_type + "\n")
        now = time.strftime("%Y-%m-%dT%H:%M:%SZ")
        lines = []
        if reindex_type == "full":
            total = max(1, int(request.args.get("total", 5000)))
            current = min(total - 1, max(0, int(request.args.get("file", 1234))))
            os.makedirs(REINDEX_BLOCKS_FOLDER, exist_ok=True)
            for i in range(total):
                open(os.path.join(REINDEX_BLOCKS_FOLDER, "blk{:05d}.dat".format(i)), "a").close()
            lines.append("{} Bitcoin Core version v32.1.0 (release build)".format(now))
            lines.append("{} Setting nMinimumChainWork=0 (mock)".format(now))
            for i in range(max(0, current - 3), current + 1):
                lines.append("{} Reindexing block file blk{:05d}.dat...".format(now, i))
                if i < current:
                    lines.append("{} Loaded 812 blocks from external file in 4312ms".format(now))
            if request.args.get("finished") == "1":
                lines.append("{} Loaded 812 blocks from external file in 4312ms".format(now))
                lines.append("{} Reindexing finished".format(now))
                knob = {"behind_blocks": 520000, "progress": 0.31, "ibd": True}
            else:
                # Only genesis is connected while the block files are read
                knob = {"behind_blocks": 905123, "progress": 0.0, "ibd": True}
        else:
            lines.append("{} Bitcoin Core version v32.1.0 (release build)".format(now))
            knob = {"behind_blocks": 700000, "progress": 0.12, "ibd": True}
        with open(REINDEX_DEBUG_LOG, "a") as f:
            f.write("\n".join(lines) + "\n")
        set_knob("bitcoin", knob)
        if os.path.isfile(BITCOIN_SYNCED_FILE):
            os.remove(BITCOIN_SYNCED_FILE)
    bitcoin_info.update_bitcoin_main_info()
    open("/tmp/homepage_needs_refresh", "a").close()
    return _ok(reindex=reindex_type)


@mynode_dev.route("/dev/txindex")
def dev_txindex():
    """Mock Bitcoin building its transaction index: height=650000 is the block it has reached,
    height=none is a complete index."""
    height = request.args.get("height", "650000")
    set_knob("tx_index", {} if height == "none" else {"height": int(height)})
    bitcoin_info.update_bitcoin_other_info()
    return _ok(tx_index=height)


@mynode_dev.route("/dev/starting")
def dev_starting():
    starting = request.args.get("value", "1") == "1"
    misc = get_knob("misc", {})
    misc["starting"] = starting
    set_knob("misc", misc)
    real("thread_functions").has_updated_btc_info = not starting
    return _ok(starting=starting)


@mynode_dev.route("/dev/apps")
def dev_apps():
    apps = []
    for app in application_info.get_all_applications(order_by="alphabetic"):
        if app.get("show_on_marketplace_page") or app.get("show_on_application_page"):
            apps.append({
                "short_name": app["short_name"],
                "name": app["name"],
                "is_installed": app["is_installed"],
                "is_enabled": app["is_enabled"],
            })
    return jsonify(apps)


@mynode_dev.route("/dev/app")
def dev_app():
    name = request.args.get("name", "")
    installed = request.args.get("installed", "1") == "1"
    if not application_info.is_application_valid(name):
        return jsonify({"result": "error", "message": "unknown app"}), 400
    if installed:
        application_info.mark_app_installed(name)
        try:
            info = application_info.get_application(name)
            if info and info.get("latest_version") not in (None, "unknown", "error"):
                with open("/home/bitcoin/.mynode/{}_version".format(name), "w") as f:
                    f.write(info["latest_version"])
        except Exception:
            pass
        application_info.enable_service(name)
    else:
        application_info.disable_service(name)
        application_info.clear_app_installed(name)
    application_info.clear_application_cache()
    application_info.trigger_application_refresh()
    open("/tmp/homepage_needs_refresh", "a").close()
    return _ok(app=name, installed=installed)


@mynode_dev.route("/dev/service")
def dev_service():
    name = request.args.get("name", "")
    status = request.args.get("status", "running")
    if not name or status not in ("running", "stopped", "failed", "disabled"):
        return jsonify({"result": "error", "message": "usage: /dev/service?name=x&status=running|stopped|failed|disabled"}), 400
    os.makedirs("/tmp/mock_services", exist_ok=True)
    with open(os.path.join("/tmp/mock_services", name), "w") as f:
        f.write(status)
    systemctl_info.clear_service_enabled_cache()
    return _ok(service=name, status=status)


@mynode_dev.route("/dev/warning")
def dev_warning():
    name = request.args.get("name", "clear")
    dev_info_real = real("device_info")
    if name in THROTTLE_BITS:
        with open("/run/mynode/get_throttled_data", "w") as f:
            f.write("0x{:x}".format(THROTTLE_BITS[name]))
        # Re-arm in case the warning was previously skipped via the UI
        for marker in glob.glob("/run/mynode/warning_skipped_*"):
            os.remove(marker)
        dev_info_real.reload_throttled_data()
    elif name == "fsck":
        open("/run/mynode/fsck_error", "a").close()
        with open("/run/mynode/fsck_results", "w") as f:
            f.write("(mock) fsck found and repaired 3 inode errors on /dev/sda1")
    elif name == "usb":
        open("/run/mynode/usb_error", "a").close()
    elif name == "kernel":
        set_knob("kernel", {"version": "6.12.100"})
        device_info.delete_file("/run/mynode/hide_kernel_cve_warning")
    elif name == "rejected_chain":
        _set_rejected_chain(True)
    elif name == "clear":
        set_knob("kernel", {})
        _set_rejected_chain(False)
        for path in ["/run/mynode/get_throttled_data", "/run/mynode/fsck_error", "/run/mynode/fsck_results", "/run/mynode/usb_error"]:
            if os.path.exists(path):
                os.remove(path)
        for marker in glob.glob("/run/mynode/warning_skipped_*"):
            os.remove(marker)
        dev_info_real.cached_data["get_throttled_data"] = ""
    else:
        return jsonify({"result": "error", "message": "unknown warning", "valid": list(THROTTLE_BITS) + ["fsck", "usb", "kernel", "rejected_chain", "clear"]}), 400
    return _ok(warning=name)


@mynode_dev.route("/dev/memory")
def dev_memory():
    """Memory health check states: ok, swapping, swap_full, swap_full_idle, iowait, starting (no samples yet)."""
    state = request.args.get("state", "ok")
    if state not in device_info.MEMORY_STATES:
        return jsonify({"result": "error", "message": "unknown state", "valid": list(device_info.MEMORY_STATES)}), 400
    set_knob("memory", {"state": state})
    return _ok(memory=state)


@mynode_dev.route("/dev/tor")
def dev_tor():
    """Tor's connection: connected, connecting, not_connected (since its start), lost (later)."""
    state = request.args.get("state", "connected")
    if state not in device_info.TOR_CONNECTIONS:
        return jsonify({"result": "error", "message": "unknown state", "valid": list(device_info.TOR_CONNECTIONS)}), 400
    set_knob("tor", {"state": state})
    return _ok(tor=state)


@mynode_dev.route("/dev/drive")
def dev_drive():
    knob = get_knob("drive", {"data": "61%", "os": "34%"})
    for key in ("data", "os"):
        if request.args.get(key):
            value = request.args.get(key)
            knob[key] = value if value.endswith("%") else value + "%"
    set_knob("drive", knob)
    return _ok(drive=knob)


@mynode_dev.route("/dev/lnd")
def dev_lnd():
    knob = get_knob("lnd", {"ready": True})
    if request.args.get("ready") is not None:
        knob["ready"] = request.args.get("ready") == "1"
        set_knob("lnd", knob)
        real("lightning_info").lnd_ready = knob["ready"]
        lightning_info.update_lightning_info()
    if request.args.get("wallet") is not None:
        wallet_file = lightning_info.get_lightning_wallet_file()
        if request.args.get("wallet") == "1":
            open(wallet_file, "a").close()
        elif os.path.isfile(wallet_file):
            os.remove(wallet_file)
    return _ok(lnd=knob, wallet=lightning_info.lnd_wallet_exists())


@mynode_dev.route("/dev/edition")
def dev_edition():
    """Toggle between the premium default (product key present + healthy
    check-in data) and community edition."""
    premium = request.args.get("premium", "1") == "1"
    device_info.delete_product_key_error()
    seed_fixture_fs.seed_edition(premium=premium, force=True)
    return _ok(premium=premium)


@mynode_dev.route("/dev/premium_plus_warning")
def dev_premium_plus_warning():
    """Show/hide the homepage Premium+ subscription warning by setting the
    premium_plus days_remaining in the mocked check-in data.
      state=expiring -> active, 10 days left ('will expire in 10 days')
      state=expired  -> inactive, 5 days ago ('expired 5 days ago')
      state=off      -> remove the premium_plus block (no warning)"""
    state = request.args.get("state", "off")
    data = _load_check_in()
    if state == "expiring":
        data["premium_plus"] = {"active": True, "days_remaining": 10}
    elif state == "expired":
        data["premium_plus"] = {"active": False, "days_remaining": -5}
    else:
        state = "off"
        data.pop("premium_plus", None)
    with open(CHECK_IN_FILE, "w") as f:
        json.dump(data, f)
    # Un-dismiss so the banner is not suppressed by a prior dismissal
    device_info.delete_file("/run/mynode/dismiss_expiration_warning")
    return _ok(premium_plus_warning=state)


@mynode_dev.route("/dev/upgrade_available")
def dev_upgrade_available():
    with open("/usr/share/mynode/version") as f:
        version = f.read().strip()
    latest = "v99.9" if request.args.get("value", "1") == "1" else version
    with open("/usr/share/mynode/latest_version", "w") as f:
        f.write(latest)
    return _ok(current=version, latest=latest)


@mynode_dev.route("/dev/reboot")
def dev_reboot():
    device_info.reboot_device()
    return _ok(message="simulated reboot started")


@mynode_dev.route("/dev/shutdown")
def dev_shutdown():
    device_info.shutdown_device()
    return _ok(message="simulated shutdown started (auto power-on in ~15s)")


@mynode_dev.route("/dev/reset")
def dev_reset():
    # ensure(force=True) restores the premium-edition default
    seed_fixture_fs.ensure(force=True)
    _clear_reindex()
    set_knob("lnd", {"ready": True})
    set_knob("misc", {"starting": False})
    set_knob("kernel", {})
    set_knob("memory", {})
    set_knob("tor", {})
    set_knob("wallets", {})
    set_knob("tx_index", {})
    _set_rejected_chain(False)
    real("lightning_info").lnd_ready = True
    real("device_info").cached_data["get_throttled_data"] = ""
    application_info.clear_application_cache()
    systemctl_info.clear_service_enabled_cache()
    seed_runtime_data(log_errors=True)
    return _ok(message="fixture state restored")


@mynode_dev.route("/dev/panel")
def dev_panel():
    return Response(
        "<!DOCTYPE html><html><head><title>MyNode UI Dev Panel</title></head>"
        "<body style='background:#1c1f26;color:#eee;font-family:monospace;'>"
        "<h2 style='padding:16px;'>MyNode UI dev panel</h2>"
        "<p style='padding:0 16px;'>Use the floating DEV button (bottom-right). "
        "It is injected into every page of the UI as well.</p>"
        "<script src='/dev/overlay.js'></script></body></html>",
        mimetype="text/html")


@mynode_dev.route("/dev/overlay.js")
def dev_overlay_js():
    # Cache-Control: no-store is applied by the blueprint after_request hook.
    return Response(_OVERLAY_JS, mimetype="application/javascript")


_OVERLAY_JS = r"""
(function () {
  if (window.__mynodeDevPanel) return;
  window.__mynodeDevPanel = true;

  var css = [
    "#mnDevBtn{position:fixed;bottom:14px;right:14px;z-index:2147483646;background:#e67e22;color:#fff;",
    "font:bold 13px/1 monospace;padding:9px 12px;border-radius:6px;cursor:pointer;box-shadow:0 2px 8px rgba(0,0,0,.5);}",
    "#mnDevPanel{position:fixed;bottom:52px;right:14px;z-index:2147483647;width:290px;max-height:78vh;overflow-y:auto;",
    "background:#20242c;color:#dce1e8;font:12px/1.5 monospace;border:1px solid #444;border-radius:8px;",
    "box-shadow:0 4px 18px rgba(0,0,0,.6);padding:10px;display:none;text-align:left;}",
    "#mnDevPanel h4{margin:10px 0 4px;color:#e67e22;font-size:12px;border-bottom:1px solid #333;}",
    "#mnDevPanel button{background:#39404d;color:#dce1e8;border:1px solid #555;border-radius:4px;",
    "margin:2px 2px 2px 0;padding:3px 7px;cursor:pointer;font:11px monospace;}",
    "#mnDevPanel button:hover{background:#4a5364;}",
    "#mnDevPanel select,#mnDevPanel input{background:#161a20;color:#dce1e8;border:1px solid #555;",
    "border-radius:4px;font:11px monospace;padding:2px;max-width:120px;}",
    "#mnDevPanel .on{background:#2e7d32;}",
    "#mnDevApps div{display:flex;justify-content:space-between;align-items:center;padding:1px 0;}"
  ].join("");
  var style = document.createElement("style");
  style.textContent = css;
  document.head.appendChild(style);

  var btn = document.createElement("div");
  btn.id = "mnDevBtn";
  btn.textContent = "DEV";
  document.body.appendChild(btn);

  var panel = document.createElement("div");
  panel.id = "mnDevPanel";
  document.body.appendChild(panel);

  // Panel actions reload the page to re-render server-side content, which
  // would normally close the panel. We persist the open/scroll state in
  // sessionStorage (per-tab) and restore it on load so the panel appears to
  // stay open across changes.
  var PANEL_KEY = "mnDevPanelOpen";
  var SCROLL_KEY = "mnDevPanelScroll";

  panel.addEventListener("scroll", function () {
    sessionStorage.setItem(SCROLL_KEY, panel.scrollTop);
  });

  function restoreScroll() {
    var s = sessionStorage.getItem(SCROLL_KEY);
    if (s !== null) panel.scrollTop = parseInt(s, 10) || 0;
  }

  function call(url) {
    // no-store also bypasses any entry cached before the server sent no-store
    return fetch(url, { cache: "no-store" }).then(function (r) { return r.json(); });
  }
  function act(url) {
    call(url).then(function () { location.reload(); });
  }

  function openPanel() {
    panel.style.display = "block";
    sessionStorage.setItem(PANEL_KEY, "1");
    panel.innerHTML = "loading...";
    call("/dev/status").then(function (st) {
      build(st);
      restoreScroll();
    }).catch(function (e) {
      panel.textContent = "failed to load /dev/status: " + e;
    });
  }

  function closePanel() {
    panel.style.display = "none";
    sessionStorage.removeItem(PANEL_KEY);
    sessionStorage.removeItem(SCROLL_KEY);
  }

  function section(title) {
    var h = document.createElement("h4");
    h.textContent = title;
    panel.appendChild(h);
    var div = document.createElement("div");
    panel.appendChild(div);
    return div;
  }
  function button(parent, label, fn, on) {
    var b = document.createElement("button");
    b.textContent = label;
    if (on) b.className = "on";
    b.onclick = fn;
    parent.appendChild(b);
    return b;
  }

  function build(st) {
    panel.innerHTML = "";

    var head = document.createElement("div");
    head.innerHTML = "<b>MyNode UI dev panel</b>";
    panel.appendChild(head);

    // Device state
    var s1 = section("Device state");
    var sel = document.createElement("select");
    st.device_states.forEach(function (s) {
      var o = document.createElement("option");
      o.value = s; o.textContent = s;
      if (s === st.device_state) o.selected = true;
      sel.appendChild(o);
    });
    sel.onchange = function () { act("/dev/state?value=" + sel.value); };
    s1.appendChild(sel);

    // Bitcoin
    var s2 = section("Bitcoin");
    button(s2, "synced", function () { act("/dev/sync?synced=1"); }, st.bitcoin_synced);
    button(s2, "syncing 62%", function () { act("/dev/sync?synced=0&progress=0.62&behind=344000"); }, !st.bitcoin_synced);
    button(s2, "syncing 12%", function () { act("/dev/sync?synced=0&progress=0.12&behind=796000"); });
    button(s2, "full reindex", function () { act("/dev/reindex?type=full&file=1234&total=5000"); }, st.bitcoin_reindex === "full");
    button(s2, "full reindex: files read", function () { act("/dev/reindex?type=full&finished=1"); });
    button(s2, "rebuild chainstate", function () { act("/dev/reindex?type=chainstate"); }, st.bitcoin_reindex === "chainstate");
    button(s2, "tx index " + (st.tx_index ? "complete" : "building"), function () {
      act("/dev/txindex?height=" + (st.tx_index ? "none" : "650000"));
    }, st.tx_index);
    button(s2, "starting page " + (st.starting ? "off" : "on"), function () {
      act("/dev/starting?value=" + (st.starting ? "0" : "1"));
    }, st.starting);

    // Lightning
    var s3 = section("Lightning");
    button(s3, "ready", function () { act("/dev/lnd?ready=1"); }, st.lnd_ready);
    button(s3, "not ready", function () { act("/dev/lnd?ready=0"); }, !st.lnd_ready);
    button(s3, st.lnd_wallet ? "remove wallet" : "create wallet", function () {
      act("/dev/lnd?wallet=" + (st.lnd_wallet ? "0" : "1"));
    });

    // Edition
    var se = section("Edition");
    button(se, "premium", function () { act("/dev/edition?premium=1"); }, st.premium);
    button(se, "community", function () { act("/dev/edition?premium=0"); }, !st.premium);

    // Warnings
    var s4 = section("Warnings");
    ["undervoltage", "throttled", "capped", "fsck", "usb", "kernel", "rejected_chain"].forEach(function (w) {
      button(s4, w, function () { act("/dev/warning?name=" + w); }, st.warning === w);
    });
    button(s4, "clear", function () { act("/dev/warning?name=clear"); });

    // System
    var s5 = section("System");
    button(s5, "drive 97% full", function () { act("/dev/drive?data=97%25"); },
           st.drive && st.drive.data === "97%");
    button(s5, "drive 61%", function () { act("/dev/drive?data=61%25"); });
    button(s5, "upgrade banner " + (st.upgrade_available ? "off" : "on"), function () {
      act("/dev/upgrade_available?value=" + (st.upgrade_available ? "0" : "1"));
    }, st.upgrade_available);
    button(s5, "reboot", function () { act("/dev/reboot"); });
    button(s5, "shutdown", function () { act("/dev/shutdown"); });
    button(s5, "RESET ALL", function () {
      if (confirm("Restore all mocked state to defaults?")) act("/dev/reset");
    });

    // Premium+ subscription warning
    var sp = section("Premium+ warning");
    button(sp, "expiring soon", function () { act("/dev/premium_plus_warning?state=expiring"); },
           st.premium_plus_warning === "expiring");
    button(sp, "expired", function () { act("/dev/premium_plus_warning?state=expired"); },
           st.premium_plus_warning === "expired");
    button(sp, "none", function () { act("/dev/premium_plus_warning?state=off"); },
           st.premium_plus_warning === "off");

    // Apps
    var s6 = section("Apps (install / uninstall)");
    var appsDiv = document.createElement("div");
    appsDiv.id = "mnDevApps";
    appsDiv.textContent = "loading...";
    s6.appendChild(appsDiv);
    call("/dev/apps").then(function (apps) {
      appsDiv.innerHTML = "";
      apps.forEach(function (a) {
        var row = document.createElement("div");
        var name = document.createElement("span");
        name.textContent = a.short_name;
        name.style.color = a.is_installed ? "#7bd88f" : "#8a919e";
        row.appendChild(name);
        var b = document.createElement("button");
        b.textContent = a.is_installed ? "uninstall" : "install";
        b.onclick = function () {
          act("/dev/app?name=" + a.short_name + "&installed=" + (a.is_installed ? "0" : "1"));
        };
        row.appendChild(b);
        appsDiv.appendChild(row);
      });
      // Apps load asynchronously and grow the panel; re-apply saved scroll
      restoreScroll();
    }).catch(function () { appsDiv.textContent = "failed to load apps"; });
  }

  btn.onclick = function () {
    if (panel.style.display === "block") closePanel();
    else openPanel();
  };

  // Re-open automatically after an action-triggered reload
  if (sessionStorage.getItem(PANEL_KEY) === "1") openPanel();
})();
"""
