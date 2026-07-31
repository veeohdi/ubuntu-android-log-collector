#!/usr/bin/env bash
echo "==========================================="
echo " Updating Android Log Collector "
echo "==========================================="
echo ""

cd "$(dirname "$0")" || exit 1
git pull

echo ""
echo "==========================================="
echo "Update Complete!"
echo "You can now close this terminal and launch the app normally."
echo "==========================================="
