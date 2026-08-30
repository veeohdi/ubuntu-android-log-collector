#!/usr/bin/env python3
"""
Poll the OmniLog server until it responds, instead of guessing with a fixed
sleep before opening the browser. This matters most on the very first run,
when the server may still need to auto-install Flask (which can take far
longer than a second or two) before it's actually ready to serve requests.

Used by run.sh and run.bat. Exits 0 as soon as the server responds, or 1
if it never comes up within MAX_WAIT_SECONDS (the browser is opened either
way; a slightly-early open just means a manual refresh in the worst case).
"""
import sys
import time
import urllib.request

URL = "http://127.0.0.1:8085/api/heartbeat"
MAX_WAIT_SECONDS = 30
POLL_INTERVAL_SECONDS = 0.5


def main():
    deadline = time.time() + MAX_WAIT_SECONDS
    while time.time() < deadline:
        try:
            urllib.request.urlopen(URL, timeout=1)
            return 0
        except Exception:
            time.sleep(POLL_INTERVAL_SECONDS)
    return 1


if __name__ == "__main__":
    sys.exit(main())
