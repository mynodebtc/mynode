#!/bin/bash

source /usr/share/mynode/mynode_device_info.sh
source /usr/share/mynode/mynode_config.sh
source /usr/share/mynode/mynode_functions.sh
source /usr/share/mynode/mynode_app_versions.sh

set -x
set -e

# Make sure time is in the log
date

# Mark we are upgrading
echo "upgrading" > $MYNODE_STATUS_FILE

# Components that fail to upgrade are skipped so the rest can finish, and are
# recorded so the upgrade is reported as incomplete
rm -f $UPGRADE_INCOMPLETE_FILE /tmp/upgrade_incomplete $UPGRADE_FAILED_STEP_FILE
function upgrade_component_failed()
{
    echo "$1"
    touch $UPGRADE_INCOMPLETE_FILE
    echo "$1" >> $UPGRADE_FAILED_STEP_FILE || true
    # v0.3.54 and older keep this in /tmp, and their upgrade script is the one that runs this
    # script and checks it afterwards. Can be removed once upgrades from those versions are rare.
    touch /tmp/upgrade_incomplete || true
}

# Saves the step that stops this script, as "<line in this script>: <command>", for the check-in.
# Bash gives the command as it is written here, with its variables not filled in.
function save_failed_step()
{
    # Failures don't stop the script while "set -e" is off
    [[ $- == *e* ]] || return 0
    echo "${BASH_LINENO[${#FUNCNAME[@]}-2]}: ${1//[[:space:]]/ }" > $UPGRADE_FAILED_STEP_FILE || true
}
set -E
trap 'save_failed_step "$BASH_COMMAND"' ERR

# Shut down main services to save memory and CPU
/usr/bin/mynode_stop_critical_services.sh

# Don't let automatic OS security updates use apt at the same time
pause_automatic_os_updates

# Remove the old setting to download upgrades via tor
rm -f /mnt/hdd/mynode/settings/torify_apt_get /mnt/hdd/mynode/settings/.torify_apt_get
rm -f /home/bitcoin/.mynode/torify_apt_get /home/bitcoin/.mynode/.torify_apt_get

# Delete ramlog to prevent ram issues (remake necessary folders)
rm -rf /var/log/*
install -d -m 750 -o root -g www-data /var/log/nginx
if [ $IS_RASPI = 1 ] || [ $IS_X86 = 1 ]; then
    log2ram write || true
    log2ram stop || true
fi

# Import the keys that sign app releases (see check_gpg_signer). They ship in the rootfs, so this
# works without a keyserver, and also runs for app installs. Update them with
# scripts/check_release_keys.sh in the repository.
gpg --batch --import /usr/share/mynode/release_keys/*.asc || true

# Skip base upgrades if we are doing an app install / uninstall
if ! skip_base_upgrades ; then

    # Update SD card
    mkdir -p /etc/torrc.d

    # Remove macOS metadata files (._*, .DS_Store) shipped by older releases
    find -H / /home /lib /opt /usr /var -maxdepth 1 -type f \( -name '._*' -o -name '.DS_Store' \) -delete || true
    find /etc /home/admin /home/bitcoin /lib/systemd /opt/mynode /usr/bin /usr/share /var/pynode /var/www -xdev -type f \( -name '._*' -o -name '.DS_Store' \) -delete || true

    # Initialize Users
    /usr/bin/mynode_initialize_users.sh

    # Migrate from version file to version+install combo
    /usr/bin/mynode_migrate_version_files.sh

    # PwnKit vulnerability mitigation
    if [ -f /usr/bin/pkexec ]; then
        chmod 0755 /usr/bin/pkexec
    fi

    # Stop and disable any old services
    systemctl disable https || true
    systemctl stop https || true
    systemctl disable tls_proxy || true
    systemctl stop tls_proxy || true
    rm -f /etc/systemd/system/https.service /etc/systemd/system/tls_proxy.service


    # Check if any dpkg installs have failed and correct
    dpkg --configure -a


    # Add sources
    apt-get -y install apt-transport-https
    # Tor (arm32 support was dropped)
    if [ $IS_64_BIT = 1 ]; then
        add_tor_repo
    fi
    # Add I2P Repo
    /bin/bash /usr/share/mynode/scripts/add_i2p_repo.sh

    # Remove or update old repos
    if [ -f /mnt/hdd/mynode/settings/tor_repo_disabled ]; then
        remove_tor_repo
    fi
    if [ "$DEBIAN_CODENAME" = "buster" ]; then
        # Disable tor repo on buster
        remove_tor_repo

        # Disable i2pd repo on buster
        sed -i 's|^deb|#deb|g' /etc/apt/sources.list.d/i2pd.list

        # Migrate buster repos to archive
        sed -i 's|deb.debian.org/debian|archive.debian.org/debian|g' /etc/apt/sources.list
        # Security updates and Raspbian (32-bit) can use other servers, so match the release name.
        # Raspbian has its own archive.
        sed -i -E 's#(https?://)[^[:space:]]+([[:space:]]+buster/updates[[:space:]])#\1archive.debian.org/debian-security\2#' /etc/apt/sources.list
        sed -i -E 's#(https?://)[^[:space:]]+/raspbian/?([[:space:]]+buster[[:space:]]+main)#\1legacy.raspbian.org/raspbian/\2#' /etc/apt/sources.list

        # Migrate old buster backports to archive
        sed -i 's|deb.debian.org/debian buster-backports|archive.debian.org/debian buster-backports|g' /etc/apt/sources.list
        # Add backports repo
        grep -qxF "deb http://archive.debian.org/debian buster-backports main" /etc/apt/sources.list  || echo "deb http://archive.debian.org/debian buster-backports main" >> /etc/apt/sources.list
    
        # Comment out nodesource repo for buster (doesn't work anymore)
        sed -i 's|^deb|#deb|' /etc/apt/sources.list.d/nodesource.list
    fi
    if [ "$DEBIAN_CODENAME" = "bullseye" ]; then
        # The Tor Project no longer serves bullseye
        remove_tor_repo

        # Migrate bullseye security updates to archive. The usual servers still list the packages, but
        # no longer have them. Matches the release name, since images use different servers and paths.
        sed -i -E 's#(https?://)[^[:space:]]+([[:space:]]+bullseye-security[[:space:]])#\1archive.debian.org/debian-security\2#' /etc/apt/sources.list
    fi
    # NodeSource removed its per-codename repos (e.g. "node_18.x bookworm main"), which now 404 and
    # make apt-get update fail. Move an old entry to "nodistro", keeping its Node version, before updating.
    if [ -f /etc/apt/sources.list.d/nodesource.list ] && grep -q "^deb .*deb\.nodesource\.com/node_" /etc/apt/sources.list.d/nodesource.list && ! grep -q "^deb .* nodistro main" /etc/apt/sources.list.d/nodesource.list; then
        OLD_NODE_REPO_VERSION=$(sed -n 's|^deb .*deb\.nodesource\.com/node_\([0-9]*\.x\).*|\1|p' /etc/apt/sources.list.d/nodesource.list | head -n 1)
        if [ "$OLD_NODE_REPO_VERSION" != "" ]; then
            echo "Repairing stale NodeSource apt repo entry (codename -> nodistro) for node_${OLD_NODE_REPO_VERSION}"
            echo "deb [arch=$(dpkg --print-architecture) signed-by=/usr/share/keyrings/nodesource.gpg] https://deb.nodesource.com/node_${OLD_NODE_REPO_VERSION} nodistro main" > /etc/apt/sources.list.d/nodesource.list
        fi
    fi

    # Raspbian mirrors
    #if [ $IS_RASPI = 1 ]; then
    #    grep -qxF "deb http://plug-mirror.rcac.purdue.edu/raspbian/ ${DEBIAN_CODENAME} main" /etc/apt/sources.list  || echo "deb http://plug-mirror.rcac.purdue.edu/raspbian/ ${DEBIAN_CODENAME} main" >> /etc/apt/sources.list
    #    grep -qxF "deb http://mirrors.ocf.berkeley.edu/raspbian/raspbian ${DEBIAN_CODENAME} main" /etc/apt/sources.list  || echo "deb http://mirrors.ocf.berkeley.edu/raspbian/raspbian ${DEBIAN_CODENAME} main" >> /etc/apt/sources.list
    #fi

    # Import Keys (app release signing keys are imported from the rootfs above)
    set +e
    if command -v apt-key > /dev/null; then # Not on Debian 13
        apt-key adv --keyserver keyserver.ubuntu.com --recv-keys 648ACFD622F3D138   # Debian Backports
        apt-key adv --keyserver keyserver.ubuntu.com --recv-keys 0E98404D386FA1D9   # Debian Backports
    fi
    gpg --no-default-keyring --keyring /usr/share/keyrings/nodesource.gpg --keyserver keyserver.ubuntu.com --recv-keys 6F71F525282841EEDAF851B42F59B5F99B1BE0B4 # NodeJS
    set -e

    # Check for updates (might auto-install all updates later)
    export DEBIAN_FRONTEND=noninteractive
    apt_get_update

    # Freeze any packages we don't want to update
    if [ $IS_X86 = 1 ]; then
        apt-mark hold grub*
    fi
    apt-mark unhold redis-server || true   # Images from 2020-2022 hold it

    # Upgrade packages, including new kernels
    apt-get -y --with-new-pkgs upgrade

    # Install any new software
    apt-get -y install apt-transport-https lsb-release gnupg
    apt-get -y install fonts-dejavu
    apt-get -y install pv sysstat network-manager unzip pkg-config libpng-dev
    apt-get -y install libffi-dev libssl-dev python3-bottle
    if [ "$DEBIAN_VERSION" -lt "13" ]; then
        apt-get -y install libatlas-base-dev libfreetype6-dev
    else
        apt-get -y install libfreetype-dev
    fi
    apt-get -y -qq install apt-transport-https ca-certificates
    apt-get -y install libgmp-dev automake libtool libltdl-dev libltdl7
    apt-get -y install libevent-dev ncurses-dev
    apt-get -y install libudev-dev libusb-1.0-0-dev python3-venv gunicorn sqlite3 libsqlite3-dev
    apt-get -y install torsocks python3-requests libsystemd-dev libjpeg-dev zlib1g-dev psmisc
    apt-get -y install hexyl libbz2-dev liblzma-dev netcat-openbsd hdparm iotop nut
    apt-get -y install libpq-dev socat btrfs-progs i2pd apparmor pass gdisk xxd
    apt-get -y install cmake pkgconf libcurl4-openssl-dev libjansson-dev libmicrohttpd-dev libsodium-dev
    if [ "$IS_X86" != 1 ] && [ "$DEBIAN_VERSION" -ge 13 ]; then
        apt-get -y install --no-install-recommends g++-12 # Builds Public Pool, see its install script
    fi
    apt-get -y install --no-install-recommends smartmontools nvme-cli
    # nvme-cli enables NVMe over Fabrics units MyNode doesn't use (they fail on kernels without nvme-fabrics)
    systemctl mask nvmf-autoconnect.service nvmf-connect@.service nvmefc-boot-connections.service > /dev/null 2>&1 || true
    # smartmontools enables the smartd daemon, which MyNode doesn't use (the SMART test runs smartctl). It fails
    # when no drive passes SMART through. The unit is smartmontools.service on Debian 12, smartd.service on 10.
    systemctl disable --now smartmontools.service smartd.service > /dev/null 2>&1 || true
    systemctl reset-failed smartmontools.service smartd.service > /dev/null 2>&1 || true
    # The upgrade to Debian 13 installs the exim4 mail server (gpg-wks-server needs one). MyNode doesn't use it, and it
    # fails to start without its log folder, which is deleted above. "local" is the setting nobody has changed.
    if grep -qs "^dc_eximconfig_configtype='local'" /etc/exim4/update-exim4.conf.conf; then
        systemctl disable --now exim4.service > /dev/null 2>&1 || true
        systemctl reset-failed exim4.service > /dev/null 2>&1 || true
    fi

    # Install automatic OS security updates (turned on or off in mynode_unattended_upgrades.sh)
    apt-get -y install unattended-upgrades
    # Debian 13 prepares a change notes database every hour until it works, which it does not with MyNode's Python
    systemctl disable --now apt-listchanges.timer > /dev/null 2>&1 || true

    # Install Java
    apt-get -y install default-jre

    # Install software specific to debian version
    if [[ "$DEBIAN_CODENAME" =~ ^(bullseye|bookworm|trixie)$ ]]; then
        apt-get -y install wireguard
    elif [ "$DEBIAN_CODENAME" == "buster" ]; then
        apt-get -y -t buster-backports install wireguard
    else
        echo "========================================="
        echo "== UNKNOWN DEBIAN VERSION: $DEBIAN_CODENAME"
        echo "== SOME APPS MAY NOT WORK PROPERLY"
        echo "========================================="
    fi

    # Use journald for the fail2ban sshd jail (no auth.log without rsyslog on Debian 12+)
    if [ "$DEBIAN_VERSION" -ge "12" ]; then
        apt-get -y install python3-systemd
        mkdir -p /etc/fail2ban/jail.d
        printf "[sshd]\nbackend = systemd\njournalmatch = _SYSTEMD_UNIT=ssh.service + _COMM=sshd\n" > /etc/fail2ban/jail.d/mynode_sshd.conf
    fi

    # The VPN setup used to install iptables-persistent, which replaces ufw on Debian 12.
    # Remove it and its saved rules, and make sure ufw is installed. The VPN's rules are
    # set up in ufw when the VPN starts.
    if dpkg-query -W -f='${Status}\n' iptables-persistent netfilter-persistent 2>/dev/null | grep -q "ok installed" || \
       ! dpkg-query -W -f='${Status}' ufw 2>/dev/null | grep -q "ok installed"; then
        apt-get -y purge iptables-persistent netfilter-persistent || true
        rm -f /etc/iptables/rules.v4 /etc/iptables/rules.v6
        if [ -f /etc/pivpn/NO_UFW ]; then
            echo 0 > /etc/pivpn/NO_UFW
        fi
    fi
    apt-get -y install ufw

    # Install Openbox GUI
    if [ $IS_X86 = 1 ]; then
        apt-get -y install xorg chromium openbox lightdm
    fi

    # Install device specific packages
    if [ $IS_X86 = 1 ]; then
        apt-get -y install cloud-init
        apt-get -y install intel-microcode || true
        apt-get -y install memtester || true
    fi

    # Use timesyncd for NTP
    apt-get -y purge ntp # (conflicts with systemd-timedatectl)
    apt-get -y purge chrony # (conflicts with systemd-timedatectl)
    if [ $IS_ARMBIAN = 1 ] ; then
        apt-get -y install systemd-timesyncd || true
        timedatectl set-ntp true || true
    fi


    # Install nginx
    install -d -m 750 -o root -g www-data /var/log/nginx || true
    apt-get -y install nginx || true
    apt-get install libnginx-mod-stream || true
    # Install may fail, so we need to edit the default config file and reconfigure
    rm -f /etc/nginx/modules-enabled/50-mod-* || true
    echo "" > /etc/nginx/sites-available/default
    dpkg --configure -a


    # Install Go
    GO_ARCH="unknown"
    GO_SHA256=""
    if [ "$DEVICE_ARCH" == "armv7l" ]; then
        GO_ARCH="armv6l"
        GO_SHA256="$GO_ARMV6L_SHA256"
    elif [ "$DEVICE_ARCH" == "aarch64" ]; then
        GO_ARCH="arm64"
        GO_SHA256="$GO_ARM64_SHA256"
    elif [ "$DEVICE_ARCH" == "x86_64" ]; then
        GO_ARCH="amd64"
        GO_SHA256="$GO_AMD64_SHA256"
    fi
    GO_UPGRADE_URL=https://go.dev/dl/go$GO_VERSION.linux-$GO_ARCH.tar.gz
    CURRENT=""
    if [ -f $GO_VERSION_FILE ]; then
        CURRENT=$(cat $GO_VERSION_FILE)
    fi
    if [ "$CURRENT" != "$GO_VERSION" ]; then
        rm -rf /opt/download
        mkdir -p /opt/download
        cd /opt/download

        wget $GO_UPGRADE_URL -O go.tar.gz
        check_app_download go.tar.gz go $GO_VERSION "$GO_SHA256"
        rm -rf /usr/local/go && tar -C /usr/local -xzf go.tar.gz

        # Mark current version
        echo $GO_VERSION > $GO_VERSION_FILE
    fi
    echo "export GOBIN=/usr/local/go/bin; PATH=\$PATH:/usr/local/go/bin" > /etc/profile.d/go.sh
    grep -qxF '. /etc/profile.d/go.sh' /root/.bashrc || echo '. /etc/profile.d/go.sh' >> /root/.bashrc


    # Install Rust (only needed on 32-bit RPi for building some python wheels)
    if [ ! -f $HOME/.cargo/env ]; then
        RUST_SETUP=$(mktemp)
        wget https://sh.rustup.rs -O $RUST_SETUP
        /bin/bash $RUST_SETUP -y --default-toolchain none
        rm -f $RUST_SETUP
        sync
    fi
    if [ -f $HOME/.cargo/env ]; then
        # Remove old toolchains
        source $HOME/.cargo/env
        TOOLCHAINS=$(rustup toolchain list)
        for toolchain in $TOOLCHAINS; do
            if [[ "$toolchain" == *"linux"* ]] && [[ "$toolchain" != *"${RUST_VERSION}"* ]]; then
                rustup toolchain remove $toolchain || true
            fi
        done
        # Manage rust toolchains
        if [ $IS_RASPI = 1 ] && [ $IS_ARM64 = 0 ]; then
            # Install and use desired version
            rustup install $RUST_VERSION
            rustup default $RUST_VERSION
            rustc --version
        fi
    fi


    # Update Python3
    CURRENT_PYTHON3_VERSION=$(python3 --version)
    # mynode_upgrade_os.sh asks for a rebuild after a Debian release upgrade changes its libraries
    PYTHON_REBUILD_FILE=/home/bitcoin/.mynode/rebuild_python
    if [[ "$CURRENT_PYTHON3_VERSION" != *"Python ${PYTHON_VERSION}"* ]] || [ -f $PYTHON_REBUILD_FILE ]; then
        mkdir -p /opt/download
        cd /opt/download
        rm -rf Python-*

        wget https://www.python.org/ftp/python/${PYTHON_VERSION}/Python-${PYTHON_VERSION}.tar.xz -O python.tar.xz
        check_app_download python.tar.xz python $PYTHON_VERSION "$PYTHON_SHA256"
        tar xf python.tar.xz

        # Build and install python
        cd Python-*
        ./configure
        make -j4
        make install
        #make altinstall # Installs version, but doesn't become default python3
        rm -f $PYTHON_REBUILD_FILE

        # Mark apps using python as needing re-install
        rm -f /home/bitcoin/.mynode/specter_version
        rm -f /home/bitcoin/.mynode/ckbunker_version
        rm -f /home/bitcoin/.mynode/joininbox_version_latest

        cd ~
    else
        echo "Python up to date"
    fi

    # Add to python path
    [ -d /usr/local/lib/python2.7/dist-packages ] && echo "/var/pynode" > /usr/local/lib/python2.7/dist-packages/pynode.pth
    [ -d /usr/local/lib/python3.7/site-packages ] && echo "/var/pynode" > /usr/local/lib/python3.7/site-packages/pynode.pth
    [ -d /usr/local/lib/python3.8/site-packages ] && echo "/var/pynode" > /usr/local/lib/python3.8/site-packages/pynode.pth
    [ -d /usr/local/lib/python3.11/site-packages ] && echo "/var/pynode" > /usr/local/lib/python3.11/site-packages/pynode.pth

    # Remove old python files so new copies are used (files migrated to pynode)
    set +x
    PYNODE_FILES="/var/pynode/*.py"
    for pynode_file in $PYNODE_FILES; do
        echo "Migrating pynode file $pynode_file..."
        pynode_file="$(basename -- $pynode_file)"
        rm -f /var/www/mynode/${pynode_file}    # .py
        rm -f /var/www/mynode/${pynode_file}c   # .pyc
    done
    set -x


    # Install any pip3 software
    PIP_TOOLS="pip==$PYTHON_PIP_VERSION setuptools==$PYTHON_SETUPTOOLS_VERSION wheel==$PYTHON_WHEEL_VERSION packaging==$PYTHON_PACKAGING_VERSION"
    /usr/local/bin/python3 -m pip install $PIP_TOOLS
    
    # PyYAML Workaround (maybe only needed for python 3.10+)
    #echo 'Cython < 3.0' > /tmp/constraint.txt
    #PIP_CONSTRAINT=/tmp/constraint.txt pip3 wheel PyYAML==5.4.1
    #pip3 install 'PyYAML==5.4.1'
    
    /usr/local/bin/python3 -m pip install -r /usr/share/mynode/mynode_pip3_requirements.txt --no-cache-dir

    # Install uv and the Python for apps with their own venv (64-bit only)
    if [ $IS_64_BIT = 1 ]; then
        UV_ARCH="aarch64-unknown-linux-gnu"
        UV_SHA256="$UV_AARCH64_SHA256"
        if [ $IS_X86 = 1 ]; then
            UV_ARCH="x86_64-unknown-linux-gnu"
            UV_SHA256="$UV_X86_64_SHA256"
        fi
        CURRENT=""
        if [ -f $UV_VERSION_FILE ]; then
            CURRENT=$(cat $UV_VERSION_FILE)
        fi
        if [ "$CURRENT" != "$UV_VERSION" ] || [ ! -x /usr/local/bin/uv ]; then
            rm -rf /opt/download
            mkdir -p /opt/download
            cd /opt/download
            wget https://github.com/astral-sh/uv/releases/download/$UV_VERSION/uv-$UV_ARCH.tar.gz -O uv.tar.gz
            check_app_download uv.tar.gz uv $UV_VERSION "$UV_SHA256"
            tar -xf uv.tar.gz
            install -m 0755 -o root -g root uv-$UV_ARCH/uv uv-$UV_ARCH/uvx /usr/local/bin/
            echo $UV_VERSION > $UV_VERSION_FILE
            cd ~
        fi

        # Other patch versions are removed at startup (remove_old_app_pythons)
        install -d -m 0755 -o root -g root /usr/local/lib/mynode
        if mynode-uv python install $APP_PYTHON_VERSION --no-bin; then
            # The web UI and MyNode's scripts use the root Python until this venv is built
            if ! build_www_venv; then
                echo "WARNING: Failed to build the venv for the web UI"
            fi

            # Glances runs from its own venv (glances.service does not start without it)
            if build_root_venv glances "import glances"; then
                ln -sfn /usr/local/lib/mynode/venv/glances/bin/glances /usr/local/bin/glances
            else
                echo "WARNING: Failed to install Glances"
                # A venv from an earlier upgrade keeps running
                [ -e /usr/local/lib/mynode/venv/glances ] || rm -f /usr/local/bin/glances
            fi
        else
            echo "WARNING: Failed to install Python $APP_PYTHON_VERSION for apps"
        fi
    fi

    # Update Node
    # Also check the installed major version, since the apt sources can be missing or
    # disabled while an old Node is installed (Debian 12+ only, NodeSource no longer serves buster)
    NODE_JS_MAJOR=${NODE_JS_VERSION%%.*}
    INSTALLED_NODE_MAJOR=$(node --version 2>/dev/null | sed -n 's/^v\([0-9]*\)\..*/\1/p' || true)
    NODE_TOO_OLD=0
    if [ "$DEBIAN_VERSION" -ge "12" ] && [ "${INSTALLED_NODE_MAJOR:-0}" -lt "$NODE_JS_MAJOR" ]; then
        echo "Installed Node major version '${INSTALLED_NODE_MAJOR}' is older than ${NODE_JS_MAJOR}"
        NODE_TOO_OLD=1
    fi
    if [ $NODE_TOO_OLD = 1 ] || [ -f /etc/apt/sources.list.d/nodesource.list ] || [ -f /etc/apt/sources.list.d/nodesource.sources ]; then
        # Newer nodesource setup scripts replace nodesource.list with nodesource.sources
        CURRENT_NODE_VERSION=$(cat /etc/apt/sources.list.d/nodesource.list /etc/apt/sources.list.d/nodesource.sources 2>/dev/null || true)
        if [ $NODE_TOO_OLD = 1 ] || [[ "$CURRENT_NODE_VERSION" != *"node_${NODE_JS_VERSION}"* ]]; then
            # Upgrade node
            install_nodesource_repo $NODE_JS_VERSION
            apt-get install -y nodejs

            # Mark apps using node as needing re-install
            rm -f /home/bitcoin/.mynode/lndhub_version
            rm -f /home/bitcoin/.mynode/sphinxrelay_version
            rm -f /home/bitcoin/.mynode/thunderhub_version
            rm -f /home/bitcoin/.mynode/rtl_version
            rm -f /home/bitcoin/.mynode/caravan_version
            rm -f /home/bitcoin/.mynode/btcrpcexplorer_version
            rm -f /home/bitcoin/.mynode/bos_version
            rm -f /home/bitcoin/.mynode/astral_version
            rm -f /home/bitcoin/.mynode/publicpool_version
            rm -f /home/bitcoin/.mynode/publicpoolui_version
            rm -f /home/bitcoin/.mynode/wetty_version

            # Remove global and cached packages built against the old version
            npm uninstall -g balanceofsatoshis || true
            npm cache clean --force || true
        else
            echo "Node version match"
        fi
    else
        echo "No node apt sources file?"
    fi

    # Remove global node packages that are no longer used
    npm uninstall -g @angular/cli @quasar/cli yarn || true
    
    # Install Docker
    mkdir -p /etc/apt/keyrings
    download_apt_key https://download.docker.com/linux/debian/gpg /etc/apt/keyrings/docker.gpg $DOCKER_KEY_FINGERPRINT || true
    echo \
        "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.gpg] https://download.docker.com/linux/debian \
        $(lsb_release -cs) stable" | tee /etc/apt/sources.list.d/docker.list > /dev/null
    apt_get_update
    apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin || true

    # docker-compose is Compose v2 from docker-compose-plugin. The old pip Compose v1 fails to
    # recreate containers on current Docker. BTCPay's installer may already have put its own v2
    # binary there, which is left in place.
    COMPOSE_PLUGIN=/usr/libexec/docker/cli-plugins/docker-compose
    if ! /usr/local/bin/docker-compose version --short 2>/dev/null | grep -qE '^v?[2-9]'; then
        # BTCPay's installer also replaces the plugin with a link to /usr/local/bin/docker-compose
        if [ -L $COMPOSE_PLUGIN ]; then
            rm -f $COMPOSE_PLUGIN
            apt-get install -y --reinstall docker-compose-plugin || true
        fi
        if [ -f $COMPOSE_PLUGIN ]; then
            /usr/local/bin/python3 -m pip uninstall -y docker-compose || true
            ln -sf $COMPOSE_PLUGIN /usr/local/bin/docker-compose
        fi
    fi
    
    # Use systemd for managing Docker
    rm -f /etc/init.d/docker
    rm -f /etc/systemd/system/multi-user.target.wants/docker.service
    systemctl -f enable docker.service

    groupadd docker || true
    usermod -aG docker admin
    usermod -aG docker root
    rm -rf /home/bitcoin/.docker


    # Install node packages

fi

# Upgrade BTC
echo "Upgrading BTC..."
ARCH="UNKNOWN"
if [ $IS_RASPI = 1 ]; then
    ARCH="arm-linux-gnueabihf"
    if [ $IS_ARM64 = 1 ]; then
        ARCH="aarch64-linux-gnu"
    fi
elif [ $IS_ROCK64 = 1 ] || [ $IS_ROCKPRO64 = 1 ] || [ $IS_ROCKPI4 = 1 ]; then
    ARCH="aarch64-linux-gnu"
elif [ $IS_X86 = 1 ]; then
    ARCH="x86_64-linux-gnu"
else
    echo "Unknown Bitcoin Version"
    exit 1
fi
BTC_UPGRADE_URL=https://bitcoincore.org/bin/bitcoin-core-$BTC_VERSION/bitcoin-$BTC_VERSION-$ARCH.tar.gz
BTC_UPGRADE_SHA256SUM_URL=https://bitcoincore.org/bin/bitcoin-core-$BTC_VERSION/SHA256SUMS
BTC_UPGRADE_SHA256SUM_ASC_URL=https://bitcoincore.org/bin/bitcoin-core-$BTC_VERSION/SHA256SUMS.asc
BTC_CLI_COMPLETION_URL=https://raw.githubusercontent.com/bitcoin/bitcoin/v$BTC_VERSION/contrib/completions/bash/bitcoin-cli.bash
CURRENT=""
if [ -f $BTC_VERSION_FILE ]; then
    CURRENT=$(cat $BTC_VERSION_FILE)
fi
if [ "$CURRENT" != "$BTC_VERSION" ]; then
    # Fix - check if custom name is in bitcoin version and clear custom files
    # Fixes issue if SD card was reflashed, but custom bitcoin version had been installed prior
    # and we still have custom marker files on the data drive. This install may fail, but subsequent
    # attempts will succeed.
    if [[ "$BTC_VERSION" = *"knots"* ]] || [[ "$BTC_VERSION" = *"bip110"* ]] || [[ "$BTC_VERSION" = *"ordisrespector"* ]] || [[ "$BTC_VERSION" = *"core29x"* ]]; then
        rm -f /home/bitcoin/.mynode/bitcoin_version_latest_custom
        rm -f /mnt/hdd/mynode/settings/bitcoin_version_latest_custom
        rm -f /home/bitcoin/.mynode/custom_bitcoin_selection
        rm -f /mnt/hdd/mynode/settings/custom_bitcoin_selection
    fi

    # Download and install Bitcoin
    rm -rf /opt/download
    mkdir -p /opt/download
    cd /opt/download

    wget $BTC_UPGRADE_URL
    wget $BTC_UPGRADE_SHA256SUM_URL -O SHA256SUMS
    wget $BTC_UPGRADE_SHA256SUM_ASC_URL -O SHA256SUMS.asc

    if sha256sum --ignore-missing --check SHA256SUMS; then
        if check_gpg_signer SHA256SUMS.asc SHA256SUMS $BTC_SIGNER_FINGERPRINTS; then
            # Install Bitcoin
            tar -xvf bitcoin-$BTC_VERSION-$ARCH.tar.gz
            mv bitcoin-$BTC_VERSION bitcoin
            install -m 0755 -o root -g root -t /usr/local/bin bitcoin/bin/*

            # Mark current version
            echo $BTC_VERSION > $BTC_VERSION_FILE

            # Install bash completion for bitcoin-cli
            wget $BTC_CLI_COMPLETION_URL -O bitcoin-cli.bash
            sudo cp bitcoin-cli.bash /etc/bash_completion.d/bitcoin-cli
        else
            upgrade_component_failed "ERROR UPGRADING BITCOIN - GPG FAILED"
        fi
    else
        upgrade_component_failed "ERROR UPGRADING BITCOIN - SHASUM FAILED"
    fi
elif [[ "$CURRENT" == *"_autoupdate" ]]; then
    # Handle custom versions that auto-update
    /usr/bin/mynode-install-custom-bitcoin "$CURRENT" --no-reboot
fi


# Upgrade LND
echo "Upgrading LND..."
LND_ARCH="lnd-linux-armv7"
if [ $IS_X86 = 1 ]; then
    LND_ARCH="lnd-linux-amd64"
fi
if [ $IS_ARM64 = 1 ] || [ $IS_ROCK64 = 1 ] || [ $IS_ROCKPRO64 = 1 ] || [ $IS_ROCKPI4 = 1 ]; then
    LND_ARCH="lnd-linux-arm64"
fi
LND_UPGRADE_URL=https://github.com/lightningnetwork/lnd/releases/download/$LND_VERSION/$LND_ARCH-$LND_VERSION.tar.gz
LNCLI_COMPLETION_URL=https://raw.githubusercontent.com/lightningnetwork/lnd/$LND_VERSION/contrib/lncli.bash-completion
CURRENT=""
if [ -f $LND_VERSION_FILE ]; then
    CURRENT=$(cat $LND_VERSION_FILE)
fi
if [ "$CURRENT" != "$LND_VERSION" ]; then
    # Download and install LND
    rm -rf /opt/download
    mkdir -p /opt/download
    cd /opt/download

    wget $LND_UPGRADE_URL
    wget $LND_UPGRADE_MANIFEST_URL -O manifest.txt
    wget $LND_UPGRADE_MANIFEST_ROASBEEF_SIG_URL -O manifest_roasbeef.txt.sig || true
    wget $LND_UPGRADE_MANIFEST_GUGGERO_SIG_URL -O manifest_guggero.txt.sig || true
    wget $LND_UPGRADE_MANIFEST_SUHEB_SIG_URL -O manifest_suheb.txt.sig || true
    wget $LND_UPGRADE_MANIFEST_VICTORT_SIG_URL -O manifest_victort.txt.sig || true

    # Check the signature, then the download against the signed manifest
    if { check_gpg_signer manifest_roasbeef.txt.sig manifest.txt $LND_SIGNER_FINGERPRINTS || \
         check_gpg_signer manifest_guggero.txt.sig manifest.txt $LND_SIGNER_FINGERPRINTS || \
         check_gpg_signer manifest_suheb.txt.sig manifest.txt $LND_SIGNER_FINGERPRINTS || \
         check_gpg_signer manifest_victort.txt.sig manifest.txt $LND_SIGNER_FINGERPRINTS; } &&
       awk -v f="$LND_ARCH-$LND_VERSION.tar.gz" '$2 == f' manifest.txt | sha256sum --check -; then
        # Install LND
        tar -xzf lnd-*.tar.gz
        mv $LND_ARCH-$LND_VERSION lnd
        install -m 0755 -o root -g root -t /usr/local/bin lnd/*

        # Mark current version
        echo $LND_VERSION > $LND_VERSION_FILE
    else
        upgrade_component_failed "ERROR UPGRADING LND - VERIFICATION FAILED"
    fi

    # Download bash-completion file for lncli
    wget $LNCLI_COMPLETION_URL
    sudo cp lncli.bash-completion /etc/bash_completion.d/lncli
fi

# Upgrade Loop
echo "Upgrading loop..."
LOOP_ARCH="loop-linux-armv7"
if [ $IS_X86 = 1 ]; then
    LOOP_ARCH="loop-linux-amd64"
fi
if [ $IS_ARM64 = 1 ]; then
    LOOP_ARCH="loop-linux-arm64"
fi
LOOP_UPGRADE_URL=https://github.com/lightninglabs/loop/releases/download/$LOOP_VERSION/$LOOP_ARCH-$LOOP_VERSION.tar.gz
CURRENT=""
if [ -f $LOOP_VERSION_FILE ]; then
    CURRENT=$(cat $LOOP_VERSION_FILE)
fi
if [ "$CURRENT" != "$LOOP_VERSION" ]; then
    # Download and install Loop
    rm -rf /opt/download
    mkdir -p /opt/download
    cd /opt/download

    wget $LOOP_UPGRADE_URL
    wget $LOOP_UPGRADE_MANIFEST_URL -O manifest.txt
    wget $LOOP_UPGRADE_MANIFEST_SIG_URL -O manifest.txt.sig

    # Check the signature, then the download against the signed manifest
    if check_gpg_signer manifest.txt.sig manifest.txt $LOOP_SIGNER_FINGERPRINTS &&
       awk -v f="$LOOP_ARCH-$LOOP_VERSION.tar.gz" '$2 == f' manifest.txt | sha256sum --check -; then
        # Install Loop
        tar -xzf loop-*.tar.gz
        mv $LOOP_ARCH-$LOOP_VERSION loop
        install -m 0755 -o root -g root -t /usr/local/bin loop/*

        # Mark current version
        echo $LOOP_VERSION > $LOOP_VERSION_FILE
    else
        upgrade_component_failed "ERROR UPGRADING LOOP - VERIFICATION FAILED"
    fi
fi

# Upgrade Pool
echo "Upgrading pool..."
POOL_ARCH="pool-linux-armv7"
if [ $IS_X86 = 1 ]; then
    POOL_ARCH="pool-linux-amd64"
fi
if [ $IS_ARM64 = 1 ]; then
    POOL_ARCH="pool-linux-arm64"
fi
POOL_UPGRADE_URL=https://github.com/lightninglabs/pool/releases/download/$POOL_VERSION/$POOL_ARCH-$POOL_VERSION.tar.gz
CURRENT=""
if [ -f $POOL_VERSION_FILE ]; then
    CURRENT=$(cat $POOL_VERSION_FILE)
fi
if [ "$CURRENT" != "$POOL_VERSION" ]; then
    # Download and install pool
    rm -rf /opt/download
    mkdir -p /opt/download
    cd /opt/download

    wget $POOL_UPGRADE_URL
    wget $POOL_UPGRADE_MANIFEST_URL -O manifest.txt
    wget $POOL_UPGRADE_MANIFEST_SIG_URL -O manifest.txt.sig

    # Check the signature, then the download against the signed manifest
    if check_gpg_signer manifest.txt.sig manifest.txt $POOL_SIGNER_FINGERPRINTS &&
       awk -v f="$POOL_ARCH-$POOL_VERSION.tar.gz" '$2 == f' manifest.txt | sha256sum --check -; then
        # Install Pool
        tar -xzf pool-*.tar.gz
        mv $POOL_ARCH-$POOL_VERSION pool
        install -m 0755 -o root -g root -t /usr/local/bin pool/*

        # Mark current version
        echo $POOL_VERSION > $POOL_VERSION_FILE
    else
        upgrade_component_failed "ERROR UPGRADING POOL - VERIFICATION FAILED"
    fi
fi

# Upgrade Lightning Terminal
echo "Upgrading lit..."
LIT_ARCH="lightning-terminal-linux-armv7"
if [ $IS_X86 = 1 ]; then
    LIT_ARCH="lightning-terminal-linux-amd64"
fi
if [ $IS_ARM64 = 1 ]; then
    LIT_ARCH="lightning-terminal-linux-arm64"
fi
LIT_UPGRADE_URL=https://github.com/lightninglabs/lightning-terminal/releases/download/$LIT_VERSION/$LIT_ARCH-$LIT_VERSION.tar.gz
CURRENT=""
if [ -f $LIT_VERSION_FILE ]; then
    CURRENT=$(cat $LIT_VERSION_FILE)
fi
# Also install when frcli or tapcli is missing (devices with LiT from before they were installed)
if [ "$CURRENT" != "$LIT_VERSION" ] || [ ! -f /usr/local/bin/frcli ] || [ ! -f /usr/local/bin/tapcli ]; then
    # Download and install lit
    rm -rf /opt/download
    mkdir -p /opt/download
    cd /opt/download

    wget $LIT_UPGRADE_URL
    wget $LIT_UPGRADE_MANIFEST_URL -O manifest.txt
    wget $LIT_UPGRADE_MANIFEST_ROASBEEF_SIG_URL -O manifest_roasbeef.txt.sig || true
    wget $LIT_UPGRADE_MANIFEST_VIKTORT_SIG_URL -O manifest_viktort.txt.sig || true

    # Check the signature, then the download against the signed manifest
    if { check_gpg_signer manifest_roasbeef.txt.sig manifest.txt $LIT_SIGNER_FINGERPRINTS || \
         check_gpg_signer manifest_viktort.txt.sig manifest.txt $LIT_SIGNER_FINGERPRINTS; } &&
       awk -v f="$LIT_ARCH-$LIT_VERSION.tar.gz" '$2 == f' manifest.txt | sha256sum --check -; then
        # Install lit
        tar -xzf lightning-terminal-*.tar.gz
        mv $LIT_ARCH-$LIT_VERSION lightning-terminal
        install -m 0755 -o root -g root -t /usr/local/bin lightning-terminal/lit* lightning-terminal/frcli lightning-terminal/tapcli

        # Mark current version
        echo $LIT_VERSION > $LIT_VERSION_FILE
    else
        upgrade_component_failed "ERROR UPGRADING LIT - VERIFICATION FAILED"
    fi
fi

# Upgrade Lightning Chantools
echo "Upgrading chantools..."
CHANTOOLS_ARCH="chantools-linux-armv7"
if [ $IS_X86 = 1 ]; then
    CHANTOOLS_ARCH="chantools-linux-amd64"
fi
if [ $IS_ARM64 = 1 ]; then
    CHANTOOLS_ARCH="chantools-linux-arm64"
fi
CHANTOOLS_UPGRADE_URL=https://github.com/lightninglabs/chantools/releases/download/$CHANTOOLS_VERSION/$CHANTOOLS_ARCH-$CHANTOOLS_VERSION.tar.gz
CURRENT=""
if [ -f $CHANTOOLS_VERSION_FILE ]; then
    CURRENT=$(cat $CHANTOOLS_VERSION_FILE)
fi
if [ "$CURRENT" != "$CHANTOOLS_VERSION" ]; then
    # Download and install lit
    rm -rf /opt/download
    mkdir -p /opt/download
    cd /opt/download

    wget $CHANTOOLS_UPGRADE_URL
    wget $CHANTOOLS_UPGRADE_MANIFEST_URL -O manifest.txt
    wget $CHANTOOLS_UPGRADE_MANIFEST_SIG_URL  -O manifest.txt.sig

    # Check the signature, then the download against the signed manifest
    if check_gpg_signer manifest.txt.sig manifest.txt $CHANTOOLS_SIGNER_FINGERPRINTS &&
       awk -v f="$CHANTOOLS_ARCH-$CHANTOOLS_VERSION.tar.gz" '$2 == f' manifest.txt | sha256sum --check -; then
        # Install lit
        tar -xzf chantools-*.tar.gz
        mv $CHANTOOLS_ARCH-$CHANTOOLS_VERSION chantools
        install -m 0755 -o root -g root -t /usr/local/bin chantools/chantools

        # Mark current version
        echo $CHANTOOLS_VERSION > $CHANTOOLS_VERSION_FILE
    else
        upgrade_component_failed "ERROR UPGRADING CHANTOOLS - VERIFICATION FAILED"
    fi
fi
cd ~


# Upgrade electrs (just mark version, included in overlay)
# Record which electrs version built the index that is already on disk, before the installed
# version is overwritten below. pre_electrs.sh uses it to decide whether the index has to be
# rebuilt for the version this upgrade installs.
if [ ! -f $ELECTRS_INDEX_FORMAT_FILE ] && [ -f $ELECTRS_VERSION_FILE ]; then
    if [ -d /mnt/hdd/mynode/electrs/bitcoin ] || [ -d /mnt/hdd/mynode/electrs/testnet ]; then
        PREVIOUS_ELECTRS_VERSION=$(cat $ELECTRS_VERSION_FILE)
        echo "${PREVIOUS_ELECTRS_VERSION#v}" | cut -d. -f1,2 > $ELECTRS_INDEX_FORMAT_FILE
    fi
fi
echo $ELECTRS_VERSION > $ELECTRS_VERSION_FILE


# Install JoinMarket and the MyNode version of JoinInBox (64-bit, on the Python for apps). Runs
# after the JoinInBox archive is extracted to /home/joinmarket/joininbox. The steps in that folder
# run as joinmarket, its owner.
function install_joininbox_mynode() {
    local jm_dir=/home/joinmarket/joinmarket-clientserver
    local jm_python
    jm_python=$(mynode-uv python find $APP_PYTHON_MINOR_VERSION) || return 1

    # Remove the parts of JoinInBox MyNode does not use, then apply the MyNode patch
    for f in info.importwallet.sh info.qtgui.sh install.bitcoincore.sh install.hiddenservice.sh \
             install.joinmarket-api.sh install.joinmarket.sh jam-remote menu.bitcoinrpc.sh \
             menu.jam.sh menu.orderbook.sh menu.update.advanced.sh menu.update.sh \
             set.bitcoinrpc.py set.password.sh set.ssh.sh standalone start.service.sh tor.newnym.py; do
        sudo -u joinmarket rm -rf "/home/joinmarket/joininbox/scripts/$f"
    done
    (cd /home/joinmarket/joininbox && sudo -u joinmarket git apply --check $JOININBOX_PATCH) || return 1
    (cd /home/joinmarket/joininbox && sudo -u joinmarket git apply $JOININBOX_PATCH) || return 1
    sudo -u joinmarket chmod -R +x /home/joinmarket/joininbox/ || return 1
    sudo -u joinmarket cp -rf /home/joinmarket/joininbox/scripts/* /home/joinmarket/ || return 1
    sudo -u joinmarket touch /home/joinmarket/joinin.conf || return 1

    # Build and runtime packages
    apt-get install -y --no-install-recommends build-essential automake autoconf pkg-config libtool \
        libltdl-dev libffi-dev python3-dev python3-venv dialog qrencode jq \
        gfortran libopenblas-dev liblapack-dev || return 1

    # JoinMarket, from its signed release tag
    sudo -u joinmarket git clone https://github.com/JoinMarket-Org/joinmarket-clientserver $jm_dir || return 1
    (cd $jm_dir && sudo -u joinmarket git reset --hard $JOINMARKET_VERSION) || return 1
    (cd $jm_dir && sudo -u joinmarket bash /home/joinmarket/joininbox/scripts/verify.git.sh \
        "AdamISZ" "https://github.com/AdamISZ.gpg" "$JOINMARKET_SIGNER_FINGERPRINT" "$JOINMARKET_VERSION") || return 1
    (cd $jm_dir && sudo -u joinmarket setpriv --no-new-privs ./install.sh --without-qt --disable-os-deps-check --python=$jm_python) || return 1
    sudo -u joinmarket setpriv --no-new-privs mynode-uv pip install --require-hashes --python $jm_dir/jmvenv/bin/python \
        -r /usr/share/mynode/venvs/joinmarket-addons.lock || return 1

    # API certificate and services
    sudo -u joinmarket /home/joinmarket/install.selfsignedcert.sh || return 1
    systemctl enable joinmarket-api || return 1
    systemctl enable ob-watcher || return 1

    # The old Yield Generator service can no longer start (it read the wallet password from a
    # file in /dev/shm that only the removed menu option created)
    if [ -f /etc/systemd/system/yg-privacyenhanced.service ]; then
        systemctl disable yg-privacyenhanced || true
        rm -f /etc/systemd/system/yg-privacyenhanced.service
        systemctl daemon-reload
    fi
    return 0
}

# Upgrade JoininBox
if should_install_app "joininbox"; then
    if ! has_app_python; then
        echo "WARNING: JoinInBox needs a 64-bit device with the Python for apps"
    elif [ $IS_RASPI = 1 ] || [ $IS_X86 = 1 ]; then
        JOININBOX_UPGRADE_URL=https://github.com/openoms/joininbox/archive/$JOININBOX_VERSION.tar.gz
        CURRENT=""
        if [ -f $JOININBOX_VERSION_FILE ]; then
            CURRENT=$(cat $JOININBOX_VERSION_FILE)
        fi
        CURRENT_PATCH_REVISION=""
        if [ -f $JOININBOX_PATCH_REVISION_FILE ]; then
            CURRENT_PATCH_REVISION=$(cat $JOININBOX_PATCH_REVISION_FILE)
        fi
        if [ "$CURRENT" != "$JOININBOX_VERSION" ] || [ "$CURRENT_PATCH_REVISION" != "$JOININBOX_PATCH_REVISION" ] || \
           ! venv_uses_app_python /home/joinmarket/joinmarket-clientserver/jmvenv; then
            cd /home/joinmarket

            # Delete all non-hidden files
            rm -rf *
            rm -rf joininbox-*

            sudo -u joinmarket wget $JOININBOX_UPGRADE_URL -O joininbox.tar.gz
            check_app_download joininbox.tar.gz joininbox $JOININBOX_VERSION "$JOININBOX_SHA256"
            sudo -u joinmarket tar -xvf joininbox.tar.gz
            sudo -u joinmarket rm joininbox.tar.gz
            sudo -u joinmarket mv -T joininbox-* joininbox
            cd /

            if install_joininbox_mynode; then
                echo $JOININBOX_PATCH_REVISION > $JOININBOX_PATCH_REVISION_FILE
                echo $JOININBOX_VERSION > $JOININBOX_VERSION_FILE
            else
                upgrade_component_failed "ERROR: JoinInBox install failed"
            fi
        fi

        # Add the MyNode patch to JoinMarket, also in installs that have none or an older one
        JOINMARKET_DIR=/home/joinmarket/joinmarket-clientserver
        if [ -d $JOINMARKET_DIR/.git ] && \
           ! sudo -u joinmarket git -C $JOINMARKET_DIR apply -R --check $JOINMARKET_PATCH 2> /dev/null; then
            sudo -u joinmarket git -C $JOINMARKET_DIR apply $JOINMARKET_PATCH 2> /dev/null || {
                sudo -u joinmarket git -C $JOINMARKET_DIR checkout -q -- src &&
                sudo -u joinmarket git -C $JOINMARKET_DIR apply $JOINMARKET_PATCH
            } || upgrade_component_failed "ERROR: Could not patch JoinMarket"
        fi
    fi
else
    # Older images enabled ob-watcher without JoinMarket, so it failed and restarted every minute
    systemctl disable --now ob-watcher > /dev/null 2>&1 || true
fi


# Install LND Connect
LNDCONNECTARCH="lndconnect-linux-armv7"
LNDCONNECT_SHA256="$LNDCONNECT_ARMV7_SHA256"
if [ $IS_X86 = 1 ]; then
    LNDCONNECTARCH="lndconnect-linux-amd64"
    LNDCONNECT_SHA256="$LNDCONNECT_AMD64_SHA256"
fi
LNDCONNECT_UPGRADE_URL=https://github.com/LN-Zap/lndconnect/releases/download/$LNDCONNECT_VERSION/$LNDCONNECTARCH-$LNDCONNECT_VERSION.tar.gz
CURRENT=""
if [ -f $LNDCONNECT_VERSION_FILE ]; then
    CURRENT=$(cat $LNDCONNECT_VERSION_FILE)
fi
if [ "$CURRENT" != "$LNDCONNECT_VERSION" ]; then
    rm -rf /opt/download
    mkdir -p /opt/download
    cd /opt/download
    wget $LNDCONNECT_UPGRADE_URL -O lndconnect.tar.gz
    check_app_download lndconnect.tar.gz lndconnect $LNDCONNECT_VERSION "$LNDCONNECT_SHA256"
    tar -xvf lndconnect.tar.gz
    rm lndconnect.tar.gz
    mv lndconnect-* lndconnect
    install -m 0755 -o root -g root -t /usr/local/bin lndconnect/*

    echo $LNDCONNECT_VERSION > $LNDCONNECT_VERSION_FILE
fi


# Remove ngrok (no longer used)
rm -f /usr/bin/ngrok
rm -rf /tmp/ngrok*

# Remove the debug log bundle (replaced by upgrade log downloads)
rm -f /usr/bin/mynode_gen_debug_tarball.sh
rm -rf /tmp/mynode_logs.tar.gz /tmp/mynode_info

# Remove the script that made app macaroons and the copies it kept in LND's folder (replaced by
# mynode_app_credentials.sh, which makes them again at each app's next start)
rm -f /usr/bin/mynode_bake_app_macaroon.sh
rm -f /mnt/hdd/mynode/lnd/lnbits.macaroon /mnt/hdd/mynode/lnd/sphinxrelay.macaroon /mnt/hdd/mynode/lnd/albyhub.macaroon


# Remove the invalid block check (replaced by the Bitcoin Chain health check)
systemctl disable --now invalid_block_check > /dev/null 2>&1 || true
rm -f /etc/systemd/system/invalid_block_check.service
rm -f /usr/bin/mynode_invalid_block_check.sh


# Remove the CORS proxy service (nginx does this on port 8336)
systemctl disable --now corsproxy_btcrpc > /dev/null 2>&1 || true
rm -f /etc/systemd/system/corsproxy_btcrpc.service
rm -f /usr/bin/service_scripts/pre_corsproxy.sh
rm -f /home/bitcoin/.mynode/corsproxy_version*
rm -rf /opt/mynode/corsproxy


# Stop the device's Redis (LNDHub has its own, in a container, which copies the data of this one)
rm -f /etc/systemd/system/redis-server.service
systemctl daemon-reload
systemctl disable --now redis-server > /dev/null 2>&1 || true
systemctl mask redis-server > /dev/null 2>&1 || true
rm -f /usr/bin/mynode_redis_password.sh /usr/bin/redi.sh
rm -f /var/lib/mynode/app_credentials/lndhub/redis_password


# Stop WebSSH2 (replaced by the Terminal app)
systemctl disable --now webssh2 || true
rm -f /etc/systemd/system/webssh2.service


# Install Log2Ram
if [ $IS_RASPI = 1 ] || [ $IS_X86 = 1 ]; then
    if [ ! -f /usr/local/bin/log2ram ]; then
        LOG2RAM_BUILD_DIR=$(mktemp -d)
        cd $LOG2RAM_BUILD_DIR
        LOG2RAM_UPGRADE_URL=https://github.com/azlux/log2ram/archive/$LOG2RAM_VERSION.tar.gz
        wget $LOG2RAM_UPGRADE_URL -O log2ram.tar.gz
        check_app_download log2ram.tar.gz log2ram $LOG2RAM_VERSION "$LOG2RAM_SHA256"
        tar -xvf log2ram.tar.gz
        mv log2ram-* log2ram
        cd log2ram
        chmod +x install.sh
        service log2ram stop || true
        ./install.sh || true
        cd ~
        rm -rf $LOG2RAM_BUILD_DIR
    fi
fi

# Make sure "Remote Access" apps are marked installed
touch /home/bitcoin/.mynode/install_tor
touch /home/bitcoin/.mynode/install_premium_plus
touch /home/bitcoin/.mynode/install_vpn

# Init dynamic apps, so any new applications are picked up before reboot
mynode-manage-apps init || true

# Reinstall LNDg once on the Python for apps (its venv was made with virtualenv)
LNDG_VENV_CFG=/opt/mynode/lndg/.venv/pyvenv.cfg
if [ -f $LNDG_VENV_CFG ] && ! grep -q "^home = /usr/local/lib/mynode/python/" $LNDG_VENV_CFG && \
   [ $IS_64_BIT = 1 ] && mynode-uv python find $APP_PYTHON_MINOR_VERSION; then
    rm -f /home/bitcoin/.mynode/lndg_version /mnt/hdd/mynode/settings/lndg_version
fi

# Reinstall these apps when their venv is missing or not on the Python for apps
for VENV_APP in specter ckbunker lndmanage; do
    if should_install_app $VENV_APP && has_app_python && ! venv_uses_app_python /opt/mynode/$VENV_APP/env; then
        rm -f /home/bitcoin/.mynode/${VENV_APP}_version /mnt/hdd/mynode/settings/${VENV_APP}_version
    fi
done

# lndmanage is installed again when its lock file changed too
for VENV_APP in lndmanage; do
    LOCK_HASH=$(sha256sum < /usr/share/mynode/venvs/$VENV_APP.lock | cut -d' ' -f1)
    if should_install_app $VENV_APP && has_app_python && \
       [ "$(cat /opt/mynode/$VENV_APP/env/.mynode_lock_sha256 2> /dev/null)" != "$LOCK_HASH" ]; then
        rm -f /home/bitcoin/.mynode/${VENV_APP}_version /mnt/hdd/mynode/settings/${VENV_APP}_version
    fi
done

# Install these tools again when they are not in their own folder (older versions installed them for
# the whole device). The old copy keeps working until the new one is in.
for TOOL in bos lntop noscl; do
    if should_install_app $TOOL && [ ! -e /opt/mynode/$TOOL/bin/$TOOL ]; then
        rm -f /home/bitcoin/.mynode/${TOOL}_version /mnt/hdd/mynode/settings/${TOOL}_version
    fi
done

# Install these apps again when their image was not built by MyNode (older versions used the
# app's own image as it is)
for APP in lnbits netdata; do
    if should_install_app $APP && [ ! -f /opt/mynode/$APP/Dockerfile ]; then
        rm -f /home/bitcoin/.mynode/${APP}_version /mnt/hdd/mynode/settings/${APP}_version
    fi
done
if should_install_app mempool && [ ! -f /opt/mynode/mempool/web/Dockerfile ] && [ -z "$(get_mempool_block_reason)" ]; then
    rm -f /home/bitcoin/.mynode/mempool_version /mnt/hdd/mynode/settings/mempool_version
fi

# Upgrade Dynamic Applications
mynode-manage-apps upgrade || true

# Older versions left Tailscale's own service running when the app was turned off
if should_install_app tailscale; then
    stop_unused_tailscaled
fi


# Upgrade Tor
#rm -f /usr/local/bin/tor || true
#TOR_VERSION=$(tor --version)
#if [[ "$TOR_VERSION" != *"Tor version 0.4"* ]]; then
#    apt-get remove -y tor
#    apt-get install -y tor
#fi
# On older Debian versions, build Tor from source if it is not the pinned version
if [ "$DEBIAN_VERSION" -lt "12" ]; then
    tor_version=$(tor --version 2>/dev/null | head -n 1 || true)
    if [ "$tor_version" != "Tor version $TOR_SOURCE_VERSION." ]; then
        echo "Upgrading Tor..."
        set +e

        TOR_BUILD_DIR=$(mktemp -d)
        cd $TOR_BUILD_DIR
        wget https://archive.torproject.org/tor-package-archive/tor-$TOR_SOURCE_VERSION.tar.gz -O tor.tar.gz
        if check_app_download tor.tar.gz tor $TOR_SOURCE_VERSION "$TOR_SOURCE_SHA256"; then
            tar xzf tor.tar.gz
            mv tor-$TOR_SOURCE_VERSION tor_src
            cd tor_src

            # Only install if the build succeeds, so a failed build leaves the old Tor in place
            ./configure --disable-unittests --prefix=/usr && make -j2 && make install && systemctl restart tor
        fi
        cd ~
        rm -rf $TOR_BUILD_DIR

        set -e
    fi
fi


# Enable fan control
if [ $IS_ROCKPRO64 = 1 ]; then
    systemctl enable fan_control
fi


# Update nginx conf file
cp -f /usr/share/mynode/nginx.conf /etc/nginx/nginx.conf

# Make the certificates the nginx config expects before rebooting, so nginx can start right away
# instead of failing until startup makes them
/usr/bin/mynode_gen_cert.sh https || true
/usr/bin/mynode_gen_cert_electrs.sh || true


# Remove password hash files that are no longer used
rm -f /home/bitcoin/.mynode/.hashedpw || true
rm -f /home/bitcoin/.mynode/.hashedpw_bcrypt || true

# VPN client configs are only read by root
if [ -d /home/pivpn/ovpns ]; then
    chmod 700 /home/pivpn/ovpns
    find /home/pivpn/ovpns -type f -exec chmod 600 {} \;
fi
if [ -d /mnt/hdd/mynode/vpn ]; then
    chmod 700 /mnt/hdd/mynode/vpn
fi

# Remove global node packages that are no longer used
npm uninstall -g pug-cli browserify uglify-js babel-cli || true

# Cleanup MOTD
rm -f /etc/update-motd.d/10-armbian-header || true
rm -f /etc/update-motd.d/30-armbian-sysinfo || true
rm -f /etc/update-motd.d/35-armbian-tips || true
rm -f /etc/update-motd.d/40-armbian-updates || true
rm -f /etc/update-motd.d/41-armbian-config || true
rm -f /etc/update-motd.d/98-armbian-autoreboot-warn || true


# Random Cleanup
if [ -f /etc/apt/sources.list.d/vscode.list ]; then
    sed -i "s/^deb/#deb/g" /etc/apt/sources.list.d/vscode.list
fi
if [ -f /etc/apt/trusted.gpg.d/microsoft.gpg ]; then
    rm /etc/apt/trusted.gpg.d/microsoft.gpg
fi

rm -rf /opt/download
mkdir -p /opt/download

# Clean apt-cache
apt-get clean

# Enable any new/required services
systemctl enable check_in
systemctl enable mynode_auto_upgrade.timer
systemctl enable premium_plus_connect
systemctl enable background
systemctl enable docker
systemctl enable bitcoin
systemctl enable seed_bitcoin_peers
systemctl enable lnd
systemctl enable lndconnect
systemctl enable lit
systemctl enable firewall
systemctl enable docker_images
systemctl enable glances
systemctl enable tor
systemctl enable loop
systemctl enable pool
systemctl enable rotate_logs
# rotate_logs runs logrotate every 10 minutes; stop before mask, or the timer is left failed
systemctl stop logrotate.timer > /dev/null 2>&1 || true
systemctl disable logrotate.timer > /dev/null 2>&1 || true
systemctl mask logrotate.timer > /dev/null 2>&1 || true
systemctl enable usb_extras

# Disable any old services
systemctl disable bitcoind > /dev/null 2>&1 || true
systemctl disable poold > /dev/null 2>&1 || true
systemctl disable loopd > /dev/null 2>&1 || true
systemctl disable btc_rpc_explorer > /dev/null 2>&1 || true
systemctl disable mempoolspace > /dev/null 2>&1 || true
systemctl disable hitch > /dev/null 2>&1 || true
systemctl disable mongodb > /dev/null 2>&1 || true
systemctl disable lnd_admin > /dev/null 2>&1 || true
systemctl disable lnd_unlock > /dev/null 2>&1 || true
systemctl disable dhcpcd > /dev/null 2>&1 || true
systemctl disable dphys-swapfile > /dev/null 2>&1 || true
systemctl disable usb_driver_check > /dev/null 2>&1 || true
systemctl disable nftables > /dev/null 2>&1 || true # Clears all firewall rules when it starts, stops or is updated
rm -f /etc/systemd/system/bitcoind.service
rm -f /etc/systemd/system/btc_rpc_explorer.service
rm -f /etc/systemd/system/mempoolspace.service
rm -f /etc/systemd/system/poold.service
rm -f /etc/systemd/system/loopd.service
rm -f /etc/systemd/system/usb_driver_check.service

# Reload service settings
systemctl daemon-reload

# Sync FS
sync

# Done!
echo "UPGRADE COMPLETE!!!"
date
