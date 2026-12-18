#!/bin/bash

echo "==================== UNINSTALLING APP ===================="

# The app folder will be removed automatically after this script runs.
rm -f /usr/local/bin/lndmanage
rm -rf /usr/local/lib/mynode/venv/lndmanage /usr/local/lib/mynode/venv/lndmanage-*
/usr/local/bin/python3 -m pip uninstall -y lndmanage || true

echo "================== DONE UNINSTALLING APP ================="
