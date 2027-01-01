# What an app can reach, in words, for the app pages and the install prompt.
# Everything here is worked out from the app's settings; nothing is read from the device.
#
# Each area (Lightning, Bitcoin, Device) the app can reach gets a row: a short list of
# categories, with the calls behind them kept as details. An area the app cannot reach gets no
# row. A call counts as read-only only when it is listed here as one: anything this file does
# not know lands in "Other", which is shown with the categories. A row can instead carry a short
# "text" in place of categories.
#
# An app that does not run on an account of its own is not held to the settings read here, so
# its rows say only that it can reach the area, with the reason in the details. Command-line
# tools, exceptions and removed apps ("access_type") get their own note instead of the legacy one.

ACCESS_LIMITED = "limited"      # Own account, with the access its settings list
ACCESS_SHARED = "shared"        # The account Bitcoin runs as
ACCESS_FULL = "full"            # root
ACCESS_COMMAND_LINE = "command_line"    # Runs only when started from a terminal
ACCESS_EXCEPTION = "exception"  # Needs more than a list of permissions can give, for a stated reason
ACCESS_REMOVED = "removed"      # No longer part of MyNode; it can only be uninstalled
ACCESS_TYPES = [ACCESS_COMMAND_LINE, ACCESS_EXCEPTION, ACCESS_REMOVED]

# Categories, in the order they are shown
SPEND = "Spend funds"
CHANNELS = "Manage channels"
RECEIVE = "Receive payments"
SIGN = "Sign messages"
WALLETS = "Use wallets"
BROADCAST = "Broadcast transactions"
MINE = "Mine blocks"
CONTROL = "Control node"
ALL_CALLS = "All RPC calls"
READ = "Read info"
OTHER = "Other"
CATEGORY_ORDER = [SPEND, CHANNELS, RECEIVE, SIGN, WALLETS, BROADCAST, MINE, CONTROL, ALL_CALLS, READ, OTHER]

# Categories listed in the details only, to keep the row short
DETAILS_ONLY_CATEGORIES = [SIGN]

# The Font Awesome icon shown with each category
CATEGORY_ICONS = {
    SPEND: "fas fa-coins",
    CHANNELS: "fas fa-project-diagram",
    RECEIVE: "fas fa-hand-holding-usd",
    SIGN: "fas fa-signature",
    WALLETS: "fas fa-wallet",
    BROADCAST: "fas fa-broadcast-tower",
    MINE: "fas fa-hammer",
    CONTROL: "fas fa-sliders-h",
    ALL_CALLS: "fas fa-asterisk",
    READ: "fas fa-eye",
    OTHER: "fas fa-question-circle",
}


# LND permissions as "entity:action" that change something: the categories each one adds and
# how the details name it, most important first
LND_PERMISSIONS = {
    "offchain:write":    ([SPEND, CHANNELS], "Send payments, open and close channels"),
    "onchain:write":     ([SPEND],           "Send on-chain funds"),
    "signer:generate":   ([SPEND],           "Sign with the wallet's keys"),
    "signer:read":       ([SPEND],           "Sign with the wallet's keys"),
    "macaroon:generate": ([SPEND],           "Create access tokens with any permission"),
    "macaroon:write":    ([SPEND, CONTROL],  "See and remove the access tokens of other apps"),
    "info:write":        ([CONTROL],         "Stop LND and change its log level"),
    "peers:write":       ([CHANNELS],        "Connect and disconnect peers"),
    "invoices:write":    ([RECEIVE],         "Create invoices"),
    "address:write":     ([RECEIVE],         "Create addresses"),
    "message:write":     ([SIGN],            "Sign messages"),
    "message:read":      ([READ],            "Verify messages"),
}

# LND permissions that only read, and what each one reads
LND_READ_PERMISSIONS = {
    "info:read":     "node information",
    "offchain:read": "channels and payments",
    "onchain:read":  "on-chain wallet",
    "invoices:read": "invoices",
    "address:read":  "addresses",
    "peers:read":    "peers",
    "macaroon:read": "access tokens",
}

# LND calls ("uri:/lnrpc.Lightning/GetInfo"), by method name
LND_CALLS = {
    SPEND: ["SendCoins", "SendMany", "SendOutputs", "SendPayment", "SendPaymentSync", "SendPaymentV2",
            "SendToRoute", "SendToRouteSync", "SendToRouteV2", "OpenChannel", "OpenChannelSync",
            "BatchOpenChannel", "FundingStateStep", "CloseChannel", "FundPsbt", "SignPsbt",
            "FinalizePsbt", "PublishTransaction", "BumpFee", "BumpForceCloseFee", "SignOutputRaw",
            "ComputeInputScript", "BakeMacaroon", "RegisterRPCMiddleware"],
    CHANNELS: ["OpenChannel", "OpenChannelSync", "BatchOpenChannel", "FundingStateStep",
               "CloseChannel", "AbandonChannel", "UpdateChannelPolicy", "ConnectPeer",
               "DisconnectPeer", "RestoreChannelBackups"],
    RECEIVE: ["AddInvoice", "AddHoldInvoice", "SettleInvoice", "CancelInvoice", "NewAddress",
              "NextAddr"],
    SIGN: ["SignMessage", "SignMessageWithAddr"],
    READ: ["GetInfo", "GetDebugInfo", "GetRecoveryInfo", "GetNodeInfo", "GetChanInfo",
           "GetNodeMetrics", "GetNetworkInfo", "GetTransactions", "GetTransaction", "GetState",
           "GetVersion", "ListChannels", "ListInvoices", "ListPayments", "ListPeers",
           "ListUnspent", "ListPermissions", "ListAliases", "ListAccounts", "ListAddresses",
           "ListLeases", "ListSweeps", "LookupInvoice", "LookupInvoiceV2", "LookupHtlcResolution",
           "PendingChannels", "PendingSweeps", "ClosedChannels", "ChannelBalance",
           "WalletBalance", "RequiredReserve", "DescribeGraph", "QueryRoutes",
           "QueryMissionControl", "QueryProbability", "DecodePayReq", "FeeReport",
           "ForwardingHistory", "EstimateFee", "EstimateRouteFee", "BuildRoute", "VerifyMessage",
           "VerifyMessageWithAddr", "VerifyChanBackup", "CheckMacaroonPermissions",
           "ExportChannelBackup", "ExportAllChannelBackups", "SubscribeInvoices",
           "SubscribeSingleInvoice", "SubscribeChannelEvents", "SubscribeChannelGraph",
           "SubscribeChannelBackups", "SubscribeTransactions", "SubscribePeerEvents",
           "SubscribeHtlcEvents", "SubscribeState", "TrackPayment", "TrackPaymentV2",
           "TrackPayments"],
}

# Bitcoin RPC methods
BITCOIN_METHODS = {
    SPEND: ["send", "sendall", "sendmany", "sendtoaddress", "walletprocesspsbt",
            "signrawtransactionwithwallet", "bumpfee", "psbtbumpfee", "signmessage",
            "walletpassphrase", "walletpassphrasechange", "encryptwallet", "dumpprivkey",
            "dumpwallet", "backupwallet", "restorewallet", "migratewallet", "importprivkey",
            "importwallet", "sethdseed", "listdescriptors", "gethdkeys"],
    WALLETS: ["createwallet", "loadwallet", "unloadwallet", "listwallets", "listwalletdir",
              "getwalletinfo", "getbalance", "getbalances", "getunconfirmedbalance",
              "getnewaddress", "getrawchangeaddress", "getaddressinfo", "getaddressesbylabel",
              "getreceivedbyaddress", "getreceivedbylabel", "gettransaction", "listunspent",
              "listtransactions", "listsinceblock", "listreceivedbyaddress",
              "listreceivedbylabel", "listlabels", "listlockunspent", "listaddressgroupings",
              "lockunspent", "importdescriptors", "importmulti", "importaddress", "importpubkey",
              "importprunedfunds", "removeprunedfunds", "rescanblockchain", "abortrescan",
              "setlabel", "settxfee", "keypoolrefill", "newkeypool", "walletlock",
              "walletcreatefundedpsbt", "abandontransaction", "upgradewallet", "setwalletflag",
              "simulaterawtransaction", "walletdisplayaddress", "addmultisigaddress",
              "createwalletdescriptor"],
    BROADCAST: ["sendrawtransaction", "submitpackage"],
    MINE: ["submitblock", "submitheader", "preciousblock", "prioritisetransaction", "generate",
           "generateblock", "generatetoaddress", "generatetodescriptor"],
    CONTROL: ["stop", "setban", "clearbanned", "addnode", "disconnectnode", "addconnection",
              "addpeeraddress", "setnetworkactive", "invalidateblock", "reconsiderblock",
              "pruneblockchain", "savemempool", "importmempool", "dumptxoutset", "loadtxoutset",
              "getblockfrompeer", "logging"],
    READ: ["getbestblockhash", "getblock", "getblockchaininfo", "getblockcount", "getblockfilter",
           "getblockhash", "getblockheader", "getblockstats", "getchainstates", "getchaintips",
           "getchaintxstats", "getdeploymentinfo", "getdifficulty", "getmempoolancestors",
           "getmempooldescendants", "getmempoolentry", "getmempoolinfo", "getrawmempool",
           "gettxout", "gettxoutproof", "gettxoutsetinfo", "gettxspendingprevout", "scantxoutset",
           "scanblocks", "verifychain", "verifytxoutproof", "waitforblock", "waitforblockheight",
           "waitfornewblock", "getmemoryinfo", "getrpcinfo", "help", "uptime", "getblocktemplate",
           "getmininginfo", "getnetworkhashps", "getprioritisedtransactions", "getaddednodeinfo",
           "getconnectioncount", "getnettotals", "getnetworkinfo", "getnodeaddresses",
           "getpeerinfo", "getaddrmaninfo", "listbanned", "ping", "analyzepsbt", "combinepsbt",
           "combinerawtransaction", "converttopsbt", "createpsbt", "createrawtransaction",
           "decodepsbt", "decoderawtransaction", "decodescript", "finalizepsbt",
           "getrawtransaction", "joinpsbts", "testmempoolaccept", "utxoupdatepsbt",
           "createmultisig", "deriveaddresses", "estimatesmartfee", "estimaterawfee",
           "getdescriptorinfo", "getindexinfo", "validateaddress", "verifymessage",
           "getzmqnotifications"],
}

# Linux groups an app can ask for: what each one reaches, and its icon
APP_GROUP_TEXT = {
    "plugdev": "USB devices",
    "debian-tor": "Tor control port",
}
APP_GROUP_ICONS = {
    "plugdev": "fab fa-usb",
    "debian-tor": "fas fa-user-secret",
}

# A Docker app that sees the device's statistics ("host_monitor" in its docker setting)
HOST_MONITOR_TEXT = "System statistics"
HOST_MONITOR_ICON = "fas fa-chart-line"
HOST_MONITOR_DETAIL = "Read the device's statistics, the programs it runs and its account names"

# A Docker app that gets Tor's proxy ("tor_proxy" in its docker setting)
TOR_PROXY_TEXT = "Tor network"
TOR_PROXY_ICON = "fas fa-user-secret"
TOR_PROXY_DETAIL = "Connect to the internet through the device's Tor"

NO_ACCESS_TEXT = "This app has no Bitcoin or Lightning permissions."

# Apps that do not run on an account of their own
LEGACY_TEXT = "Legacy setup: this app has not yet been updated to use an explicit permission list and has broad access to Bitcoin."
LEGACY_FULL_TEXT = "Legacy setup: this app has not yet been updated to use an explicit permission list and has broad access to Bitcoin and Lightning."
LEGACY_DETAIL = "Full permission: legacy setup"
AREAS = [
    ("Lightning", "Not limited to a list of Lightning permissions"),
    ("Bitcoin", "Not limited to a list of Bitcoin RPC calls"),
    ("Device", "Not limited to its own files and folders"),
]

COMMAND_LINE_TEXT = "Command-line tool: it runs only when you start it in a terminal, with the access of the account you start it from. For admin that includes full Lightning access."
COMMAND_LINE_BITCOIN_TEXT = "Command-line tool: it runs only when you start it in a terminal, and then as the account Bitcoin runs as, so it is not limited to a list of permissions."
COMMAND_LINE_DETAIL = "Full permission while it runs"
EXCEPTION_DETAIL = "Full permission: needs full system access"
FULL_SYSTEM_TEXT = "Full system access"
REMOVED_TEXT = "Removed from MyNode. Uninstall removes what is left."

# Settings an app with "access_from" takes from the app it names
PERMISSION_SETTINGS = ["linux_user", "linux_user_in_bitcoin_group", "linux_user_groups", "access_account",
                       "bitcoin_rpc_methods", "lnd_permissions", "loop_macaroon", "docker",
                       "requires_docker_image_installation"]


# The account the app's services run as. Built-in apps can give it in "access_account" when it is
# not linux_user, which other parts of MyNode read.
def get_app_account(app):
    return app.get("access_account") or app.get("linux_user", "bitcoin")

# MyNode starts the container of an app with "docker" set, and those of a built-in app with
# "access_account" set. Any other Docker app starts Docker itself, which only root can do, so one that
# runs as another user is not run.
def is_docker_app_without_root(app):
    return bool(app.get("requires_docker_image_installation")) and not app.get("docker") and \
        not app.get("access_account") and get_app_account(app) != "root"

# The setting is about linux_user, so it says nothing about the account in "access_account"
def is_in_bitcoin_group(app):
    return not app.get("access_account") and app.get("linux_user_in_bitcoin_group", True)

def uses_docker_setting(app, setting):
    block = app.get("docker") or {}
    return any(b.get(setting) for b in [block] + (block.get("containers") or []))

# Whether an app reaches Lightning without the permissions it lists
def reaches_lightning(app):
    return get_app_account(app) == "root" or is_docker_app_without_root(app)

def get_app_access_level(app):
    user = get_app_account(app)
    if user == "root":
        return ACCESS_FULL
    if user == "bitcoin" or is_in_bitcoin_group(app) or is_docker_app_without_root(app):
        return ACCESS_SHARED
    return ACCESS_LIMITED

def get_categories(names, table):
    found = []
    for name in names:
        matched = [category for category in table if name in table[category]]
        for category in matched or [OTHER]:
            if category not in found:
                found.append(category)
    return found

def make_access_row(name, categories, details):
    shown = [c for c in CATEGORY_ORDER if c in categories and c not in DETAILS_ONLY_CATEGORIES]
    if not shown:
        # A row is not left without a category
        shown = [c for c in CATEGORY_ORDER if c in categories]
    summary = []
    for category in shown:
        summary.append({"text": category, "icon": CATEGORY_ICONS[category]})
    return {"name": name, "granted": len(summary) > 0, "summary": summary, "details": details}

# Why an app that is not on an account of its own is not held to its settings
def get_legacy_reason(app):
    user = get_app_account(app)
    if user == "root":
        return "Runs as root"
    if user == "bitcoin":
        return "Runs as the account Bitcoin runs as"
    if is_docker_app_without_root(app):
        return "Starts Docker containers itself, so MyNode does not run it"
    return "Its account is in the group of the account Bitcoin runs as"

# A Bitcoin login of its own does not hold back an app that can reach Bitcoin's files, but the
# calls it is made for are still worth seeing
def get_bitcoin_login_detail(app):
    methods = [str(m) for m in app.get("bitcoin_rpc_methods", []) or []]
    if not methods or "*" in methods:
        return []
    return ["Its own Bitcoin login covers " + count_text(methods, "RPC call", "RPC calls") + ": " + ", ".join(methods)]

# The same for a Lightning macaroon of its own
def get_lightning_login_detail(app):
    details = get_lightning_access(app.get("lnd_permissions", []))["details"]
    if not details:
        return []
    return ["Its own Lightning login covers " + "; ".join(details)]

def make_full_row(app, name, details):
    if name == "Bitcoin":
        details = details + get_bitcoin_login_detail(app)
    if name == "Lightning":
        details = details + get_lightning_login_detail(app)
    return {"name": name, "granted": True, "summary": [], "details": details}

# An app that needs full system access, for the reason in its access_note: a row for each area it
# uses ("access_uses"), and a Device row that says so
def get_exception_rows(app):
    uses = app.get("access_uses", []) or []
    reason = [get_legacy_reason(app)] if get_app_access_level(app) != ACCESS_LIMITED else []
    rows = []
    for name, text in AREAS:
        if name == "Device" or name in uses:
            rows.append(make_full_row(app, name, [EXCEPTION_DETAIL] + reason + [text]))
    rows[-1]["text"] = FULL_SYSTEM_TEXT
    return rows

# The bitcoin group alone reaches Bitcoin. The bitcoin account reaches other parts of the device as
# well, and root and Docker everything. Lightning has an account of its own, so without root or
# Docker an app has only the Lightning permissions it lists.
def get_legacy_rows(app, first_detail=LEGACY_DETAIL):
    user = get_app_account(app)
    whole_device = user in ["root", "bitcoin"] or is_docker_app_without_root(app)
    rows = []
    for name, text in AREAS:
        if name == "Device" and not whole_device:
            continue
        if name == "Lightning" and not reaches_lightning(app):
            rows.append(get_lightning_access(app.get("lnd_permissions", []), app.get("loop_macaroon", False)))
            continue
        rows.append(make_full_row(app, name, [first_detail, get_legacy_reason(app), text]))
    return [row for row in rows if row["granted"]]

# A tool installed as the bitcoin account is started as that account by its launcher. Any other
# runs as whoever starts it, and its rows are the areas it uses ("access_uses").
def get_command_line_rows(app):
    if get_app_account(app) == "bitcoin":
        return [make_full_row(app, name, [COMMAND_LINE_DETAIL, "Started as the account Bitcoin runs as", text])
                for name, text in AREAS if name != "Lightning"]
    details = ["Runs only when started from a terminal", "Uses the access of the account that starts it"]
    if get_app_account(app) == "root":
        details.append("Installed as root")
    uses = app.get("access_uses", []) or []
    return [{"name": name, "granted": True, "summary": [], "details": details}
            for name, text in AREAS if name in uses]

def count_text(items, one, many):
    return "{} {}".format(len(items), one if len(items) == 1 else many)

def get_lightning_access(permissions, loop_macaroon=False):
    permissions = [str(p) for p in permissions or []]
    categories = []
    details = []
    calls = []
    for p in permissions:
        if p.startswith("uri:"):
            # "uri:/signrpc.Signer/SignMessage" is shown as "Signer.SignMessage"
            parts = p[4:].strip("/").split("/")
            call = ".".join([parts[0].split(".")[-1], parts[-1]]) if len(parts) == 2 else p[4:]
            if call not in calls:
                calls.append(call)
            categories += get_categories([parts[-1]], LND_CALLS)
        elif p not in LND_PERMISSIONS and p not in LND_READ_PERMISSIONS:
            categories.append(OTHER)
            details.append(p)
    for p in LND_PERMISSIONS:
        if p in permissions:
            categories += LND_PERMISSIONS[p][0]
            if LND_PERMISSIONS[p][1] not in details:
                details.append(LND_PERMISSIONS[p][1])
    reads = [LND_READ_PERMISSIONS[p] for p in LND_READ_PERMISSIONS if p in permissions]
    if reads:
        categories.append(READ)
        details.append("Read " + ", ".join(reads))
    if calls:
        details.append(count_text(calls, "call", "calls") + ": " + ", ".join(calls))
    if loop_macaroon:
        categories.append(SPEND)
        details.append("Loop: start and manage swaps")
    return make_access_row("Lightning", categories, details)

def get_bitcoin_access(methods):
    methods = [str(m) for m in methods or []]
    if "*" in methods:
        return make_access_row("Bitcoin", [SPEND, ALL_CALLS], ["Every RPC call, including wallets"])
    details = []
    if methods:
        details.append(count_text(methods, "RPC call", "RPC calls") + ": " + ", ".join(methods))
    return make_access_row("Bitcoin", get_categories(methods, BITCOIN_METHODS), details)

NO_LOGIN_TEXT = "It can be opened without the MyNode login."
LOGIN_TURNED_OFF_TEXT = "You turned off the MyNode login for it in Settings. On your local network it asks only for its own password."

def make_access(level, rows, level_text, note, empty_text=""):
    return {"level": level, "legacy": level in [ACCESS_SHARED, ACCESS_FULL], "rows": rows,
            "empty_text": empty_text, "level_text": level_text, "login_text": "", "note": note}

# Returns None for the parts of MyNode itself that run as the bitcoin or lnd account or root, which are
# not apps a user chooses to add. Those are never in a folder of their own ("is_dynamic"). "rows" holds
# only the areas the app can reach.
# "source" is the app named in "access_from", whose services this app's are.
def get_application_access(app, source=None):
    access = get_access_without_login_text(app, source)
    if access != None and (app.get("nginx") or {}).get("login", True) == False:
        access["login_text"] = NO_LOGIN_TEXT
    elif access != None and app.get("login_turned_off", False):
        access["login_text"] = LOGIN_TURNED_OFF_TEXT
    return access

def get_access_without_login_text(app, source):
    own_account = get_app_account(app) not in ["bitcoin", "lnd", "root"]
    if not app.get("is_dynamic", False) and not app.get("can_uninstall", False) and \
            not (own_account and app.get("show_on_application_page", True)):
        return None

    note = str(app.get("access_note", "") or "")
    access_type = app.get("access_type", "")
    if source:
        app = dict(app)
        for setting in PERMISSION_SETTINGS:
            if setting in source:
                app[setting] = source[setting]

    if access_type == ACCESS_REMOVED:
        return make_access(access_type, [], REMOVED_TEXT, note)
    if access_type == ACCESS_COMMAND_LINE:
        text = COMMAND_LINE_BITCOIN_TEXT if get_app_account(app) == "bitcoin" else COMMAND_LINE_TEXT
        return make_access(access_type, get_command_line_rows(app), text, note)
    if access_type == ACCESS_EXCEPTION:
        return make_access(access_type, get_exception_rows(app), "", note)

    level = get_app_access_level(app)
    if level != ACCESS_LIMITED:
        return make_access(level, get_legacy_rows(app), LEGACY_FULL_TEXT if reaches_lightning(app) else LEGACY_TEXT, note)

    rows = []
    rows.append(get_lightning_access(app.get("lnd_permissions", []), app.get("loop_macaroon", False)))
    rows.append(get_bitcoin_access(app.get("bitcoin_rpc_methods", [])))
    groups = [g for g in app.get("linux_user_groups", []) or [] if g in APP_GROUP_TEXT]
    device = [{"text": APP_GROUP_TEXT[g], "icon": APP_GROUP_ICONS[g]} for g in groups]
    details = []
    if uses_docker_setting(app, "host_monitor"):
        device.append({"text": HOST_MONITOR_TEXT, "icon": HOST_MONITOR_ICON})
        details.append(HOST_MONITOR_DETAIL)
    if uses_docker_setting(app, "tor_proxy"):
        device.append({"text": TOR_PROXY_TEXT, "icon": TOR_PROXY_ICON})
        details.append(TOR_PROXY_DETAIL)
    if device:
        rows.append({"name": "Device", "granted": True, "details": details, "summary": device})
    rows = [row for row in rows if row["granted"]]

    # The note is for anything the settings above do not show, in the app's own words
    return make_access(level, rows, "", note, "" if rows else NO_ACCESS_TEXT)
