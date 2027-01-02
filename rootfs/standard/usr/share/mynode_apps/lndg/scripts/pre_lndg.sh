#!/bin/bash

source /usr/share/mynode/mynode_config.sh
source /usr/share/mynode/mynode_functions.sh

set -e

# Only LNDg uses these folders. nginx does not read from them.
chmod 700 /opt/mynode/lndg /mnt/hdd/mynode/lndg

# LNDg has its own LND macaroon (see mynode_app_credentials.sh). Its container reaches LND at the
# device's address.
sed -i -E \
    -e "s|^LND_MACAROON_PATH = .*|LND_MACAROON_PATH = '$APP_CREDENTIALS_DIR/lndg/lnd.macaroon'|" \
    -e "s#^LND_RPC_SERVER = '(localhost|127\.0\.0\.1):#LND_RPC_SERVER = 'host.docker.internal:#" \
    /opt/mynode/lndg/lndg/settings.py

# The container cannot write in the install folder, so supervisord's logs are with the data. LNDg's own
# log, which its Logs page shows, has the same file name and is in the data folder itself.
mkdir -p /mnt/hdd/mynode/lndg/logs
if [ ! -L /opt/mynode/lndg/logs ]; then
    mv -f /opt/mynode/lndg/logs/* /mnt/hdd/mynode/lndg/logs/ 2> /dev/null || true
    rm -rf /opt/mynode/lndg/logs
    ln -s /mnt/hdd/mynode/lndg/logs /opt/mynode/lndg/logs
fi

# Work out whose admin password is in the LNDg database: "default" (the old "bolt" default),
# "mynode" (the last one MyNode set), "unknown" (never tracked, e.g. the random one LNDg sets
# on a fresh install) or "user" (set from the MyNode settings page)
export APP_PASSWORD_USER_SET
# The iteration count in the hashes LNDg's Django makes
LNDG_HASH_ITERATIONS=$(grep -m 1 -ohP '^    iterations = \K[0-9_]+' /opt/mynode/lndg/.venv/lib/python3*/site-packages/django/contrib/auth/hashers.py || true)
export LNDG_HASH_ITERATIONS
PASSWORD_OWNER=$(/usr/bin/mynode-python -I - <<'EOF'
import base64, hashlib, hmac, os, secrets, sqlite3
DIR = "/mnt/hdd/mynode/lndg/"
# Django hash of the last password MyNode set
SET_HASH_FILE = DIR + ".app_password_hash"

def read(path):
    try:
        with open(path) as f:
            return f.read().strip()
    except FileNotFoundError:
        return None

# rw, not ro: reading has to roll back a journal left by an interrupted write.
# Unlike a plain connect, it never creates a missing database.
db = sqlite3.connect("file:" + DIR + "data/db.sqlite3?mode=rw", uri=True)
row = db.execute("SELECT password FROM auth_user WHERE username = 'admin'").fetchone()
value = row[0] if row else ""

# Same check as Django's PBKDF2PasswordHasher, which LNDg uses
def verifies(password):
    try:
        algorithm, iterations, salt, digest = value.split("$", 3)
        if algorithm != "pbkdf2_sha256":
            return False
        computed = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), int(iterations))
    except ValueError:
        return False
    return hmac.compare_digest(base64.b64encode(computed).decode("ascii"), digest)

if verifies("bolt"):
    print("default")
    raise SystemExit

set_value = read(SET_HASH_FILE)
saved = read(DIR + ".app_password")
# The password MyNode saved is still LNDg's if it works, whatever its hash: Django makes a new hash at
# a sign-in when the one it has was made with another iteration count. Do that here first, so the
# saved hash stays the same as LNDg's.
if saved and saved != os.environ["APP_PASSWORD_USER_SET"] and verifies(saved):
    iterations = int(os.environ["LNDG_HASH_ITERATIONS"] or 0)
    if iterations and int(value.split("$")[1]) != iterations:
        salt = secrets.token_hex(16)
        digest = hashlib.pbkdf2_hmac("sha256", saved.encode("utf-8"), salt.encode("ascii"), iterations)
        value = "pbkdf2_sha256${}${}${}".format(iterations, salt, base64.b64encode(digest).decode("ascii"))
        with db:
            db.execute("UPDATE auth_user SET password = ? WHERE username = 'admin'", (value,))
    if set_value != value:
        # Always a new file
        if os.path.lexists(SET_HASH_FILE):
            os.remove(SET_HASH_FILE)
        with open(SET_HASH_FILE, "x") as f:
            f.write(value)
        set_value = value
if set_value is None:
    # Untracked, unless it was set from the settings page before MyNode tracked one
    print("user" if saved == os.environ["APP_PASSWORD_USER_SET"] else "unknown")
else:
    print("mynode" if set_value == value else "user")
EOF
)

if [ "$PASSWORD_OWNER" = "default" ] || [ "$PASSWORD_OWNER" = "unknown" ] || \
   { [ "$PASSWORD_OWNER" = "mynode" ] && ! has_app_password lndg; }; then
    # Old default or a password nobody was shown, or MyNode's own password that was cleared
    # by a reinstall or reset
    LNDG_ADMIN_PASSWORD=$(generate_app_password)
    export LNDG_ADMIN_PASSWORD
    cd /opt/mynode/lndg
    .venv/bin/python manage.py shell -c "
import os
from django.contrib.auth import get_user_model
admin = get_user_model().objects.get(username='admin')
admin.set_password(os.environ['LNDG_ADMIN_PASSWORD'])
admin.save()
# Always a new file
hash_file = '/mnt/hdd/mynode/lndg/.app_password_hash'
if os.path.lexists(hash_file):
    os.remove(hash_file)
with open(hash_file, 'x') as f:
    f.write(admin.password)
"
    save_app_default_password lndg "$LNDG_ADMIN_PASSWORD"
    unset LNDG_ADMIN_PASSWORD
elif [ "$PASSWORD_OWNER" = "user" ]; then
    save_app_password_user_set lndg
fi
