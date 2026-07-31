#!/bin/bash
echo "==========================================="
echo " Installing Android Log Collector "
echo "==========================================="
echo ""

# Check for Python and install if missing
if ! command -v python3 &> /dev/null; then
    echo "Python3 not found. Installing..."
    sudo apt update
    sudo apt install -y python3
fi

echo "Installing Flask backend dependencies..."
# On Ubuntu, installing globally via pip can break system packages.
# The safest approach is installing the distro's flask package.
sudo apt update
sudo apt install -y python3-flask

APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DESKTOP_FILE="$HOME/.local/share/applications/logcollector.desktop"
ICON_PATH="$APP_DIR/icon.png"

# Create a simple placeholder icon if one doesn't exist
if [ ! -f "$ICON_PATH" ]; then
    # Generate a simple blank SVG icon as placeholder if we don't have one
    echo '<svg width="256" height="256" xmlns="http://www.w3.org/2000/svg"><rect width="100%" height="100%" fill="#E95420"/><text x="50%" y="50%" font-family="Ubuntu, sans-serif" font-size="48" fill="white" text-anchor="middle" dy=".3em">LOG</text></svg>' > "$APP_DIR/icon.svg"
    ICON_PATH="$APP_DIR/icon.svg"
fi

cat <<EOF > "$DESKTOP_FILE"
[Desktop Entry]
Version=1.0
Name=Log Collector
Comment=Multi-OS Device Log Collector
Exec=$APP_DIR/run.sh
Icon=$ICON_PATH
Terminal=true
Type=Application
Categories=Utility;Development;
EOF

chmod +x "$DESKTOP_FILE"
chmod +x "$APP_DIR/run.sh"
chmod +x "$APP_DIR/server.py"

# Ensure the bundled Linux ADB binary is executable
if [ -f "$APP_DIR/deps/adb" ]; then
    chmod +x "$APP_DIR/deps/adb"
fi

echo "Installation Complete!"
echo "You can now find 'Log Collector' in your Ubuntu application menu."
echo "You never have to run this script or touch the terminal again!"
echo "==========================================="
