# Multi-OS Device Log Collector

A local web interface for capturing live logs from Android and iOS devices. Supports real-time log streaming and includes tools for screenshots, screen recording, and crash dump extraction.

## Features
- **Cross-Platform**: Collect logs from Android and iOS devices.
- **Live Terminal**: Streams device logs in real-time directly into the browser.
- **Advanced Tools**: Take screenshots, record screen videos, pull crash dumps, and connect via Wi-Fi.

---

## 🚀 Installation & Usage

This application is designed to be completely self-configuring. You only need to run the installer script for your operating system **once**. After that, you can simply use the shortcut that gets created!

### Windows Users
1. Double-click the `install_windows.bat` file.
   * If you don't have Python installed, it will halt and prompt you to download it. **Important: check the "Add python.exe to PATH" box during the Python installation!**
   * The installer will then automatically download necessary dependencies (like Flask) and place a **Log Collector** shortcut on your Desktop.
2. Double-click the **Log Collector** shortcut on your Desktop to start the app. The server will run in the background and automatically open the web UI in your browser.

### macOS Users
1. Open your terminal, navigate to this folder, and run the macOS installer:
   ```bash
   chmod +x install_mac.sh run.sh
   ./install_mac.sh
   ```
   *(This script will automatically install Homebrew, Python, and the iOS/Android dependencies if you don't have them).*
2. The installer will generate a native **Log Collector.app** shortcut on your Desktop.
3. Double-click the **Log Collector.app** shortcut on your Desktop whenever you want to use the application!

### Ubuntu / Linux Users
1. Open your terminal, navigate to this folder, and run the Linux installer:
   ```bash
   chmod +x install_ubuntu.sh run.sh
   ./install_ubuntu.sh
   ```
   *(This script will automatically ensure Python and Flask are installed correctly).*
2. The installer will add the **Log Collector** shortcut directly to your system's Application Menu.
3. You can now press the Super/Windows key, search for **Log Collector**, and click it to launch the app!

---

## 🛠️ Advanced Tools (Android Only)
- **Screenshot**: Captures the current device screen and saves it to the `collected_data` folder.
- **Screen Record**: Records a video of the device screen until you click "Stop Recording".
- **Crash Dump**: Extracts the most recent fatal crash logs.
- **Wireless Connect**: Connect to an Android device over your local Wi-Fi network instead of USB.

## 📁 Data Storage
All logs, screenshots, and videos are saved directly into the `collected_data` directory within this folder.
