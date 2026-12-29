#!/bin/bash

# This will run prior to launching the application

# Tailscale's own service only runs while the app is turned on. It is enabled as well, since a
# package update does not start it again otherwise.
if ! systemctl is-enabled --quiet tailscaled; then
    systemctl enable tailscaled
fi
systemctl start tailscaled
