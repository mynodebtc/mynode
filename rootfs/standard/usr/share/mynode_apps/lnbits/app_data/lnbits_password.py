#!/usr/bin/env python3

# Reads and sets the password of the LNbits super user account in LNbits' database. Runs as the
# lnbits user (see pre_lnbits.sh and reset_lnbits_super_user_pwd in device_info.py).
#
# Usage, with the password on stdin for check and set:
#   check - exit 0 if that password still works (or there is nothing to check), 3 if it does not
#   set   - give the account that password if it has none, and print who set the one it has
#   clear - remove the account's password, so the next start of LNbits sets a new one

import json
import os
import sqlite3
import sys

from bcrypt import checkpw, gensalt, hashpw

DATA_FOLDER = "/mnt/hdd/mynode/lnbits/"
DATABASE = DATA_FOLDER + "database.sqlite3"

WRONG_PASSWORD = 3


def read_super_user_id():
    # Written by LNbits on every start once the admin UI is enabled
    with open(DATA_FOLDER + ".super_user") as f:
        return f.read().strip()


def open_database():
    # rw: unlike a plain connect, it never creates a missing database. The setup copy of LNbits
    # may be writing to it, so wait for its lock.
    return sqlite3.connect("file:" + DATABASE + "?mode=rw", uri=True, timeout=30)


def read_account(db, super_user_id):
    return db.execute(
        "SELECT username, password_hash, extra FROM accounts WHERE id = ?", (super_user_id,)
    ).fetchone()


def check(password):
    if not os.path.exists(DATA_FOLDER + ".super_user"):
        # LNbits has not run with the admin UI on, so there is no account to check against
        return 0

    db = open_database()
    row = read_account(db, read_super_user_id())
    db.close()
    if not row or not row[1]:
        return 0
    return 0 if checkpw(password.encode(), row[1].encode()) else WRONG_PASSWORD


def set_password(password):
    super_user_id = read_super_user_id()
    db = open_database()
    row = read_account(db, super_user_id)
    if row is None:
        raise SystemExit("LNbits super user account not found")

    username, password_hash, extra = row
    if password_hash:
        # The account already has a password, so the user set it themselves
        print("user")
    else:
        # Clearing "env" as the provider is what closes the first install page
        extra = json.loads(extra or "{}")
        extra["provider"] = "lnbits"
        db.execute(
            "UPDATE accounts SET username = ?, password_hash = ?, extra = ? WHERE id = ?",
            (username or "admin", hashpw(password.encode(), gensalt()).decode(),
             json.dumps(extra), super_user_id),
        )
        db.commit()
        print("mynode")
    db.close()
    return 0


def clear_password():
    super_user_id = read_super_user_id()
    db = open_database()
    db.execute("UPDATE accounts SET password_hash = NULL WHERE id = ?", (super_user_id,))
    db.commit()
    db.close()
    return 0


def main():
    if len(sys.argv) != 2 or sys.argv[1] not in ("check", "set", "clear"):
        raise SystemExit("usage: lnbits_password.py check|set|clear  (password on stdin)")
    if sys.argv[1] == "clear":
        return clear_password()

    password = sys.stdin.read().strip()
    if not password:
        raise SystemExit("no password given on stdin")
    if sys.argv[1] == "check":
        return check(password)
    return set_password(password)


if __name__ == "__main__":
    sys.exit(main())
