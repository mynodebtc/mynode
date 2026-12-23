#!/bin/bash

if [[ $EUID -ne 0 ]]; then
	echo "That script must be run as root"
	exit 1
fi

# Fetch system release variables
source /etc/os-release

function get_release {
	DIST=$ID
	case $ID in
		debian|ubuntu|raspbian)
			if [[ -n $DEBIAN_CODENAME ]]; then
				VERSION_CODENAME=$DEBIAN_CODENAME
			fi

			if [[ -n $UBUNTU_CODENAME ]]; then
				VERSION_CODENAME=$UBUNTU_CODENAME
			fi

			if [[ -z $VERSION_CODENAME ]]; then
				echo "Couldn't find VERSION_CODENAME in your /etc/os-release file. Did your system supported? Please report issue to me by writing to email: 'r4sas <at> i2pd.xyz'"
				exit 1
			fi
			RELEASE=$VERSION_CODENAME
		;;
		*)
			if [[ -z $ID_LIKE || "$ID_LIKE" != "debian" && "$ID_LIKE" != "ubuntu" ]]; then
				echo "Your system is not supported by this script. Currently it supports debian-like and ubuntu-like systems."
				exit 1
			else
				DIST=$ID_LIKE
				case $ID_LIKE in
					debian)
						if [[ "$ID" == "kali" ]]; then
							if [[ "$VERSION" == "2019"* || "$VERSION" == "2020"* ]]; then
								RELEASE="buster"
							elif [[ "$VERSION" == "2021"* || "$VERSION" == "2022"* ]]; then
								RELEASE="bullseye"
							fi
						else
							RELEASE=$DEBIAN_CODENAME
						fi
					;;
					ubuntu)
						RELEASE=$UBUNTU_CODENAME
					;;
				esac
			fi
		;;
	esac
	if [[ -z $RELEASE ]]; then
		echo "Couldn't detect your system release. Please report issue to me by writing to email: 'r4sas <at> i2pd.xyz'"
		exit 1
	fi
}

get_release

# This also runs from the unpacked rootfs during setup, before MyNode's files are installed
source "$(dirname "$0")/../mynode_app_versions.sh"

KEYRING=/usr/share/keyrings/i2pd.gpg

echo "Importing signing key"
if ! download_apt_key https://repo.i2pd.xyz/r4sas.gpg $KEYRING $I2P_KEY_FINGERPRINT && [ ! -f $KEYRING ]; then
	# Use the copy that older versions added to apt's own keyrings
	OLD_KEY=$(mktemp)
	apt-key export $I2P_KEY_FINGERPRINT > "$OLD_KEY"
	save_apt_key "$OLD_KEY" $KEYRING $I2P_KEY_FINGERPRINT
	rm -f "$OLD_KEY"
fi

echo "Adding APT repository"
# Only use the repository for i2pd
mkdir -p /etc/apt/preferences.d
cat > /etc/apt/preferences.d/i2pd << EOF
Package: *
Pin: origin "repo.i2pd.xyz"
Pin-Priority: -1

Package: i2pd
Pin: origin "repo.i2pd.xyz"
Pin-Priority: 500
EOF
# Without the key, leave the repository commented out and use Debian's i2pd
COMMENT=""
if [ ! -f $KEYRING ]; then
	COMMENT="#"
fi
echo "${COMMENT}deb [signed-by=$KEYRING] https://repo.i2pd.xyz/$DIST $RELEASE main" > /etc/apt/sources.list.d/i2pd.list
echo "${COMMENT}deb-src [signed-by=$KEYRING] https://repo.i2pd.xyz/$DIST $RELEASE main" >> /etc/apt/sources.list.d/i2pd.list

# Remove the key from apt's own keyrings
rm -f /etc/apt/trusted.gpg.d/i2pd.gpg /etc/apt/trusted.gpg.d/i2pd.gpg~
if [ -f /etc/apt/trusted.gpg ]; then
	apt-key --keyring /etc/apt/trusted.gpg del $I2P_KEY_FINGERPRINT || true
fi
