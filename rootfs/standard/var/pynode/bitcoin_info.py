from config import *
from utilities import *
from systemctl_info import *
from threading import Timer
import requests
from bitcoinrpc.authproxy import AuthServiceProxy, JSONRPCException
import urllib
import subprocess
import shutil
import glob
import stat
import copy
import time
import os
import re

# Variables
bitcoin_block_height = 570000
mynode_block_height = 566000
bitcoin_blockchain_info = None
bitcoin_recent_blocks = None
bitcoin_recent_blocks_last_cache_height = 566000
bitcoin_peers = []
bitcoin_network_info = None
bitcoin_wallets = None
bitcoin_unloaded_wallets = None
bitcoin_mempool = None
bitcoin_recommended_fees = None
bitcoin_version = None
bitcoin_connection_count = None
bitcoin_sync_status = None
bitcoin_no_peers_since = None
header_tip_time_cache = {"height": None, "time": None}
reindex_log_cache = None
bitcoin_rejected_chain = None
bitcoin_rejected_chain_check_time = 0
bitcoin_tx_index_percent = None
BITCOIN_CACHE_FILE = "/run/mynode/bitcoin_info.json"

# Header sync progress lines written to debug.log by bitcoind (pre-sync was added in Bitcoin Core v24)
HEADER_PRESYNC_REGEX = re.compile(r"Pre-synchronizing blockheaders, height: (\d+) \(~([\d.]+)%\)")
HEADER_SYNC_REGEX = re.compile(r"Synchronizing blockheaders, height: (\d+) \(~([\d.]+)%\)")
BITCOIN_STARTUP_REGEX = re.compile(r"Bitcoin \w+ version v")
# Full reindex (-reindex) progress: one line per block file read, then a final line
REINDEX_FILE_REGEX = re.compile(r"Reindexing block file blk(\d+)\.dat")
REINDEX_FINISHED_REGEX = re.compile(r"Reindexing finished")
BLOCK_FILE_REGEX = re.compile(r"^blk\d+\.dat$")
LOG_TAIL_BYTES = 256 * 1024
# Look for a rejected chain when the newest block is this old, and at most this often. Listing the
# chain tips holds up Bitcoin for a moment, so it is not done while the node is in sync.
REJECTED_CHAIN_MIN_TIP_AGE = 6 * 60 * 60
REJECTED_CHAIN_CHECK_INTERVAL = 10 * 60
# The transaction index can be a few blocks behind for a moment after Bitcoin starts
TX_INDEX_MIN_BLOCKS_BEHIND = 144

# Functions
def get_bitcoin_rpc_username():
    return "mynode"

def get_bitcoin_rpc_password():
    try:
        with open("/mnt/hdd/mynode/settings/.btcrpcpw", "r") as f:
            return f.read()
    except:
        return "error_getting_password"

def get_bitcoin_version():
    global bitcoin_version
    if bitcoin_version == None:
        try:
            bitcoin_version = to_string(subprocess.check_output("bitcoind --version | egrep -o 'v[0-9]+\\.[0-9]+\\.[a-z0-9]+'", shell=True))
        except Exception as e:
            bitcoin_version = "unknown"
    return bitcoin_version

def is_bitcoin_synced():
    if os.path.isfile( BITCOIN_SYNCED_FILE ):
        return True
    return False

def run_bitcoincli_command_args(args):
    # It reads bitcoin.conf and the cookie, which belong to the bitcoin user
    cmd = ["runuser", "-u", "bitcoin", "--", "env", "HOME=/home/bitcoin", "bitcoin-cli",
           "--conf=/mnt/hdd/mynode/bitcoin/bitcoin.conf",
           "--datadir=/mnt/hdd/mynode/bitcoin"] + args
    # Log the method only, not its arguments
    method = next((a for a in args if not a.startswith("-")), "")
    log_message("Running bitcoin-cli method: {}".format(method))
    try:
        results = to_string(subprocess.check_output(cmd, stderr=subprocess.STDOUT,
                                                    stdin=subprocess.DEVNULL))
    except subprocess.CalledProcessError as e:
        results = to_string(e.output)
    except Exception as e:
        results = str(e)
    return results

def get_bitcoin_debug_log_file():
    if os.path.isfile("/mnt/hdd/mynode/settings/.testnet_enabled"):
        return "/mnt/hdd/mynode/bitcoin/testnet3/debug.log"
    return "/mnt/hdd/mynode/bitcoin/debug.log"

def read_bitcoin_log_tail_lines():
    # Lines at the end of debug.log, newest first
    try:
        with open(get_bitcoin_debug_log_file(), "rb") as f:
            f.seek(0, os.SEEK_END)
            size = f.tell()
            f.seek(max(0, size - LOG_TAIL_BYTES))
            data = f.read().decode("utf-8", "ignore")
    except Exception:
        return None
    return reversed(data.splitlines())

def read_header_sync_from_log():
    # Find the most recent header sync line logged since bitcoind last started
    lines = read_bitcoin_log_tail_lines()
    if lines == None:
        return None
    for line in lines:
        m = HEADER_PRESYNC_REGEX.search(line)
        if m:
            return {"presync": True, "height": int(m.group(1)), "percent": float(m.group(2))}
        m = HEADER_SYNC_REGEX.search(line)
        if m:
            return {"presync": False, "height": int(m.group(1)), "percent": float(m.group(2))}
        if BITCOIN_STARTUP_REGEX.search(line):
            break
    return None

def count_bitcoin_block_files():
    blocks_folder = os.path.join(os.path.dirname(get_bitcoin_debug_log_file()), "blocks")
    try:
        return len([name for name in os.listdir(blocks_folder) if BLOCK_FILE_REGEX.match(name)])
    except Exception:
        return 0

def read_reindex_from_log():
    # Block file a full reindex is reading, if one is running since bitcoind last started
    global reindex_log_cache
    lines = read_bitcoin_log_tail_lines()
    if lines == None:
        return reindex_log_cache
    for line in lines:
        m = REINDEX_FILE_REGEX.search(line)
        if m:
            current = int(m.group(1))
            total = max(count_bitcoin_block_files(), current + 1)
            reindex_log_cache = {"file": current, "total": total}
            return reindex_log_cache
        if REINDEX_FINISHED_REGEX.search(line) or BITCOIN_STARTUP_REGEX.search(line):
            reindex_log_cache = None
            return None
    # Bitcoin connects blocks while it reads the files, and their log lines can push the last
    # file line out of the tail. Keep the last position until the reindex finishes.
    return reindex_log_cache

def read_bitcoin_reindex_type():
    # "full" or "chainstate" while a reindex started from Settings is running
    try:
        with open(BITCOIN_REINDEX_RUNNING_FILE, "r") as f:
            reindex_type = f.read().strip()
    except Exception:
        return None
    if reindex_type in ["full", "chainstate"]:
        return reindex_type
    return None

def get_bitcoin_reindex_type():
    status = bitcoin_sync_status
    if status == None:
        return None
    return status.get("reindex_type")

def get_header_tip_time(rpc_connection, header_height):
    # Block time of the best header, cached by height so it is only looked up when the header tip moves
    global header_tip_time_cache
    if header_tip_time_cache["height"] == header_height:
        return header_tip_time_cache["time"]
    for tip in rpc_connection.getchaintips():
        if tip["height"] == header_height and tip["status"] in ["active", "valid-fork", "valid-headers", "headers-only"]:
            header = rpc_connection.getblockheader(tip["hash"])
            header_tip_time_cache = {"height": header_height, "time": int(header["time"])}
            return header_tip_time_cache["time"]
    return None

def calculate_bitcoin_sync_status(info, peer_count, header_tip_time, log_status, reindex_type=None, reindex_log=None):
    status = {}
    status["reindex_type"] = reindex_type
    status["reindex_active"] = False
    status["reindex_file"] = 0
    status["reindex_total"] = 0
    status["reindex_percent"] = 0.0
    status["running"] = info != None
    status["peers"] = peer_count
    status["blocks"] = 0
    status["headers"] = 0
    status["block_percent"] = 0.0
    status["header_percent"] = None
    status["presync_active"] = False
    status["presync_height"] = 0
    status["presync_percent"] = 0.0
    status["headers_synced"] = False
    status["blocks_synced"] = False
    status["stage"] = "starting"
    if info == None:
        return status

    status["blocks"] = info["blocks"]
    status["headers"] = info["headers"]
    status["block_percent"] = float(info.get("verificationprogress", 0)) * 100
    in_ibd = info.get("initialblockdownload", True)

    # Headers are not stored during pre-sync, so the header count stays behind the pre-sync height
    if in_ibd and log_status != None and log_status["presync"] and log_status["height"] > status["headers"]:
        status["presync_active"] = True
        status["presync_height"] = log_status["height"]
        status["presync_percent"] = log_status["percent"]

    # Headers are caught up once the header tip is within a day of now (same estimate bitcoind uses)
    if not in_ibd:
        status["headers_synced"] = True
    elif status["presync_active"]:
        status["headers_synced"] = False
    elif reindex_type != None and status["blocks"] < status["headers"]:
        # The headers come from the block files, and peers are only asked for newer ones once those are connected
        status["headers_synced"] = True
    elif header_tip_time != None:
        blocks_left = max(0, int(time.time()) - header_tip_time) / 600.0
        total = status["headers"] + blocks_left
        if total > 0:
            status["header_percent"] = 100.0 * status["headers"] / total
        status["headers_synced"] = blocks_left < 144
    elif log_status != None and not log_status["presync"] and log_status["height"] >= status["headers"]:
        status["header_percent"] = log_status["percent"]
        status["headers_synced"] = log_status["percent"] >= 99.9
    else:
        status["headers_synced"] = status["headers"] > 0 and status["blocks"] > 0
    if status["headers_synced"]:
        status["header_percent"] = 100.0

    status["blocks_synced"] = status["headers_synced"] and status["blocks"] >= status["headers"]
    if status["blocks_synced"]:
        status["block_percent"] = 100.0

    # A full reindex reads every block file before it connects blocks again (sync_blocks)
    if reindex_log != None:
        status["reindex_active"] = True
        status["reindex_file"] = reindex_log["file"]
        status["reindex_total"] = reindex_log["total"]
        if reindex_log["total"] > 0:
            status["reindex_percent"] = 100.0 * reindex_log["file"] / reindex_log["total"]

    if status["reindex_active"]:
        status["stage"] = "reindex"
    elif status["presync_active"]:
        status["stage"] = "presync_headers"
    elif status["headers"] == 0 and not status["headers_synced"]:
        status["stage"] = "starting"
    elif not status["headers_synced"]:
        status["stage"] = "sync_headers"
    elif not status["blocks_synced"]:
        status["stage"] = "sync_blocks"
    else:
        status["stage"] = "synced"
    return status

def update_bitcoin_main_info():
    global bitcoin_block_height
    global mynode_block_height
    global bitcoin_blockchain_info
    global bitcoin_connection_count
    global bitcoin_sync_status
    global bitcoin_no_peers_since

    info = None
    try:
        rpc_user = get_bitcoin_rpc_username()
        rpc_pass = get_bitcoin_rpc_password()

        rpc_connection = AuthServiceProxy("http://%s:%s@127.0.0.1:8332"%(rpc_user, rpc_pass), timeout=120)

        # Basic Info
        info = rpc_connection.getblockchaininfo()

        # Sync progress info (uses the raw info, before the data cleanup below)
        try:
            bitcoin_connection_count = rpc_connection.getconnectioncount()
        except Exception:
            bitcoin_connection_count = None
        header_tip_time = None
        log_status = None
        reindex_type = read_bitcoin_reindex_type()
        reindex_log = None
        if info != None and reindex_type == "full" and info.get("initialblockdownload", True):
            reindex_log = read_reindex_from_log()
        if info != None and reindex_log == None and info.get("initialblockdownload", True):
            try:
                header_tip_time = get_header_tip_time(rpc_connection, info["headers"])
            except Exception:
                header_tip_time = None
            # The log is only needed while headers are behind (pre-sync, or no header tip time)
            if header_tip_time == None or int(time.time()) - header_tip_time > 600 * 144:
                log_status = read_header_sync_from_log()
        bitcoin_sync_status = calculate_bitcoin_sync_status(info, bitcoin_connection_count, header_tip_time, log_status,
                                                            reindex_type, reindex_log)
        if bitcoin_connection_count == 0:
            if bitcoin_no_peers_since == None:
                bitcoin_no_peers_since = time.time()
        else:
            bitcoin_no_peers_since = None

        if info != None:
            # Save specific data
            bitcoin_block_height = info['headers']
            mynode_block_height = info['blocks']
            # Data cleanup
            if "difficulty" in info:
                info["difficulty"] = "{:.3g}".format(info["difficulty"])
            if "verificationprogress" in info:
                info["verificationprogress"] = "{:.2f}%".format(100 * info["verificationprogress"])
            else:
                info["verificationprogress"] = "???"

        bitcoin_blockchain_info = info

    except Exception as e:
        log_message("ERROR: In update_bitcoin_info - {} DATA: {}".format( str(e), str(info) ))
        bitcoin_sync_status = calculate_bitcoin_sync_status(None, None, None, None, read_bitcoin_reindex_type())
        bitcoin_no_peers_since = None
        return False

    update_bitcoin_json_cache()
    return True

def update_bitcoin_other_info():
    global mynode_block_height
    global bitcoin_blockchain_info
    global bitcoin_recent_blocks
    global bitcoin_recent_blocks_last_cache_height
    global bitcoin_peers
    global bitcoin_network_info
    global bitcoin_mempool
    global bitcoin_recommended_fees
    global bitcoin_wallets
    global bitcoin_unloaded_wallets

    while bitcoin_blockchain_info == None:
        # Wait until we have gotten the important info...
        # Checking quickly helps the API get started faster
        time.sleep(1)

    try:
        rpc_user = get_bitcoin_rpc_username()
        rpc_pass = get_bitcoin_rpc_password()

        rpc_connection = AuthServiceProxy("http://%s:%s@127.0.0.1:8332"%(rpc_user, rpc_pass), timeout=60)

        update_bitcoin_tx_index_percent(rpc_connection)

        # Get other less important info
        try:
            # Recent blocks
            if mynode_block_height != bitcoin_recent_blocks_last_cache_height:
                commands = [ [ "getblockhash", height] for height in range(mynode_block_height-9, mynode_block_height+1) ]
                try:
                    block_hashes = [rpc_connection.getblockhash(cmd[1]) for cmd in commands]
                    bitcoin_recent_blocks = [rpc_connection.getblock(h) for h in block_hashes]
                    bitcoin_recent_blocks_last_cache_height = mynode_block_height
                except Exception as e_block:
                    log_message("ERROR: getblockhash batch command failure " + str(e_block))

            # Get peers and cleanup data
            log_message("update_bitcoin_other_info - PEERS")
            peerdata = rpc_connection.getpeerinfo()
            peers = []
            if peerdata != None:
                for p in peerdata:
                    peer = p

                    peer["pingtime"] = int(float(p["pingtime"])*1000) if ("pingtime" in p) else "N/A"
                    peer["tx"] = "{:.2f}".format(float(p["bytessent"]) / 1000 / 1000) if ("bytessent" in p) else "N/A"
                    peer["rx"] = "{:.2f}".format(float(p["bytesrecv"]) / 1000 / 1000) if ("bytesrecv" in p) else "N/A"
                    peer["minping"] = str(p["minping"]) if ("minping" in p) else "N/A"
                    peer["minfeefilter"] = str(p["minfeefilter"]) if ("minfeefilter" in p) else "N/A"
                    peer["pingwait"] = str(p["pingwait"]) if ("pingwait" in p) else "N/A"

                    peers.append(peer)
            bitcoin_peers = peers

            # Get network info
            log_message("update_bitcoin_other_info - NETWORK")
            network_data = rpc_connection.getnetworkinfo()
            if network_data != None:
                network_data["relayfee"] = str(network_data["relayfee"])
                network_data["incrementalfee"] = str(network_data["incrementalfee"])
            bitcoin_network_info = network_data

            # Get mempool
            log_message("update_bitcoin_other_info - MEMPOOL")
            mempool_data = rpc_connection.getmempoolinfo()
            if mempool_data != None:
                mempool_data["total_fee"] = str(mempool_data["total_fee"])
                mempool_data["mempoolminfee"] = str(mempool_data["mempoolminfee"])
                mempool_data["minrelaytxfee"] = str(mempool_data["minrelaytxfee"])
            bitcoin_mempool = mempool_data

            # Get wallet info
            log_message("update_bitcoin_other_info - WALLETS")
            wallets = rpc_connection.listwallets()
            wallet_data = []
            for w in wallets:
                wallet_name = "FILL_IN"
                if isPython3():
                    wallet_name = urllib.request.pathname2url(w)
                else:
                    wallet_name = urllib.pathname2url(w)

                wallet_rpc_connection = AuthServiceProxy("http://%s:%s@127.0.0.1:8332/wallet/%s"%(rpc_user, rpc_pass, wallet_name), timeout=60)
                wallet_info = wallet_rpc_connection.getwalletinfo()
                # Bitcoin Core 30 removed the balances from getwalletinfo
                if "balance" not in wallet_info:
                    balances = wallet_rpc_connection.getbalances()["mine"]
                    wallet_info["balance"] = balances["trusted"]
                    wallet_info["unconfirmed_balance"] = balances["untrusted_pending"]
                wallet_info["can_download"] = is_safe_wallet_path(w)
                wallet_info["can_delete"] = can_delete_bitcoin_wallet(w)
                wallet_info["application"], wallet_info["application_in_use"] = get_bitcoin_wallet_application(w)
                wallet_data.append(wallet_info)
            bitcoin_wallets = wallet_data

            # Wallets on the drive that are not loaded
            try:
                unloaded_data = []
                for w in rpc_connection.listwalletdir()["wallets"]:
                    # Skip the copy of JoinMarket's old wallet that pre_bitcoin.sh sets aside
                    if w["name"].startswith("joinmarket_wallet.dat.legacy-bdb"):
                        continue
                    if w["name"] not in wallets:
                        application, application_in_use = get_bitcoin_wallet_application(w["name"])
                        unloaded_data.append({"walletname": w["name"],
                                              "can_download": is_safe_wallet_path(w["name"]),
                                              "can_delete": can_delete_bitcoin_wallet(w["name"]),
                                              "application": application,
                                              "application_in_use": application_in_use})
                bitcoin_unloaded_wallets = unloaded_data
            except Exception as e:
                log_message("update_bitcoin_other_info - UNLOADED WALLETS UNAVAILABLE - {}".format(str(e)))
                bitcoin_unloaded_wallets = None

            create_default_wallets()

            # Get recommended fee info (from mempool on port 4080)
            log_message("update_bitcoin_other_info - MEMPOOL")
            if is_service_enabled("mempool"):
                try:
                    r = requests.get("http://localhost:4080/api/v1/fees/recommended", timeout=1)
                    data = r.json()
                    bitcoin_recommended_fees = ""
                    bitcoin_recommended_fees += "Low priority: {} sat/vB".format(data["hourFee"])
                    bitcoin_recommended_fees += " " + "\u00a0" * 11 + " "
                    bitcoin_recommended_fees += "Medium priority: {} sat/vB".format(data["halfHourFee"])
                    bitcoin_recommended_fees += " " + "\u00a0" * 11 + " "
                    bitcoin_recommended_fees += "High priority: {} sat/vB".format(data["fastestFee"])
                except Exception as e:
                    # Mempool is often slow to answer while it starts or syncs, so hide the fees until it does
                    log_message("update_bitcoin_other_info - MEMPOOL FEES UNAVAILABLE - {}".format(str(e)))
                    bitcoin_recommended_fees = None
            else:
                bitcoin_recommended_fees = None
        except Exception as e1:
            log_message("ERROR: In update_bitcoin_other_info (1) - {} DATA: {}".format( str(e1), str() ))

        update_bitcoin_rejected_chain()

    except Exception as e2:
        log_message("ERROR: In update_bitcoin_other_info (2) - {} DATA: {}".format( str(e2), str() ))
        return False

    update_bitcoin_json_cache()
    return True

def update_bitcoin_tx_index_percent(rpc_connection):
    # Bitcoin builds its transaction index in the background, from the first block. Progress is the
    # share of transactions, since early blocks have few and say little about the time left.
    global bitcoin_tx_index_percent
    try:
        index = rpc_connection.getindexinfo("txindex").get("txindex")
        if index == None or index["synced"]:
            bitcoin_tx_index_percent = None
            return
        height = rpc_connection.getblockcount()
        if height - index["best_block_height"] < TX_INDEX_MIN_BLOCKS_BEHIND:
            bitcoin_tx_index_percent = None
            return
        indexed = rpc_connection.getchaintxstats(0, rpc_connection.getblockhash(index["best_block_height"]))
        total = rpc_connection.getchaintxstats(0, rpc_connection.getblockhash(height))
        bitcoin_tx_index_percent = int(100 * indexed["txcount"] / total["txcount"])
    except Exception as e:
        # Keep the last result, since Bitcoin can be too busy to answer
        log_message("ERROR: In update_bitcoin_tx_index_percent - {}".format(str(e)))

def get_bitcoin_tx_index_percent():
    # None when the index is complete or turned off
    return bitcoin_tx_index_percent

def find_rejected_chain(chain_tips):
    # Highest chain marked invalid that is longer than the active one, or None. Bitcoin never tries a
    # chain with this mark again, and the mark survives restarts and a chainstate rebuild.
    height = max([tip["height"] for tip in chain_tips if tip["status"] == "active"])
    rejected = [tip for tip in chain_tips if tip["status"] == "invalid" and tip["height"] > height]
    if len(rejected) == 0:
        return None
    tip = max(rejected, key=lambda t: t["height"])
    return {"height": tip["height"], "hash": tip["hash"], "active_height": height}

def update_bitcoin_rejected_chain():
    # Bitcoin's own warning for this needs a rejected chain that is over 6 blocks longer, and before
    # v31 it is not given during the initial sync, so check the chain tips instead
    global bitcoin_rejected_chain
    global bitcoin_rejected_chain_check_time

    info = bitcoin_blockchain_info
    if info == None or "time" not in info:
        return
    if time.time() - info["time"] < REJECTED_CHAIN_MIN_TIP_AGE:
        bitcoin_rejected_chain = None
        bitcoin_rejected_chain_check_time = 0
        return
    if time.time() - bitcoin_rejected_chain_check_time < REJECTED_CHAIN_CHECK_INTERVAL:
        return
    bitcoin_rejected_chain_check_time = time.time()

    try:
        rpc_connection = AuthServiceProxy("http://%s:%s@127.0.0.1:8332"%(get_bitcoin_rpc_username(), get_bitcoin_rpc_password()), timeout=60)
        bitcoin_rejected_chain = find_rejected_chain(rpc_connection.getchaintips())
    except Exception as e:
        # Keep the last result, since Bitcoin can be too busy to answer
        log_message("ERROR: In update_bitcoin_rejected_chain - {}".format(str(e)))

def get_bitcoin_rejected_chain():
    return copy.deepcopy(bitcoin_rejected_chain)

def is_bitcoin_stuck():
    # Bitcoin leaves a rejected chain out of its header count, so a stuck node looks synced
    return bitcoin_rejected_chain != None and mynode_block_height >= bitcoin_block_height

def get_bitcoin_status():
    height = get_bitcoin_block_height()
    block = get_mynode_block_height()
    status = "unknown"

    sync = get_bitcoin_sync_status()
    if sync != None and sync["reindex_type"] != None:
        if sync["stage"] == "reindex":
            return "Reindexing...\n{:.0f}% of block files read".format(sync["reindex_percent"])
        name = "Reindexing..." if sync["reindex_type"] == "full" else "Rebuilding chainstate..."
        if height != None and block != None and height > block:
            return "{}\n{} blocks remaining".format(name, height - block)
        return name

    if height != None and block != None:
        remaining = height - block
        if is_bitcoin_stuck():
            status = "Stale chain"
        elif remaining == 0:
            status = "Running"
        else:
            status = "Syncing\n{} blocks remaining...".format(remaining)
    else:
        status = "Waiting for info..."
    return status

def get_bitcoin_blockchain_info():
    global bitcoin_blockchain_info
    return copy.deepcopy(bitcoin_blockchain_info)

def get_bitcoin_difficulty():
    info = get_bitcoin_blockchain_info()
    if "difficulty" in info:
        return info["difficulty"]
    return "???"

def get_bitcoin_block_height():
    global bitcoin_block_height
    return bitcoin_block_height

def get_mynode_block_height():
    global mynode_block_height
    return mynode_block_height

def get_bitcoin_sync_progress():
    info = get_bitcoin_blockchain_info()
    progress = "???"
    if info:
        if "verificationprogress" in info:
            return info["verificationprogress"]
    return progress

def get_bitcoin_sync_status():
    global bitcoin_sync_status
    return copy.deepcopy(bitcoin_sync_status)

def get_bitcoin_no_peers_warning():
    # Seconds of zero peers before warning, and the hint to show. Tor and I2P take minutes to connect,
    # and with Clearnet off a working internet connection is not enough on its own.
    generic = (10 * 60, "No peers connected. Check the device's internet connection.")
    if using_bitcoin_custom_config() or settings_file_exists("btc_ipv4_enabled"):
        return generic
    networks = []
    if settings_file_exists("btc_tor_enabled"):
        networks.append("Tor")
    if settings_file_exists("btc_i2p_enabled"):
        networks.append("I2P")
    if len(networks) == 0:
        return generic
    return (60 * 60, ("No peers connected. Bitcoin only uses {}, which some networks block and which need "
                      "the correct date and time. Check the clock, or enable Clearnet in Settings.").format(" and ".join(networks)))

def get_bitcoin_sync_display():
    # Text and the current stage (if any) for the sync page
    status = get_bitcoin_sync_status()
    if status == None:
        status = calculate_bitcoin_sync_status(None, None, None, None)

    display = {}
    display["stage"] = status["stage"]
    display["peers"] = "{:,}".format(status["peers"]) if status["peers"] != None else "..."
    display["no_peers"] = False
    display["no_peers_hint"] = ""
    no_peers_since = bitcoin_no_peers_since
    if status["peers"] == 0 and no_peers_since != None:
        delay, hint = get_bitcoin_no_peers_warning()
        if time.time() - no_peers_since >= delay:
            display["no_peers"] = True
            display["no_peers_hint"] = hint
    display["marked_synced"] = is_bitcoin_synced()
    display["step"] = None
    display["reindex_note"] = ""
    if status["reindex_type"] != None:
        display["reindex_note"] = "Most of MyNode is unavailable until this finishes."

    if status["reindex_type"] == "full" and status["stage"] != "synced":
        display["stage_text"] = "Reindexing the blockchain..."
    elif status["reindex_type"] == "chainstate" and status["stage"] != "synced":
        display["stage_text"] = "Rebuilding the chainstate..."
    elif not status["running"]:
        display["stage_text"] = "Waiting for Bitcoin to start..."
    elif status["stage"] == "starting":
        display["stage_text"] = "Connecting to peers..." if display["no_peers"] else "Waiting for block headers..."
    elif status["stage"] == "synced":
        display["stage_text"] = "Synchronized! Starting services..."
    else:
        display["stage_text"] = "Syncing..."

    step = None
    if status["stage"] == "reindex":
        step = {"number": 1, "name": "Reading Block Files", "percent": status["reindex_percent"]}
        step["detail"] = "Block file {:,} of {:,} (~{:.2f}%)".format(status["reindex_file"] + 1, status["reindex_total"], step["percent"])
    elif status["stage"] == "presync_headers":
        step = {"number": 1, "name": "Pre-synchronizing Headers", "percent": status["presync_percent"]}
        step["detail"] = "Height {:,} (~{:.2f}%)".format(status["presync_height"], step["percent"])
    elif status["stage"] == "sync_headers":
        step = {"number": 2, "name": "Synchronizing Headers", "percent": status["header_percent"]}
        if step["percent"] != None:
            step["detail"] = "Height {:,} (~{:.2f}%)".format(status["headers"], step["percent"])
        else:
            step["detail"] = "Height {:,}".format(status["headers"])
    elif status["stage"] == "sync_blocks":
        step = {"number": 3, "name": "Synchronizing Blocks", "percent": status["block_percent"]}
        step["detail"] = "Block {:,} of {:,} (~{:.2f}%)".format(status["blocks"], status["headers"], step["percent"])
    if step != None and status["reindex_type"] == "full":
        # Reading block files, then connecting them again. Header stages only show if peers have newer blocks.
        if status["stage"] == "sync_blocks":
            step["number"] = 2
            step["name"] = "Verifying Blocks"
        step["count"] = 2 if status["stage"] in ["reindex", "sync_blocks"] else None
    elif step != None and status["reindex_type"] == "chainstate":
        if status["stage"] == "sync_blocks":
            step["name"] = "Rebuilding Chainstate"
        step["count"] = None
    elif step != None:
        step["count"] = 3
    if step != None:
        step["percent"] = min(100.0, max(0.0, step["percent"] or 0.0))
        step["percent_str"] = "{:.2f}".format(step["percent"])
        display["step"] = step
    return display

def get_bitcoin_recent_blocks():
    global bitcoin_recent_blocks
    return copy.deepcopy(bitcoin_recent_blocks)

def get_bitcoin_peers():
    global bitcoin_peers
    return copy.deepcopy(bitcoin_peers)

def get_bitcoin_peer_count():
    peers = get_bitcoin_peers()
    if peers != None:
        return len(peers)
    return 0

def get_bitcoin_network_info():
    global bitcoin_network_info
    return copy.deepcopy(bitcoin_network_info)

def get_bitcoin_mempool():
    global bitcoin_mempool
    return copy.deepcopy(bitcoin_mempool)

def get_bitcoin_mempool_info():
    mempooldata = get_bitcoin_mempool()

    mempool = {}
    mempool["size"] = "???"
    mempool["count"] = "???"
    mempool["bytes"] = "0"
    mempool["display_bytes"] = "???"
    if mempooldata != None:
        mempool["display_size"] = "unknown"
        if "size" in mempooldata:
            mempool["size"] = mempooldata["size"]
            mempool["count"] = mempooldata["size"]
        if "bytes" in mempooldata:
            mempool["bytes"] = mempooldata["bytes"]
            mb = round(float(mempool["bytes"] / 1000 / 1000), 2)
            mempool["display_bytes"] = "{0:.10} MB".format( mb )

    return copy.deepcopy(mempool)

def get_bitcoin_disk_usage():
    info = get_bitcoin_blockchain_info()
    if "size_on_disk" in info:
        usage = int(info["size_on_disk"]) / 1000 / 1000 / 1000
        return "{:.0f}".format(usage)
    else:
        return "UNK"

def get_bitcoin_recommended_fees():
    global bitcoin_recommended_fees
    return bitcoin_recommended_fees

def get_bitcoin_wallets():
    global bitcoin_wallets
    return copy.deepcopy(bitcoin_wallets)

def get_bitcoin_unloaded_wallets():
    global bitcoin_unloaded_wallets
    return copy.deepcopy(bitcoin_unloaded_wallets)

def get_bitcoin_wallet_folder():
    folder = "/mnt/hdd/mynode/bitcoin"
    if os.path.isfile("/mnt/hdd/mynode/settings/.testnet_enabled"):
        folder = "/mnt/hdd/mynode/bitcoin/testnet3"
    # Bitcoin keeps wallets in a "wallets" folder when the data folder has one
    if os.path.isdir(folder + "/wallets"):
        return folder + "/wallets"
    return folder

# Specter names its wallets specter<id>/<name> and its hot wallet devices specter<id>_hotstorage/<name>
SPECTER_WALLET_REGEX = re.compile(r"^(specter[A-Za-z0-9_.]*)/([A-Za-z0-9_][A-Za-z0-9_.]*)$")

# Returns the application a wallet belongs to (or None) and whether that application still has it
def get_bitcoin_wallet_application(wallet_name):
    if wallet_name == "joinmarket_wallet.dat":
        return "JoinMarket", True
    match = SPECTER_WALLET_REGEX.match(wallet_name)
    if match != None:
        # Specter keeps one file for each wallet and each device, named after it
        files = "/mnt/hdd/mynode/specter/wallets*/*/{}.json"
        if match.group(1).endswith("_hotstorage"):
            files = "/mnt/hdd/mynode/specter/devices*/{}.json"
        return "Specter", len(glob.glob(files.format(match.group(2)))) > 0
    return None, False

def can_delete_bitcoin_wallet(wallet_name):
    if wallet_name in ["wallet.dat", "joinmarket_wallet.dat"]:
        return False
    application, application_in_use = get_bitcoin_wallet_application(wallet_name)
    if application_in_use:
        return False
    return is_safe_wallet_path(wallet_name)

# The bitcoin user owns the wallets and the download folder
def copy_file_as_bitcoin(source, destination):
    subprocess.call(["runuser", "-u", "bitcoin", "--", "cp", "-P", source, destination],
                    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

# A wallet's journal starts with these bytes while it holds changes the wallet file needs
WALLET_JOURNAL_IN_USE = b"\xd9\xd5\x05\xf9\x20\xa1\x63\xd7"

# Returns what changes when a wallet file is written, or None if it is not a file at rest
def get_wallet_file_state(wallet_file):
    info = os.lstat(wallet_file)
    if not stat.S_ISREG(info.st_mode):
        return None
    journal = wallet_file + "-journal"
    if os.path.lexists(journal):
        fd = os.open(journal, os.O_RDONLY | os.O_NOFOLLOW)
        try:
            if os.read(fd, 8) == WALLET_JOURNAL_IN_USE:
                return None
        finally:
            os.close(fd)
    return (info.st_ino, info.st_size, info.st_mtime_ns)

# Copies the file of a wallet that Bitcoin does not have loaded.
# Returns True only if the wallet was left alone while the copy was made
def copy_unloaded_bitcoin_wallet(wallet_name, export_path):
    try:
        rpc_connection = AuthServiceProxy("http://%s:%s@127.0.0.1:8332"%(get_bitcoin_rpc_username(), get_bitcoin_rpc_password()), timeout=60)
        on_drive = [w["name"] for w in rpc_connection.listwalletdir()["wallets"]]
        if wallet_name in on_drive and wallet_name not in rpc_connection.listwallets():
            wallet_folder = get_bitcoin_wallet_folder()
            wallet_path = os.path.join(wallet_folder, wallet_name)
            if os.path.realpath(wallet_path) == os.path.join(os.path.realpath(wallet_folder), wallet_name):
                # A wallet is a folder that holds wallet.dat, or a single file
                wallet_file = wallet_path
                if os.path.isdir(wallet_path):
                    wallet_file = os.path.join(wallet_path, "wallet.dat")

                before = get_wallet_file_state(wallet_file)
                if before != None:
                    copy_file_as_bitcoin(wallet_file, export_path)
                    copied = os.lstat(export_path)
                    if stat.S_ISREG(copied.st_mode) and copied.st_size == before[1] and \
                       get_wallet_file_state(wallet_file) == before and \
                       wallet_name not in rpc_connection.listwallets():
                        return True
    except Exception as e:
        log_message("copy_unloaded_bitcoin_wallet - {}".format(str(e)))

    if os.path.lexists(export_path):
        os.remove(export_path)
    return False

# Makes a copy of a wallet for download. Bitcoin writes the copy of a wallet it has loaded.
# Returns the copy's file name in /run/mynode/download_wallets, or None
def export_bitcoin_wallet(wallet_name):
    if not is_safe_wallet_path(wallet_name):
        return None

    # A wallet in a folder (specter/mywallet) is saved as one file, specter_mywallet.dat
    filename = wallet_name
    if "/" in wallet_name:
        filename = wallet_name.replace("/", "_") + ".dat"

    os.system("mkdir -p /run/mynode/download_wallets")
    os.system("chown bitcoin:bitcoin /run/mynode/download_wallets")
    os.system("chmod 700 /run/mynode/download_wallets")
    export_path = "/run/mynode/download_wallets/" + filename
    if os.path.lexists(export_path):
        os.remove(export_path)
    # The second try is for a wallet that an application loaded while its file was being copied
    for attempt in range(2):
        run_bitcoincli_command_args(["-rpcwallet={}".format(wallet_name),
                                     "backupwallet",
                                     export_path])
        if os.path.isfile(export_path):
            return filename
        if copy_unloaded_bitcoin_wallet(wallet_name, export_path):
            return filename
    return None

# Returns an error message, or None once the wallet is gone
def delete_bitcoin_wallet(wallet_name):
    application, application_in_use = get_bitcoin_wallet_application(wallet_name)
    if application_in_use:
        return "This wallet is managed by {} and cannot be deleted here".format(application)
    if not can_delete_bitcoin_wallet(wallet_name):
        return "Invalid wallet name"

    # Only delete what Bitcoin lists as a wallet
    try:
        rpc_connection = AuthServiceProxy("http://%s:%s@127.0.0.1:8332"%(get_bitcoin_rpc_username(), get_bitcoin_rpc_password()), timeout=60)
        wallets_on_drive = [w["name"] for w in rpc_connection.listwalletdir()["wallets"]]
    except Exception as e:
        log_message("delete_bitcoin_wallet - could not list wallets - {}".format(str(e)))
        return "Error finding wallet to delete!"
    if wallet_name not in wallets_on_drive:
        return "Error finding wallet to delete!"

    wallet_folder = get_bitcoin_wallet_folder()
    wallet_path = os.path.join(wallet_folder, wallet_name)
    if os.path.realpath(wallet_path) != os.path.join(os.path.realpath(wallet_folder), wallet_name):
        return "Invalid wallet name"
    if not os.path.exists(wallet_path):
        return "Error finding wallet to delete!"

    run_bitcoincli_command_args(["unloadwallet", wallet_name])
    if os.path.isdir(wallet_path):
        shutil.rmtree(wallet_path, ignore_errors=True)
    elif os.path.isfile(wallet_path):
        os.remove(wallet_path)
    if os.path.exists(wallet_path):
        return "Error deleting wallet"

    update_bitcoin_other_info()
    return None

def create_default_wallets():
    default_wallets = ["joinmarket_wallet.dat"]
    if is_bitcoin_synced():
        wallets = get_bitcoin_wallets()
        for new_wallet in default_wallets:
            found = False
            for w in wallets:
                if new_wallet == w["walletname"]:
                    found = True
                    break
            if not found:
                log_message("Creating new default wallet {}".format(new_wallet))
                run_bitcoincli_command_args(["-named", "createwallet", "wallet_name={}".format(new_wallet), "disable_private_keys=true"])
                run_bitcoincli_command_args(["loadwallet", new_wallet])


def get_default_bitcoin_config():
    try:
        with open("/usr/share/mynode/bitcoin.conf") as f:
            return f.read()
    except:
        return "ERROR"

def get_bitcoin_config():
    try:
        with open("/mnt/hdd/mynode/bitcoin/bitcoin.conf") as f:
            return f.read()
    except:
        return "ERROR"

def get_bitcoin_pre_config():
    try:
        if not os.path.isfile("/mnt/hdd/mynode/settings/bitcoin_pre_config.conf"):
            return ""
        with open("/mnt/hdd/mynode/settings/bitcoin_pre_config.conf") as f:
            return f.read()
    except:
        return "ERROR"

def set_bitcoin_pre_config(config):
    try:
        with open("/mnt/hdd/mynode/settings/bitcoin_pre_config.conf", "w") as f:
            f.write(config)
        os.system("sync")
        return True
    except:
        return False
    
def get_bitcoin_post_config():
    try:
        if not os.path.isfile("/mnt/hdd/mynode/settings/bitcoin_post_config.conf"):
            return ""
        with open("/mnt/hdd/mynode/settings/bitcoin_post_config.conf") as f:
            return f.read()
    except:
        return "ERROR"

def set_bitcoin_post_config(config):
    try:
        with open("/mnt/hdd/mynode/settings/bitcoin_post_config.conf", "w") as f:
            f.write(config)
        os.system("sync")
        return True
    except:
        return False

def get_bitcoin_custom_config():
    try:
        with open("/mnt/hdd/mynode/settings/bitcoin_custom.conf") as f:
            return f.read()
    except:
        return "ERROR"

# The editor is filled from the running bitcoin.conf, which starts with the line that includes
# the apps' RPC logins. MyNode adds that line at every start (mynode_app_credentials.sh), so it
# is not saved with a custom config.
def remove_app_rpc_include(config):
    lines = config.splitlines(True)
    return "".join([l for l in lines if l.strip() != "includeconf=/var/lib/mynode/bitcoin_app_rpc.conf"])

def set_bitcoin_custom_config(config):
    try:
        with open("/mnt/hdd/mynode/settings/bitcoin_custom.conf", "w") as f:
            f.write(remove_app_rpc_include(config))
        os.system("sync")
        return True
    except:
        return False

def using_bitcoin_custom_config():
    return os.path.isfile("/mnt/hdd/mynode/settings/bitcoin_custom.conf")

def delete_bitcoin_custom_config():
    os.system("rm -f /mnt/hdd/mynode/settings/bitcoin_custom.conf")

def get_custom_bitcoin_version():
    # Returns the custom Bitcoin version the user selected (ex: knots_autoupdate)
    # or an empty string when the default version of Bitcoin is being used.
    files = ["/home/bitcoin/.mynode/custom_bitcoin_selection",
             "/mnt/hdd/mynode/settings/custom_bitcoin_selection",
             # Older installs may not have a selection file, so fall back to the installed custom version
             "/home/bitcoin/.mynode/bitcoin_version_latest_custom",
             "/mnt/hdd/mynode/settings/bitcoin_version_latest_custom"]
    for filename in files:
        if os.path.isfile(filename):
            version = to_string(get_file_contents(filename))
            if version != "" and version != "ERROR":
                return version
    return ""

def restart_bitcoin_actual():
    os.system("systemctl restart bitcoin")

def restart_bitcoin():
    t = Timer(1.0, restart_bitcoin_actual)
    t.start()

def is_bip37_enabled():
    if os.path.isfile("/mnt/hdd/mynode/settings/.bip37_enabled"):
        return True
    return False
def enable_bip37():
    touch("/mnt/hdd/mynode/settings/.bip37_enabled")
def disable_bip37():
    delete_file("/mnt/hdd/mynode/settings/.bip37_enabled")

def is_bip157_enabled():
    if os.path.isfile("/mnt/hdd/mynode/settings/.bip157_enabled"):
        return True
    return False
def enable_bip157():
    touch("/mnt/hdd/mynode/settings/.bip157_enabled")
def disable_bip157():
    delete_file("/mnt/hdd/mynode/settings/.bip157_enabled")

def is_bip158_enabled():
    if os.path.isfile("/mnt/hdd/mynode/settings/.bip158_enabled"):
        return True
    return False
def enable_bip158():
    touch("/mnt/hdd/mynode/settings/.bip158_enabled")
def disable_bip158():
    delete_file("/mnt/hdd/mynode/settings/.bip158_enabled")


def update_bitcoin_json_cache():
    global BITCOIN_CACHE_FILE
    bitcoin_data = {}
    bitcoin_data["version"] = get_bitcoin_version()
    bitcoin_data["current_block_height"] = mynode_block_height
    bitcoin_data["blockchain_info"] = get_bitcoin_blockchain_info()
    #bitcoin_data["recent_blocks"] = bitcoin_recent_blocks
    bitcoin_data["peers"] = get_bitcoin_peers()
    bitcoin_data["network_info"] = get_bitcoin_network_info()
    bitcoin_data["mempool"] = get_bitcoin_mempool_info()
    #bitcoin_data["recommended_fees"] = bitcoin_recommended_fees
    bitcoin_data["disk_usage"] = get_bitcoin_disk_usage()
    return set_dictionary_file_cache(bitcoin_data, BITCOIN_CACHE_FILE)

def get_bitcoin_json_cache():
    global BITCOIN_CACHE_FILE
    return get_dictionary_file_cache(BITCOIN_CACHE_FILE)