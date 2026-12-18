# What an app can reach, in words, for the app pages and the install prompt.
# Everything here is worked out from the app's settings; nothing is read from the device.
#
# Each area (Lightning, Bitcoin) gets a short list of categories, with the calls behind them
# kept as details. A call counts as read-only only when it is listed here as one: anything
# this file does not know lands in "Other", which is shown with the categories.

ACCESS_LIMITED = "limited"      # Own account, with the access its settings list
ACCESS_SHARED = "shared"        # The account Bitcoin and Lightning run as
ACCESS_FULL = "full"            # root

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

# Categories shown highlighted
HIGHLIGHTED_CATEGORIES = [SPEND, OTHER]


# LND permissions as "entity:action" that change something: the categories each one adds and
# how the details name it, most important first
LND_PERMISSIONS = {
    "offchain:write":    ([SPEND, CHANNELS], "Send payments, open and close channels"),
    "onchain:write":     ([SPEND],           "Send on-chain funds"),
    "signer:generate":   ([SPEND],           "Sign with the wallet's keys"),
    "signer:read":       ([SPEND],           "Sign with the wallet's keys"),
    "macaroon:generate": ([SPEND],           "Create access tokens with any permission"),
    "macaroon:write":    ([OTHER],           "Remove access tokens"),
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
            "ComputeInputScript", "BakeMacaroon"],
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

# Linux groups an app can ask for, and what each one reaches
APP_GROUP_TEXT = {
    "plugdev": "USB devices",
    "debian-tor": "Tor control port",
}


# Docker apps are started by their own user, which needs the docker group for it
def is_app_user_in_docker_group(app):
    return bool(app.get("requires_docker_image_installation"))

def get_app_access_level(app):
    user = app.get("linux_user", "bitcoin")
    if user == "root":
        return ACCESS_FULL
    if user == "bitcoin" or app.get("linux_user_in_bitcoin_group", True) or is_app_user_in_docker_group(app):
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
    summary = []
    for category in CATEGORY_ORDER:
        if category in categories:
            summary.append({"text": category, "highlight": category in HIGHLIGHTED_CATEGORIES})
    return {"name": name, "granted": len(summary) > 0, "summary": summary, "details": details}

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

# Returns None when there is nothing to show: for the parts of MyNode itself, which are not
# apps a user chooses to add, and for an app that does not run on an account of its own, where
# the settings read here are not what limits it.
def get_application_access(app):
    if not app.get("can_uninstall", False):
        return None

    level = get_app_access_level(app)
    if level != ACCESS_LIMITED:
        return None

    rows = []
    rows.append(get_lightning_access(app.get("lnd_permissions", []), app.get("loop_macaroon", False)))
    rows.append(get_bitcoin_access(app.get("bitcoin_rpc_methods", [])))
    groups = [APP_GROUP_TEXT[g] for g in app.get("linux_user_groups", []) or [] if g in APP_GROUP_TEXT]
    if groups:
        rows.append({"name": "Device", "granted": True, "details": [],
                     "summary": [{"text": g, "highlight": False} for g in groups]})

    # Anything the settings above do not show, in the app's own words
    return {"level": level, "rows": rows, "note": str(app.get("access_note", "") or "")}
