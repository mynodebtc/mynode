#!/bin/bash

# Check a downloaded release against its signed hash list.
#
# Usage: mynode_verify_release.sh <tarball> <hash list> <rsa-4096 signature> <slh-dsa signature> <device type> <beta: 0|1>
#
# Exits 0 only when the RSA-4096 and SLH-DSA signatures of the hash list are valid, the list is
# one line naming a tarball for this device type and release channel, and the tarball has the hash
# on that line.

KEYS=/usr/share/mynode
VERIFIER=/usr/bin/mynode_verify_signature.py

fail() {
    echo "Release check failed: $1"
    exit 1
}

if [ $# -ne 6 ]; then
    echo "Usage: $0 <tarball> <hash list> <rsa-4096 signature> <slh-dsa signature> <device type> <beta: 0|1>"
    exit 2
fi
TARBALL=$1
HASH_LIST=$2
RSA4096_SIG=$3
SLHDSA_SIG=$4
DEVICE=$5
BETA=$6

[[ "$DEVICE" =~ ^[a-z0-9]+$ ]] || fail "unknown device type '$DEVICE'"

openssl dgst -sha256 -verify $KEYS/mynode_release_rsa4096.pub -signature "$RSA4096_SIG" "$HASH_LIST" || fail "RSA-4096 signature"
/usr/bin/python3 $VERIFIER slh-dsa-sha2-256s $KEYS/mynode_release_slhdsa.pub "$SLHDSA_SIG" "$HASH_LIST" || fail "SLH-DSA signature"

[ "$(wc -l < "$HASH_LIST")" = "1" ] || fail "hash list is not one line"
LINE=$(cat "$HASH_LIST")
PATTERN="^([0-9a-f]{64})  mynode_release_([A-Za-z0-9._-]+)_${DEVICE}\.tar\.gz$"
[[ "$LINE" =~ $PATTERN ]] || fail "hash list is not for $DEVICE"
HASH=${BASH_REMATCH[1]}
VERSION=${BASH_REMATCH[2]}

if [ "$BETA" = "1" ]; then
    [[ "$VERSION" == beta_* ]] || fail "$VERSION is not a beta"
else
    [[ "$VERSION" != beta_* ]] || fail "$VERSION is a beta"
fi

[ "$(sha256sum "$TARBALL" | cut -c1-64)" = "$HASH" ] || fail "tarball does not match the hash list"

echo "Release check passed: $VERSION"
exit 0
