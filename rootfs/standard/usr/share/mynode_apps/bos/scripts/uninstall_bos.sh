#!/bin/bash

echo "==================== UNINSTALLING APP ===================="

# The app folder will be removed automatically after this script runs.
export HOME=/root
npm uninstall -g balanceofsatoshis

echo "================== DONE UNINSTALLING APP ================="
