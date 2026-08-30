#!/usr/bin/env bash

# Check if Python is installed
if ! command -v python3 &> /dev/null; then
    echo "Python 3 could not be found. Please install it first."
    exit 1
fi

echo "Starting the OmniLog Web Server..."

# Ensure we are in the correct directory (crucial for desktop shortcuts)
cd "$(dirname "$0")" || exit 1

# Run the server in the background
python3 server.py &
SERVER_PID=$!

# Wait for the server to actually be ready instead of guessing with a fixed
# sleep — the first run may need to install Flask, which can take much
# longer than a second or two.
python3 wait_for_server.py

# Open the default web browser (Ubuntu/Linux/Mac)
if command -v xdg-open &> /dev/null; then
    xdg-open "http://127.0.0.1:8085"
elif command -v open &> /dev/null; then
    open "http://127.0.0.1:8085"
else
    echo "Could not auto-open browser. Please manually go to http://127.0.0.1:8085"
fi

echo ""
echo "Web interface is now running in your browser!"
echo "Server PID: $SERVER_PID"
echo "Press [Ctrl+C] in this terminal to stop the web server when you are done."
echo ""

# Trap Ctrl+C (SIGINT) to elegantly kill the background Python server
trap "echo 'Shutting down server...'; kill $SERVER_PID; exit" INT

# Keep the script running so the user can use Ctrl+C
wait $SERVER_PID
