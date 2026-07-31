#!/usr/bin/env bash
echo "==========================================="
echo " Updating Android Log Collector "
echo "==========================================="
echo ""

cd "$(dirname "$0")" || exit 1

if ! command -v git &> /dev/null; then
    echo "[ERROR] Git is not installed."
    echo "Please install Git first:"
    echo "  Ubuntu/Debian: sudo apt install git"
    echo "  macOS:         xcode-select --install"
    exit 1
fi

git pull

echo ""
echo "==========================================="
echo "Update Complete!"
echo "You can now close this terminal and launch the app normally."
echo "==========================================="
