#!/usr/bin/env bash
# ==============================================================================
# Ubuntu Android Device Log Collector
# Based on uTest Academy Guidelines for Linux
# ==============================================================================

# Terminal Colors
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
CYAN='\033[0;36m'
BOLD='\033[1m'
NC='\033[0m' # No Color

clear
echo -e "${CYAN}${BOLD}======================================================${NC}"
echo -e "${CYAN}${BOLD}     UBUNTU ANDROID DEVICE LOG COLLECTOR (uTest)      ${NC}"
echo -e "${CYAN}${BOLD}======================================================${NC}"
echo ""

# Step 1: Check ADB Prerequisite
echo -e "${BLUE}[Step 1/4] Checking ADB Installation...${NC}"
if ! command -v adb &> /dev/null; then
    echo -e "${RED}[!] ADB is not installed on this Ubuntu system.${NC}"
    echo -e "${YELLOW}To install ADB, run the following command in terminal:${NC}"
    echo -e "    ${BOLD}sudo apt-get install adb${NC}"
    echo ""
    read -p "Would you like to run 'sudo apt-get install adb' now? (y/n): " INSTALL_ADB
    if [[ "$INSTALL_ADB" =~ ^[Yy]$ ]]; then
        sudo apt-get update && sudo apt-get install -y adb
    else
        echo -e "${RED}Exiting. Please install ADB and re-run this script.${NC}"
        exit 1
    fi
fi
echo -e "${GREEN}[✓] ADB is available.${NC}"
echo ""

# Step 2: Ask user for log filename
echo -e "${BLUE}[Step 2/4] Configure Log File Name${NC}"
read -p "Enter a name for your log file (e.g. login_bug_report): " LOG_NAME

if [ -z "$LOG_NAME" ]; then
    LOG_NAME="android_bug_log_$(date +%Y%m%d_%H%M%S)"
fi

# Ensure .txt extension
if [[ "$LOG_NAME" != *.txt ]]; then
    LOG_FILE="${LOG_NAME}.txt"
else
    LOG_FILE="${LOG_NAME}"
fi

echo -e "${GREEN}[✓] Log will be saved as: ${BOLD}${LOG_FILE}${NC}"
echo ""

# Step 3: Clear old logs stored so far
echo -e "${BLUE}[Step 3/4] Clearing stored device logs (adb logcat -c)...${NC}"
adb logcat -c
if [ $? -eq 0 ]; then
    echo -e "${GREEN}[✓] Device log cache cleared successfully!${NC}"
else
    echo -e "${YELLOW}[!] Warning: ADB device not detected or unauthorized.${NC}"
    echo "    Please plug in your Android device with USB Debugging enabled."
    read -p "Press Enter once your device is connected..." NULL
    adb logcat -c
fi
echo ""

# Step 4: Start reproduction hint & log collection
echo -e "${CYAN}${BOLD}======================================================${NC}"
echo -e "${YELLOW}${BOLD} ⚡ HINT: START REPRODUCING YOUR BUG NOW! ${NC}"
echo -e "${CYAN}${BOLD}======================================================${NC}"
echo -e "1. Perform your bug sequence on your mobile phone from start to end."
echo -e "2. ${RED}${BOLD}Press Ctrl + C${NC} in this terminal when finished to stop recording."
echo -e "${CYAN}------------------------------------------------------${NC}"
echo -e "${GREEN}Logging active... Writing output to ${BOLD}${LOG_FILE}${NC}"
echo ""

# Run adb logcat -v threadtime > LOG_FILE
adb logcat -v threadtime > "$LOG_FILE"

# Ctrl+C signal lands here
echo ""
echo -e "${GREEN}${BOLD}======================================================${NC}"
echo -e "${GREEN}${BOLD} [✓] LOG COLLECTION STOPPED SUCCESSFULLY! ${NC}"
echo -e "${GREEN}${BOLD}======================================================${NC}"
echo -e "Log file created: ${BOLD}$(pwd)/${LOG_FILE}${NC}"
echo -e "File size: $(du -h "$LOG_FILE" | cut -f1)"
echo ""
echo -e "${CYAN}Next step: Upload ${BOLD}${LOG_FILE}${CYAN} to your uTest bug report.${NC}"
