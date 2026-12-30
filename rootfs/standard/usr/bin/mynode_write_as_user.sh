#!/bin/bash

# Writes a file in a folder that belongs to another user, with the contents it reads from stdin. The
# file is the user's, and is never half written. No program runs as the user for it.
#
# Usage: mynode_write_as_user.sh <user> <mode> <file> < <contents>

if [ $# -ne 3 ]; then
    echo "Usage: mynode_write_as_user.sh <user> <mode> <file> < <contents>" >&2
    exit 1
fi

if ! /usr/bin/python3 -I -c '
import os, pwd, secrets, shutil, sys
account = pwd.getpwnam(sys.argv[1])
mode = int(sys.argv[2], 8)
folder, name = os.path.split(sys.argv[3])
# The rest happens in the folder that was opened here, whatever its path leads to later
folder_fd = os.open(folder, os.O_RDONLY | os.O_DIRECTORY)
if os.fstat(folder_fd).st_uid != account.pw_uid:
    sys.exit("{} does not belong to {}".format(folder, account.pw_name))
tmp = "{}.{}".format(name, secrets.token_hex(4))
fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=folder_fd)
try:
    with os.fdopen(fd, "wb") as f:
        shutil.copyfileobj(sys.stdin.buffer, f)
        f.flush()
        os.fchown(f.fileno(), account.pw_uid, account.pw_gid)
        os.fchmod(f.fileno(), mode)
    os.replace(tmp, name, src_dir_fd=folder_fd, dst_dir_fd=folder_fd)
except BaseException:
    os.unlink(tmp, dir_fd=folder_fd)
    raise
' "$1" "$2" "$3"; then
    echo "ERROR: could not write $3" >&2
    exit 1
fi
