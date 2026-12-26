#!/bin/bash

# This will run prior to launching the application

# The backend's cache and the database
cd /mnt/hdd/mynode/mempool || exit 1
mkdir -p data mysql/data

# The database gets new passwords on every start. A new database is made with the ones in
# database.env, which the backend reads too. One that is there already changes to them when it
# starts and runs passwords.sql ("command" in mempool.json).
umask 077
PASSWORD=$(openssl rand -hex 24) || exit 1
ROOT_PASSWORD=$(openssl rand -hex 24) || exit 1
cat << EOF > database.env
MYSQL_PASSWORD=$PASSWORD
MYSQL_ROOT_PASSWORD=$ROOT_PASSWORD
DATABASE_PASSWORD=$PASSWORD
EOF
cat << EOF > mysql/data/passwords.sql
ALTER USER IF EXISTS 'mempool'@'%' IDENTIFIED BY '$PASSWORD';
ALTER USER IF EXISTS 'root'@'%' IDENTIFIED BY '$ROOT_PASSWORD';
EOF
