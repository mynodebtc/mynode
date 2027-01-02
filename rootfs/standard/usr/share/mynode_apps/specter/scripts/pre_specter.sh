#!/bin/bash

source /usr/share/mynode/mynode_config.sh
source /usr/share/mynode/mynode_functions.sh

set -x

# Only Specter uses this folder
chmod 700 /mnt/hdd/mynode/specter

# Specter removes a deleted wallet's folder from Bitcoin's data folder itself, which it cannot do
# as its own user. Treat that like a node on another computer: Specter says the folder could not
# be removed and carries on.
SPECTER_NODE_PY=$(ls /opt/mynode/specter/env/lib/python3*/site-packages/cryptoadvance/specter/node.py 2> /dev/null | head -n 1)
if [ -n "$SPECTER_NODE_PY" ]; then
    sed -i 's/^        except FileNotFoundError:$/        except (FileNotFoundError, PermissionError):/' $SPECTER_NODE_PY
fi

# From Specter's container, this device is host.docker.internal. Specter must not use Tor for it either.
SPECTER_HELPERS_PY=$(ls /opt/mynode/specter/env/lib/python3*/site-packages/cryptoadvance/specter/helpers.py 2> /dev/null | head -n 1)
if [ -n "$SPECTER_HELPERS_PY" ]; then
    sed -i 's/^        ip == "localhost"$/        ip in ("localhost", "host.docker.internal")/' $SPECTER_HELPERS_PY
fi
for NODE_FILE in /mnt/hdd/mynode/specter/nodes/*.json; do
    if [ -f "$NODE_FILE" ] && jq -e '(.host == "localhost" or .host == "127.0.0.1") and (.port | tostring) == "8332"' "$NODE_FILE" > /dev/null; then
        (umask 077
         jq '.host = "host.docker.internal"' "$NODE_FILE" > "$NODE_FILE.tmp" && mv "$NODE_FILE.tmp" "$NODE_FILE")
    fi
done

if [ ! -f /mnt/hdd/mynode/specter/config.json ]; then
    cp -f /usr/share/mynode_apps/specter/app_data/specter.conf /mnt/hdd/mynode/specter/config.json
fi

# Specter makes its Bitcoin Core node from the "rpc" settings of config.json, and takes them out
# once the node exists. When there is no node and no settings, put MyNode's settings back, so
# Specter makes the node again the way it does on its first start.
if ! ls /mnt/hdd/mynode/specter/nodes/*.json > /dev/null 2>&1; then
    /usr/bin/mynode-python -I - <<'EOF'
import json, os

CONFIG_FILE = "/mnt/hdd/mynode/specter/config.json"
config = json.load(open(CONFIG_FILE))
if "rpc" not in config:
    config["rpc"] = json.load(open("/usr/share/mynode_apps/specter/app_data/specter.conf"))["rpc"]
    with open(os.open(CONFIG_FILE, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f:
        json.dump(config, f, indent=4)
EOF
fi

# Turn on password login with a generated password the first time Specter starts after an
# install or reinstall. A password the user set up themselves is left alone.
set +x
# Specter 2.4 and later use more iterations for password hashes, and keep the number in each hash
SPECTER_HASH_ITERATIONS=$(sed -n 's/^PASSWORD_HASH_ITERATIONS = \([0-9]*\)$/\1/p' /opt/mynode/specter/env/lib/python3*/site-packages/cryptoadvance/specter/util/password.py 2> /dev/null)
export SPECTER_HASH_ITERATIONS=${SPECTER_HASH_ITERATIONS:-10000}
# Reset Configuration replaces config.json with MyNode's template, which has no login. Turn
# password login back on with the existing admin password, which the app page shows or the
# user knows. A missing or default admin password gets a new one below instead.
if has_app_password specter; then
    /usr/bin/mynode-python -I - <<'EOF'
import binascii, hashlib, json, os, sys

SPECTER_DIR = "/mnt/hdd/mynode/specter"
CONFIG_FILE = SPECTER_DIR + "/config.json"
USERS_FILE = SPECTER_DIR + "/users.json"
NEEDS_NEW_PASSWORD = 3

def verify_password(stored, password):
    pwdhash = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), stored["salt"].encode(), stored.get("iterations", 10000))
    return pwdhash == binascii.a2b_base64(stored["pwdhash"])

config = json.load(open(CONFIG_FILE))
auth = config.get("auth", {})
if auth.get("method", "none") != "none":
    sys.exit(0)
users = json.load(open(USERS_FILE)) if os.path.isfile(USERS_FILE) else []
admin = next((u for u in users if u.get("id") == "admin"), None)
if admin is None or verify_password(admin["password"], "admin"):
    sys.exit(NEEDS_NEW_PASSWORD)
auth["method"] = "passwordonly"
config["auth"] = auth
with open(os.open(CONFIG_FILE, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f:
    json.dump(config, f, indent=4)
EOF
    RESULT=$?
    if [ $RESULT -eq 3 ]; then
        rm -f /mnt/hdd/mynode/specter/.app_password
    elif [ $RESULT -ne 0 ]; then
        exit 1
    fi
fi

if ! has_app_password specter; then
    SPECTER_PASSWORD=$(generate_app_password) || exit 1
    export SPECTER_PASSWORD
    /usr/bin/mynode-python -I - <<'EOF'
import binascii, hashlib, json, os, sys

SPECTER_DIR = "/mnt/hdd/mynode/specter"
CONFIG_FILE = SPECTER_DIR + "/config.json"
USERS_FILE = SPECTER_DIR + "/users.json"
# Hash of the last password MyNode set, so a reinstall can tell it apart from one the user chose
SET_HASH_FILE = SPECTER_DIR + "/.app_password_hash"
SPECTER_DEFAULT_PASSWORD = "admin"
SKIPPED = 3

# Same format as hash_password() and verify_password() in Specter's util/password.py
def hash_password(password):
    iterations = int(os.environ["SPECTER_HASH_ITERATIONS"])
    salt = binascii.b2a_base64(hashlib.sha256(os.urandom(60)).digest()).strip()
    pwdhash = binascii.b2a_base64(hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)).strip().decode()
    return {"salt": salt.decode(), "pwdhash": pwdhash, "iterations": iterations}

def verify_password(stored, password):
    pwdhash = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), stored["salt"].encode(), stored.get("iterations", 10000))
    return pwdhash == binascii.a2b_base64(stored["pwdhash"])

def write_json(path, data):
    with open(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f:
        json.dump(data, f, indent=4)
    os.chmod(path, 0o600)

config = json.load(open(CONFIG_FILE))
auth = config.get("auth", {})
if os.path.isfile(USERS_FILE):
    users = json.load(open(USERS_FILE))
else:
    # What Specter creates on its first start, see load_users() in Specter's user_manager.py
    users = [{"id": "admin", "username": "admin", "password": hash_password(SPECTER_DEFAULT_PASSWORD), "is_admin": True, "encrypted_user_secret": None}]
admin = next((u for u in users if u.get("id") == "admin"), None)
if admin is None:
    sys.exit(SKIPPED)

# Only replace a password that is not the user's own
set_by_mynode = os.path.isfile(SET_HASH_FILE) and json.load(open(SET_HASH_FILE)) == admin["password"]
not_users_own = auth.get("method", "none") == "none" or set_by_mynode or verify_password(admin["password"], SPECTER_DEFAULT_PASSWORD)
if not not_users_own:
    sys.exit(SKIPPED)

admin["password"] = hash_password(os.environ["SPECTER_PASSWORD"])
admin["encrypted_user_secret"] = None   # Specter makes a new one at the next login
# Service data (only Swan's login and auto-withdrawal settings) is encrypted with the secret
# discarded above and could no longer be read, so remove it. The user reconnects the service.
admin["services"] = []
try:
    os.remove("{}/{}_services.json".format(SPECTER_DIR, admin.get("username", "admin")))
except FileNotFoundError:
    pass
auth["method"] = "passwordonly"
config["auth"] = auth
write_json(USERS_FILE, users)
write_json(CONFIG_FILE, config)
# Always a new file
if os.path.lexists(SET_HASH_FILE):
    os.remove(SET_HASH_FILE)
write_json(SET_HASH_FILE, admin["password"])
EOF
    RESULT=$?
    if [ $RESULT -eq 0 ]; then
        save_app_default_password specter "$SPECTER_PASSWORD"
    elif [ $RESULT -eq 3 ]; then
        # Admin password is the user's own, so it was left alone. Record that, so the app
        # page doesn't show a stale or blank password.
        save_app_password_user_set specter
    else
        exit 1
    fi
    unset SPECTER_PASSWORD
elif ! is_app_password_user_set specter; then
    # Once the user changes the password inside Specter, it is no longer MyNode's. This compares the
    # password and not its hash: Specter makes a new hash at a login when the one it has was made
    # with fewer iterations. Do that here first, so the saved hash stays the same as Specter's.
    SPECTER_PASSWORD=$(head -n 1 /mnt/hdd/mynode/specter/.app_password)
    export SPECTER_PASSWORD
    /usr/bin/mynode-python -I - <<'EOF'
import binascii, hashlib, json, os, sys

SPECTER_DIR = "/mnt/hdd/mynode/specter"
USERS_FILE = SPECTER_DIR + "/users.json"
SET_HASH_FILE = SPECTER_DIR + "/.app_password_hash"
CHANGED = 3

# Same format as hash_password() and verify_password() in Specter's util/password.py
def hash_password(password):
    iterations = int(os.environ["SPECTER_HASH_ITERATIONS"])
    salt = binascii.b2a_base64(hashlib.sha256(os.urandom(60)).digest()).strip()
    pwdhash = binascii.b2a_base64(hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)).strip().decode()
    return {"salt": salt.decode(), "pwdhash": pwdhash, "iterations": iterations}

def verify_password(stored, password):
    pwdhash = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), stored["salt"].encode(), stored.get("iterations", 10000))
    return pwdhash == binascii.a2b_base64(stored["pwdhash"])

def write_json(path, data):
    with open(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f:
        json.dump(data, f, indent=4)
    os.chmod(path, 0o600)

try:
    users = json.load(open(USERS_FILE))
except (FileNotFoundError, ValueError):
    sys.exit(0)
admin = next((u for u in users if u.get("id") == "admin"), None)
if admin is None or not verify_password(admin["password"], os.environ["SPECTER_PASSWORD"]):
    sys.exit(CHANGED)
if admin["password"].get("iterations", 10000) < int(os.environ["SPECTER_HASH_ITERATIONS"]):
    admin["password"] = hash_password(os.environ["SPECTER_PASSWORD"])
    write_json(USERS_FILE, users)
# Always a new file
if os.path.lexists(SET_HASH_FILE):
    os.remove(SET_HASH_FILE)
write_json(SET_HASH_FILE, admin["password"])
EOF
    if [ $? -eq 3 ]; then
        save_app_password_user_set specter
    fi
    unset SPECTER_PASSWORD
fi
set -x
