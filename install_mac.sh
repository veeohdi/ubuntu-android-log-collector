#!/usr/bin/env bash
echo "==========================================="
echo " Installing Android Log Collector (macOS)"
echo "==========================================="
echo ""

if ! command -v brew &> /dev/null; then
    echo "[!] Homebrew is not installed. Installing Homebrew first..."
    /bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"
fi

echo "Updating Homebrew..."
brew update

echo "Installing Python 3, Android platform tools (adb), and libimobiledevice..."
brew install python3 android-platform-tools libimobiledevice

echo "Installing Python dependencies (Flask)..."
pip3 install flask --break-system-packages

APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SHORTCUT_DIR="$HOME/Desktop"

echo "Creating Desktop shortcut..."
APPLESCRIPT_TMP="/tmp/LogCollectorShortcut.applescript"
cat <<EOF > "$APPLESCRIPT_TMP"
tell application "Terminal"
    do script "'$APP_DIR/run.sh'"
    activate
end tell
EOF

osacompile -o "$SHORTCUT_DIR/Log Collector.app" "$APPLESCRIPT_TMP"
rm "$APPLESCRIPT_TMP"

echo ""
echo "==========================================="
echo "Installation Complete!"
echo "You can now double-click the 'Log Collector' app on your Desktop to start it!"
echo "==========================================="
