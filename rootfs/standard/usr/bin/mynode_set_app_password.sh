#!/bin/bash

# Set a custom login password for an app from Settings.
# Usage: mynode_set_app_password.sh <rtl|thunderhub|lndg|lndboss|specter>   (new password read from stdin)

source /usr/share/mynode/mynode_functions.sh

set -e

APP="$1"
IFS= read -r PASSWORD

if [ -z "$PASSWORD" ]; then
    echo "ERROR: No password given. Password not changed."
    exit 1
fi

# The user already knows this password, so unlike a generated one it is not saved for the app
# page to show; the page shows it as user configured instead. Run as the app's own user, which
# owns the app's storage folder.
function save_user_set_as_app_user() {
    runuser -u "$1" -- /bin/bash -e -c 'source /usr/share/mynode/mynode_functions.sh; save_app_password_user_set "$1"' bash "$1"
}

# Nothing else runs as the app's user while its files are changed. The app starts again at the end,
# also when the change fails. LndBoss runs in a container, so it can stay on.
function stop_app_until_exit() {
    trap 'rc=$?; systemctl is-enabled --quiet "$APP" && systemctl start --no-block "$APP" || true; exit $rc' EXIT
    systemctl stop "$APP"
}

case "$APP" in
    rtl)
        stop_app_until_exit
        # Run as RTL's own user
        export RTL_PASSWORD="$PASSWORD"
        runuser -u rtl -- /usr/bin/mynode-python -I - <<'EOF'
import hashlib, os, re
path = "/mnt/hdd/mynode/rtl/RTL-Config.json"
digest = hashlib.sha256(os.environ["RTL_PASSWORD"].encode("utf-8")).hexdigest()
with open(path) as f:
    text = f.read()
text, count = re.subn(r'"multiPassHashed":.*', lambda m: '"multiPassHashed": "{}",'.format(digest), text)
if count == 0:
    raise SystemExit("multiPassHashed not found in " + path)
with open(path, "w") as f:
    f.write(text)
EOF
        unset RTL_PASSWORD
        save_user_set_as_app_user rtl
        ;;
    thunderhub)
        stop_app_until_exit
        # Run as Thunderhub's own user
        export THUNDERHUB_PASSWORD="$PASSWORD"
        runuser -u thunderhub -- /usr/bin/mynode-python -I - <<'EOF'
import bcrypt, os, re
path = "/mnt/hdd/mynode/thunderhub/thub_config.yaml"
password_hash = bcrypt.hashpw(os.environ["THUNDERHUB_PASSWORD"].encode("utf-8"), bcrypt.gensalt()).decode("ascii")
master_password_value = "thunderhub-{}".format(password_hash)
with open(path) as f:
    text = f.read()
text, count = re.subn(r"^masterPassword:.*", "masterPassword: '{}'".format(master_password_value), text, flags=re.MULTILINE)
if count == 0:
    raise SystemExit("masterPassword not found in " + path)
with open(path, "w") as f:
    f.write(text)
EOF
        unset THUNDERHUB_PASSWORD
        save_user_set_as_app_user thunderhub
        ;;
    lndg)
        stop_app_until_exit
        # Run as LNDg's own user, but not with LNDg's own programs. The hash is in the format of
        # Django's PBKDF2PasswordHasher, which LNDg uses (and pre_lndg.sh checks).
        export LNDG_PASSWORD="$PASSWORD"
        runuser -u lndg -- /usr/bin/mynode-python -I - <<'EOF'
import base64, hashlib, os, secrets, sqlite3
ITERATIONS = 1000000
salt = secrets.token_hex(16)
digest = hashlib.pbkdf2_hmac("sha256", os.environ["LNDG_PASSWORD"].encode("utf-8"), salt.encode("ascii"), ITERATIONS)
value = "pbkdf2_sha256${}${}${}".format(ITERATIONS, salt, base64.b64encode(digest).decode("ascii"))
# rw: never creates a missing database
db = sqlite3.connect("file:/mnt/hdd/mynode/lndg/data/db.sqlite3?mode=rw", uri=True)
with db:
    count = db.execute("UPDATE auth_user SET password = ? WHERE username = 'admin'", (value,)).rowcount
if count != 1:
    raise SystemExit("LNDg has no admin user")
EOF
        unset LNDG_PASSWORD
        save_user_set_as_app_user lndg
        ;;
    lndboss)
        # Run as LndBoss's own user. LndBoss reads auth.json at each login, so no restart is needed,
        # and the new file takes the old one's place in one step.
        export LNDBOSS_PASSWORD="$PASSWORD"
        runuser -u lndboss -- /usr/bin/mynode-python -I - <<'EOF'
import bcrypt, json, os
path = "/mnt/hdd/mynode/lndboss/auth.json"
try:
    with open(path) as f:
        username = json.load(f).get("username") or "admin"
except (OSError, ValueError, AttributeError):
    username = "admin"
password_hash = bcrypt.hashpw(os.environ["LNDBOSS_PASSWORD"].encode("utf-8"), bcrypt.gensalt()).decode("ascii")
with open(os.open(path + ".new", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f:
    json.dump({"username": username, "passwordHash": password_hash}, f, indent=2)
os.chmod(path + ".new", 0o600)
os.replace(path + ".new", path)
EOF
        unset LNDBOSS_PASSWORD
        save_user_set_as_app_user lndboss
        ;;
    specter)
        # Specter also keeps users in memory and writes users.json itself
        stop_app_until_exit
        # Run as Specter's own user
        export SPECTER_PASSWORD="$PASSWORD"
        runuser -u specter -- /usr/bin/mynode-python -I - <<'EOF'
import binascii, hashlib, json, os

SPECTER_DIR = "/mnt/hdd/mynode/specter"
CONFIG_FILE = SPECTER_DIR + "/config.json"
USERS_FILE = SPECTER_DIR + "/users.json"
# MyNode's settings, for a Specter that has none yet
CONFIG_TEMPLATE = "/usr/share/mynode_apps/specter/app_data/specter.conf"

# Same format as hash_password() in Specter's user.py (and pre_specter.sh)
def hash_password(password):
    salt = binascii.b2a_base64(hashlib.sha256(os.urandom(60)).digest()).strip()
    pwdhash = binascii.b2a_base64(hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 10000)).strip().decode()
    return {"salt": salt.decode(), "pwdhash": pwdhash}

def write_json(path, data):
    with open(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f:
        json.dump(data, f, indent=4)
    os.chmod(path, 0o600)

config = json.load(open(CONFIG_FILE if os.path.isfile(CONFIG_FILE) else CONFIG_TEMPLATE))
users = json.load(open(USERS_FILE)) if os.path.isfile(USERS_FILE) else []
admin = next((u for u in users if u.get("id") == "admin"), None)
if admin is None:
    # What Specter creates on its first start, see load_users() in Specter's user_manager.py
    admin = {"id": "admin", "username": "admin", "is_admin": True}
    users.insert(0, admin)
admin["password"] = hash_password(os.environ["SPECTER_PASSWORD"])
admin["encrypted_user_secret"] = None   # Specter makes a new one at the next login
# Service data (only Swan's login and auto-withdrawal settings) is encrypted with the secret
# discarded above and could no longer be read, so remove it. The user reconnects the service.
admin["services"] = []
try:
    os.remove("{}/{}_services.json".format(SPECTER_DIR, admin.get("username", "admin")))
except FileNotFoundError:
    pass
auth = config.get("auth", {})
auth["method"] = "passwordonly"
config["auth"] = auth
write_json(USERS_FILE, users)
write_json(CONFIG_FILE, config)
EOF
        unset SPECTER_PASSWORD
        save_user_set_as_app_user specter
        ;;
    *)
        echo "ERROR: Unsupported app: $APP"
        exit 1
        ;;
esac
