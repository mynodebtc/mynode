#!/bin/bash

set -x
#set -e

source /usr/share/mynode/mynode_config.sh

BETA=0
EXPECTED_VERSION=""
while test $# -gt 0
do
    case "$1" in
        beta) echo "Installing a beta..."
            BETA=1
            ;;
        expect) shift
            EXPECTED_VERSION="$1"
            echo "Expecting version ${EXPECTED_VERSION}..."
            ;;
        *) echo "Unknown Argument: $1"
            exit 1
            ;;
    esac
    shift
done

# Setup
rm -rf /opt/mynode_release_latest.tar.gz
rm -rf /opt/mynode_release_latest.sums*
rm -rf /opt/mynode_release.pub
rm -rf /opt/upgrade/
mkdir -p /opt/upgrade/
mkdir -p /home/admin/upgrade_logs/
chmod 700 /home/admin/upgrade_logs/

# Download a release file, keeping the product key in its URL out of wget's output. The timeout only
# applies while no data arrives at all, so it does not stop a slow download.
download_release_file() {
    { torify wget --read-timeout=120 "$1" -O "$2" || wget --read-timeout=120 "$1" -O "$2"; } 2>&1 | sed -E "s/product_key=[^&' ]*/product_key=<hidden>/g"
    return ${PIPESTATUS[0]}
}

# Download Latest (untraced, since the URLs hold the product key)
set +x
if [ $BETA = 0 ]; then
    download_release_file "$UPGRADE_DOWNLOAD_URL" /opt/mynode_release_latest.tar.gz
    download_release_file "$UPGRADE_DOWNLOAD_SIGNATURE_URL" /opt/mynode_release_latest.sha256
else
    download_release_file "$UPGRADE_BETA_DOWNLOAD_URL" /opt/mynode_release_latest.tar.gz
    download_release_file "$UPGRADE_BETA_DOWNLOAD_SIGNATURE_URL" /opt/mynode_release_latest.sha256
fi
# Signed hash list and its RSA-4096 and SLH-DSA signatures
RELEASE_URL="$UPGRADE_DOWNLOAD_URL"
if [ $BETA = 1 ]; then
    RELEASE_URL="$UPGRADE_BETA_DOWNLOAD_URL"
fi
for f in sums sums.rsa4096 sums.slhdsa; do
    download_release_file "${RELEASE_URL}&file=${f}" /opt/mynode_release_latest.${f}
done
set -x

VERIFIED=0
for KEY in /usr/share/mynode/mynode_release_rsa2048.pub /usr/share/mynode/mynode_release_rsa4096.pub; do
    if openssl dgst -sha256 -verify $KEY -signature /opt/mynode_release_latest.sha256 /opt/mynode_release_latest.tar.gz; then
        VERIFIED=1
        break
    fi
done
if [ $VERIFIED -ne 1 ]; then
    echo "UPGRADE FAILED! Hash did not match!" >> /var/log/upgrade.log
    exit 1
fi

# Check the RSA-4096 and SLH-DSA signatures of the hash list. The result is kept for the Status page.
# Set REQUIRE_RELEASE_SIGNATURES to 1 to stop the upgrade when the check fails.
REQUIRE_RELEASE_SIGNATURES=0
RELEASE_CHECK_FILE=/home/bitcoin/.mynode/release_signature_check
/bin/bash /usr/bin/mynode_verify_release.sh /opt/mynode_release_latest.tar.gz \
    /opt/mynode_release_latest.sums /opt/mynode_release_latest.sums.rsa4096 \
    /opt/mynode_release_latest.sums.slhdsa "$DEVICE_TYPE" $BETA > ${RELEASE_CHECK_FILE}.tmp 2>&1
RELEASE_CHECK=$?
cat ${RELEASE_CHECK_FILE}.tmp
mv -f ${RELEASE_CHECK_FILE}.tmp $RELEASE_CHECK_FILE
if [ $RELEASE_CHECK -ne 0 ] && [ $REQUIRE_RELEASE_SIGNATURES = 1 ]; then
    echo "UPGRADE FAILED! Release signatures did not verify!" >> /var/log/upgrade.log
    exit 1
fi

# Extract to temp location
tar -xf /opt/mynode_release_latest.tar.gz -C /opt/upgrade/

# Stop before changing anything if the download is not the expected version (exit 3)
VERSION=$(cat /opt/upgrade/out/rootfs_${DEVICE_TYPE}/usr/share/mynode/version)
if [ "$EXPECTED_VERSION" != "" ] && [ "$VERSION" != "$EXPECTED_VERSION" ]; then
    echo "UPGRADE STOPPED! Downloaded version '${VERSION}' is not ${EXPECTED_VERSION}" >> /var/log/upgrade.log
    exit 3
fi

# Marks the upgrade as incomplete until the post upgrade script succeeds
touch $UPGRADE_ERROR_FILE

# Clear beta install marking
rm -f /usr/share/mynode/beta_version

# Clear files before installing/overwriting new ones
rm -rf /var/www/mynode/static/images/screenshots
for d in /usr/share/mynode_apps/*/screenshots ; do
    rm -rf "$d"
done

# Install files (migrate all to rsync?)
if [ $IS_X86 = 1 ] || [ $IS_ARM64 = 1 ] || [ $IS_ROCKPI4 = 1 ] || [ $IS_RASPI5 = 1 ]; then
    rsync -r -K /opt/upgrade/out/rootfs_${DEVICE_TYPE}/* / 2>&1
else
    cp -rf /opt/upgrade/out/rootfs_${DEVICE_TYPE}/* / 2>&1
fi
sleep 1
sync /
sleep 1

VERSION=$(cat /usr/share/mynode/version)

# Clear old upgrade logs
rm -f /home/admin/upgrade_logs/upgrade_log_${VERSION}_post_*
rm -f /home/admin/upgrade_logs/upgrade_log_latest_post_*

# Run post upgrade script
for i in {1..5}
do
    /bin/bash /usr/bin/mynode_post_upgrade.sh 2>&1
    RC=$?
    if [ "${RC}" -eq "0" ]; then
        rm -f $UPGRADE_ERROR_FILE
        break
    fi
    printf "\n\n\n"
    printf "##################################################\n"
    printf "Post upgrade script failed attempt $i. Retrying.  \n"
    printf "##################################################\n"
    printf "\n\n\n"
    sleep 10s
done

# Report the upgrade as incomplete if any component was skipped
if [ -f $UPGRADE_INCOMPLETE_FILE ]; then
    touch $UPGRADE_ERROR_FILE
fi
chown -R admin:admin /home/admin/upgrade_logs
sync