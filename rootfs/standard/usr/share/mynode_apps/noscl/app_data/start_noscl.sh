#!/bin/bash

# Starts noscl, inside its container
mkdir -p ~/.config
# This device's own relay has another name in the container
if grep -qs '"ws://localhost:5050"' ~/.config/nostr/config.json; then
    sed -i 's#"ws://localhost:5050"#"ws://host.docker.internal:5050"#' ~/.config/nostr/config.json
fi

exec /opt/mynode/noscl/bin/noscl "$@"
