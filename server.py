#!/usr/bin/env python3
import os
import sys
import re
import subprocess
import time
import datetime
import shutil
import tempfile
import threading
import queue
import uuid
import werkzeug.utils

def check_dependencies():
    missing_deps = False
    
    try:
        import flask
    except ImportError:
        print("[!] Missing dependency: Flask")
        missing_deps = True

    # idevicesyslog check (Linux/macOS only, skip on Windows)
    if os.name != 'nt':
        if not shutil.which("idevicesyslog"):
            print("[~] Optional dependency not found: libimobiledevice-utils (iOS support only)")
            print("    To enable iOS logging, run: sudo apt-get install libimobiledevice-utils")

    if missing_deps:
        print("\nAutomating installation of missing dependencies...")
        if os.name == 'nt':
            # Windows: use pip
            try:
                subprocess.run([sys.executable, "-m", "pip", "install", "flask"], check=True)
                print("\n[+] Dependencies installed successfully! Restarting server...\n")
                os.execv(sys.executable, ['python'] + sys.argv)
            except Exception as e:
                print(f"\n[!] Error during installation: {e}")
                sys.exit(1)
        elif sys.platform == 'darwin':
            # macOS: use pip3 with break-system-packages support
            try:
                subprocess.run([sys.executable, "-m", "pip", "install", "flask", "--break-system-packages"], check=True)
                print("\n[+] Dependencies installed successfully! Restarting server...\n")
                os.execv(sys.executable, ['python3'] + sys.argv)
            except Exception as e:
                print(f"\n[!] Error during installation: {e}")
                sys.exit(1)
        else:
            # Linux: use pip rather than a distro package manager. apt-get only
            # works on Debian/Ubuntu; pip works the same way on Fedora, Arch,
            # openSUSE, etc., and matches what we already do on macOS.
            try:
                subprocess.run([sys.executable, "-m", "pip", "install", "flask", "--break-system-packages"], check=True)
                print("\n[+] Dependencies installed successfully! Restarting server...\n")
                os.execv(sys.executable, ['python3'] + sys.argv)
            except Exception as e:
                print(f"\n[!] Error during installation: {e}")
                print("    Try installing Flask manually, e.g.: pip3 install flask --break-system-packages")
                sys.exit(1)

# Check and install Flask before importing it
check_dependencies()

from flask import Flask, request, jsonify, Response, send_from_directory, abort, send_file, after_this_request

app = Flask(__name__)

# Global state
log_process = None
log_file_handle = None
log_thread = None
log_stop_event = threading.Event()
log_subscribers = []
log_subscribers_lock = threading.Lock()
record_process = None
record_device_serial = None  # device targeted by the in-progress recording, if any

# Heartbeat & Auto-shutdown state
server_start_time = time.time()
last_heartbeat_time = time.time()
has_client_connected = False
heartbeat_lock = threading.Lock()

INITIAL_LAUNCH_GRACE_SECONDS = 30.0  # Seconds to wait for initial browser launch
# Seconds without a heartbeat before we treat the browser as gone and auto-shutdown.
# Kept generous on purpose: browsers throttle timers in backgrounded tabs (Chrome's
# "intensive throttling" can drop a repeating setInterval to about once a minute
# after ~5 minutes hidden), and a QA tester alt-tabbing to the device mid-capture
# shouldn't have their session killed. A real tab close is handled immediately and
# separately via /api/tab_closed (see api_tab_closed below), so this timeout only
# has to cover "the tab is still open but throttled/idle", not "the tab closed".
DISCONNECT_TIMEOUT_SECONDS = 90.0

def shutdown_server():
    """Cleanly clean up subprocesses and exit the server process."""
    global log_process, log_file_handle, record_process, record_device_serial
    print("\n[!] Browser window closed. Shutting down OmniLog server...")
    
    # Clean up logcat / sys logging
    try:
        log_stop_event.set()
        if log_process:
            try:
                log_process.terminate()
            except Exception:
                pass
        if log_file_handle and not log_file_handle.closed:
            try:
                log_file_handle.close()
            except Exception:
                pass
    except Exception:
        pass
        
    # Clean up screen recording if running
    try:
        if record_process:
            subprocess.run(build_adb_cmd(record_device_serial, "shell", "pkill", "-2", "screenrecord"), timeout=3, capture_output=True)
            try:
                record_process.terminate()
            except Exception:
                pass
    except Exception:
        pass

    # Exit process
    os._exit(0)

def watchdog_worker():
    """Background monitor that triggers shutdown when no browser tabs are active."""
    global last_heartbeat_time, has_client_connected
    while True:
        time.sleep(1.0)
        now = time.time()
        
        with heartbeat_lock:
            connected = has_client_connected
            last_ping = last_heartbeat_time
            
        if connected:
            # Browser has connected. Check if connection has lapsed.
            if now - last_ping > DISCONNECT_TIMEOUT_SECONDS:
                shutdown_server()
                break
        else:
            # Browser hasn't connected yet. Check initial launch timeout.
            if now - server_start_time > INITIAL_LAUNCH_GRACE_SECONDS:
                print("\n[!] No browser connected within initial startup window. Shutting down...")
                shutdown_server()
                break

def start_watchdog():
    t = threading.Thread(target=watchdog_worker, daemon=True)
    t.start()

# Start background watchdog on server initialization
start_watchdog()

def log_reader_worker(proc, file_handle, stop_event):
    """
    Background worker that continuously drains the subprocess stdout,
    writes directly to disk, and broadcasts to active SSE client queues.
    """
    try:
        for raw_line in iter(proc.stdout.readline, ''):
            if not raw_line and proc.poll() is not None:
                break
            
            # Persist to disk
            if file_handle and not file_handle.closed:
                try:
                    file_handle.write(raw_line)
                    file_handle.flush()
                except Exception:
                    pass
            
            clean_line = raw_line.rstrip('\r\n')
            if clean_line:
                with log_subscribers_lock:
                    for q in list(log_subscribers):
                        try:
                            q.put_nowait(clean_line)
                        except queue.Full:
                            pass
            
            if stop_event.is_set():
                break
    except Exception as e:
        print(f"[!] Error in background log reader: {e}")
    finally:
        if file_handle and not file_handle.closed:
            try:
                file_handle.close()
            except Exception:
                pass
        with log_subscribers_lock:
            for q in list(log_subscribers):
                try:
                    q.put_nowait(None)
                except Exception:
                    pass

# ─────────────────────────────────────────────
# Security: path traversal protection
# ─────────────────────────────────────────────
_SAFE_FILENAME_RE = re.compile(r'^[a-zA-Z0-9_\-]+$')

def sanitize_filename(name: str, default: str = "bug_log") -> str:
    """
    Strip extension, validate, and return a safe base filename.
    Rejects anything with path separators, dots, or special characters.
    """
    # Strip common extensions
    for ext in ('.txt', '.mp4', '.png'):
        if name.endswith(ext):
            name = name[:-len(ext)]
    # Replace common illegal chars with underscore
    name = re.sub(r'[^a-zA-Z0-9_\-]', '_', name)
    # Collapse multiple underscores
    name = re.sub(r'_+', '_', name).strip('_')
    if not name:
        return default
    # Hard limit length
    return name[:64]

def get_session_path(session_name: str, prefix: str, ext: str) -> str:
    """
    Build an absolute path inside collected_data/<session_name> and verify it doesn't escape.
    Raises ValueError on traversal attempts.
    """
    app_dir = os.path.dirname(os.path.abspath(__file__))
    collected_dir = os.path.join(app_dir, "collected_data")
    
    # Ensure base collected_data dir exists
    if not os.path.exists(collected_dir):
        os.makedirs(collected_dir, exist_ok=True)
        
    session_name = sanitize_filename(session_name)
    session_dir = os.path.join(collected_dir, session_name)
    
    # Ensure session dir exists
    if not os.path.exists(session_dir):
        os.makedirs(session_dir, exist_ok=True)
        
    timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    filename = f"{prefix} {session_name}_{timestamp}{ext}"
    target = os.path.realpath(os.path.join(session_dir, filename))
    
    if not target.startswith(os.path.realpath(collected_dir) + os.sep):
        raise ValueError(f"Path traversal attempt detected: {filename!r}")
        
    return target

# ─────────────────────────────────────────────
# ADB path resolution (bundled or system)
# ─────────────────────────────────────────────
def get_adb_path():
    sys_adb = shutil.which("adb")
    if sys_adb:
        return "adb"
        
    base_dir = os.path.dirname(os.path.abspath(__file__))
    if os.name == 'nt':
        local_adb = os.path.join(base_dir, 'windows', 'deps', 'adb.exe')
    else:
        local_adb = os.path.join(base_dir, 'deps', 'adb')
        
    if os.path.exists(local_adb):
        return local_adb
    return "adb"  # last resort fallback

adb_path = get_adb_path()

def build_adb_cmd(serial, *args):
    """
    Build an adb argv list, optionally targeting one device via -s <serial>.
    Without this, every adb call implicitly targets "the" device and fails
    with "error: more than one device/emulator" as soon as a tester has two
    devices or an emulator connected at once.
    """
    cmd = [adb_path]
    if serial:
        cmd.extend(["-s", serial])
    cmd.extend(args)
    return cmd

# ─────────────────────────────────────────────
# ADB device check
# ─────────────────────────────────────────────
_SAFE_PATH_RE = re.compile(r'^[a-zA-Z0-9/_\-. ]+$')

def check_adb_status(serial=None):
    """Verify an ADB device is connected. Raises RuntimeError if not."""
    try:
        res = subprocess.run(build_adb_cmd(serial, "get-state"), capture_output=True, text=True, timeout=5)
        if res.returncode != 0 or "device" not in res.stdout:
            raise RuntimeError("No ADB device connected. Please connect a device and try again.")
    except FileNotFoundError:
        raise RuntimeError("ADB not found. Please install ADB or connect a device.")
    except subprocess.TimeoutExpired:
        raise RuntimeError("ADB timed out. Is the device connected?")

# ─────────────────────────────────────────────
# Routes
# ─────────────────────────────────────────────
@app.before_request
def require_json():
    if request.path.startswith('/api/') and request.method == 'POST':
        if request.path in ('/api/files/push', '/api/tab_closed', '/api/heartbeat'):
            return
        if request.content_length and request.content_length > 0:
            if not request.is_json:
                return jsonify({"status": "error", "message": "Content-Type must be application/json"}), 415

@app.route('/api/heartbeat', methods=['GET', 'POST'])
def api_heartbeat():
    global last_heartbeat_time, has_client_connected
    with heartbeat_lock:
        last_heartbeat_time = time.time()
        has_client_connected = True
    return jsonify({"status": "ok", "time": last_heartbeat_time})

@app.route('/api/devices', methods=['GET'])
def list_devices():
    """List connected Android devices/emulators so the UI can offer a picker
    when more than one is attached (adb otherwise just errors out with
    "more than one device/emulator" on every command)."""
    try:
        res = subprocess.run([adb_path, "devices", "-l"], capture_output=True, text=True, timeout=5)
    except Exception as e:
        return jsonify({"status": "error", "message": str(e), "devices": []}), 500

    devices = []
    for line in res.stdout.splitlines()[1:]:  # first line is "List of devices attached"
        line = line.strip()
        if not line:
            continue
        parts = line.split()
        if len(parts) < 2:
            continue
        serial, state = parts[0], parts[1]
        if state != "device":
            continue  # skip "unauthorized" / "offline" entries — they can't be targeted yet
        model = next((p.split(':', 1)[1] for p in parts[2:] if p.startswith("model:")), "")
        devices.append({"serial": serial, "model": model})

    return jsonify({"status": "success", "devices": devices})

@app.route('/api/tab_closed', methods=['POST'])
def api_tab_closed():
    global last_heartbeat_time
    with heartbeat_lock:
        # Accelerate shutdown when tab explicitly closes
        last_heartbeat_time = time.time() - (DISCONNECT_TIMEOUT_SECONDS - 2.0)
    return jsonify({"status": "ok"})

@app.route('/')
def index():
    global last_heartbeat_time, has_client_connected
    with heartbeat_lock:
        last_heartbeat_time = time.time()
        has_client_connected = True
    return send_from_directory('.', 'index.html')

@app.route('/<path:path>')
def static_files(path):
    allowed_files = {'index.html', 'style.css', 'app.js', 'icon.svg'}
    if path in allowed_files:
        return send_from_directory('.', path)
    abort(404)

@app.route('/api/clear', methods=['POST'])
def clear_logs():
    data = request.get_json(silent=True) or {}
    target_os = data.get('os', 'android')
    serial = data.get('device') or None
    
    if target_os == 'ios':
        return jsonify({"status": "success", "message": "iOS does not require manual clearing."})
        
    try:
        res = subprocess.run(build_adb_cmd(serial, "logcat", "-c"), capture_output=True, text=True, timeout=10)
        if res.returncode == 0:
            return jsonify({"status": "success", "message": "Logs cleared successfully."})
        else:
            return jsonify({"status": "error", "message": res.stderr.strip() or "ADB error."}), 400
    except subprocess.TimeoutExpired:
        return jsonify({"status": "error", "message": "ADB timed out. Is your device connected?"}), 408
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500

@app.route('/api/connect_wireless', methods=['POST'])
def connect_wireless():
    data = request.get_json(silent=True) or {}
    ip = data.get('ip', '').strip()
    if not ip:
        return jsonify({"status": "error", "message": "IP address is required"}), 400
        
    target_ip = ip if ":" in ip else f"{ip}:5555"
    try:
        res = subprocess.run([adb_path, "connect", target_ip], capture_output=True, text=True, timeout=15)
        output = res.stdout.strip() or res.stderr.strip()
        if "connected to" in output.lower() or "already connected" in output.lower():
            return jsonify({"status": "success", "message": output})
        else:
            return jsonify({"status": "error", "message": output}), 400
    except subprocess.TimeoutExpired:
        return jsonify({"status": "error", "message": "Connection timed out."}), 408
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500

@app.route('/api/disconnect_wireless', methods=['POST'])
def disconnect_wireless():
    try:
        res = subprocess.run([adb_path, "disconnect"], capture_output=True, text=True, timeout=15)
        output = res.stdout.strip() or res.stderr.strip()
        return jsonify({"status": "success", "message": output})
    except subprocess.TimeoutExpired:
        return jsonify({"status": "error", "message": "Disconnection timed out."}), 408
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500

@app.route('/api/wireless/tcpip', methods=['POST'])
def wireless_tcpip():
    data = request.get_json(silent=True) or {}
    serial = data.get('device') or None
    try:
        res = subprocess.run(build_adb_cmd(serial, "tcpip", "5555"), capture_output=True, text=True, timeout=10)
        output = res.stdout.strip() or res.stderr.strip()
        if res.returncode == 0:
            return jsonify({"status": "success", "message": "ADB restarted in TCP mode. You can now unplug your USB cable."})
        else:
            return jsonify({"status": "error", "message": output or "Failed to start TCP mode."}), 400
    except subprocess.TimeoutExpired:
        return jsonify({"status": "error", "message": "ADB timed out. Is a device connected via USB?"}), 408
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500

@app.route('/api/wireless/pair', methods=['POST'])
def wireless_pair():
    data = request.get_json(silent=True) or {}
    ip = data.get('ip', '').strip()
    code = data.get('code', '').strip()
    
    if not ip or not code:
        return jsonify({"status": "error", "message": "IP address and pairing code are required."}), 400
        
    try:
        res = subprocess.run([adb_path, "pair", ip, code], capture_output=True, text=True, timeout=15)
        output = res.stdout.strip() or res.stderr.strip()
        if "Successfully paired to" in output or "Success" in output:
            return jsonify({"status": "success", "message": output})
        else:
            return jsonify({"status": "error", "message": output}), 400
    except subprocess.TimeoutExpired:
        return jsonify({"status": "error", "message": "Pairing timed out."}), 408
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500

@app.route('/api/start', methods=['POST'])
def start_logging():
    global log_process, log_file_handle, log_thread, log_stop_event
    data = request.get_json(silent=True) or {}
    raw_filename = data.get('filename', 'bug_log.txt')
    target_os = data.get('os', 'android')
    app_filter = data.get('app_filter', '').strip()
    serial = data.get('device') or None
    
    # Sanitize filename and build safe path
    session_name = raw_filename
    try:
        filepath = get_session_path(session_name, "[logs]", ".txt")
    except ValueError as e:
        return jsonify({"status": "error", "message": str(e)}), 400
    
    # If already running, clean up first
    log_stop_event.set()
    if log_process:
        try:
            log_process.terminate()
            log_process.wait(timeout=3)
        except Exception:
            pass
        log_process = None
    if log_thread and log_thread.is_alive():
        log_thread.join(timeout=2)
        log_thread = None
    if log_file_handle and not log_file_handle.closed:
        try:
            log_file_handle.close()
        except Exception:
            pass
        log_file_handle = None
            
    try:
        log_file_handle = open(filepath, 'w', encoding='utf-8', errors='replace')
        
        if target_os == 'ios':
            cmd = ["idevicesyslog"]
        else:
            cmd = build_adb_cmd(serial, "logcat", "-v", "threadtime")
            if app_filter:
                cmd.extend(["-e", app_filter])
            
        log_process = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1
        )
        
        log_stop_event.clear()
        log_thread = threading.Thread(
            target=log_reader_worker,
            args=(log_process, log_file_handle, log_stop_event),
            daemon=True
        )
        log_thread.start()
        
        return jsonify({"status": "success", "filepath": filepath})
    except FileNotFoundError as e:
        return jsonify({"status": "error", "message": f"Command not found: {e.filename}. Is the tool installed?"}), 500
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500

@app.route('/api/stream')
def stream_logs():
    def generate():
        client_queue = queue.Queue(maxsize=2000)
        with log_subscribers_lock:
            log_subscribers.append(client_queue)
            
        try:
            time.sleep(0.1)
            if not log_process or log_process.poll() is not None:
                yield "data: [SYS] No active log process.\n\n"
                return

            while True:
                try:
                    line = client_queue.get(timeout=1.0)
                    if line is None:
                        yield "data: [SYS] Log process ended.\n\n"
                        break
                    yield f"data: {line}\n\n"
                except queue.Empty:
                    # Heartbeat comment to keep SSE connection alive
                    if log_process and log_process.poll() is not None:
                        yield "data: [SYS] Log process ended.\n\n"
                        break
                    yield ": heartbeat\n\n"
        finally:
            with log_subscribers_lock:
                if client_queue in log_subscribers:
                    log_subscribers.remove(client_queue)
            
    return Response(
        generate(),
        mimetype='text/event-stream',
        headers={
            'Cache-Control': 'no-cache',
            'X-Accel-Buffering': 'no'
        }
    )

@app.route('/api/stop', methods=['POST'])
def stop_logging():
    global log_process, log_file_handle, log_thread
    log_stop_event.set()
    if log_process:
        try:
            log_process.terminate()
            log_process.wait(timeout=3)
        except Exception:
            try:
                log_process.kill()
            except Exception:
                pass
        log_process = None
    if log_thread and log_thread.is_alive():
        log_thread.join(timeout=2)
        log_thread = None
    if log_file_handle and not log_file_handle.closed:
        try:
            log_file_handle.close()
        except Exception:
            pass
        log_file_handle = None
    return jsonify({"status": "success", "message": "Log collection stopped."})

@app.route('/api/screenshot', methods=['POST'])
def take_screenshot():
    data = request.get_json(silent=True) or {}
    target_os = data.get('os', 'android')
    session_name = data.get('filename', 'bug_log')
    serial = data.get('device') or None
    try:
        filepath = get_session_path(session_name, "[image]", ".png")
    except ValueError as e:
        return jsonify({"status": "error", "message": str(e)}), 400
    
    try:
        if target_os == 'ios':
            res = subprocess.run(["idevicescreenshot", filepath], capture_output=True, text=True, timeout=15)
            if res.returncode != 0:
                return jsonify({"status": "error", "message": res.stderr.strip() or "Screenshot failed"}), 400
        else:
            with open(filepath, 'wb') as f:
                res = subprocess.run(build_adb_cmd(serial, "exec-out", "screencap", "-p"), stdout=f, stderr=subprocess.PIPE, timeout=10)
            if res.returncode != 0:
                # Clean up empty/broken file
                if os.path.exists(filepath):
                    os.remove(filepath)
                err = res.stderr.decode('utf-8', errors='ignore') if res.stderr else "Screenshot failed"
                return jsonify({"status": "error", "message": err}), 400
                
        return jsonify({"status": "success", "message": f"Saved {os.path.basename(filepath)} to collected_data/{session_name}/"})
    except subprocess.TimeoutExpired:
        return jsonify({"status": "error", "message": "Screenshot timed out. Is the device connected?"}), 408
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500

@app.route('/api/record/start', methods=['POST'])
def start_record():
    global record_process, record_device_serial
    data = request.get_json(silent=True) or {}
    target_os = data.get('os', 'android')
    serial = data.get('device') or None
    if target_os == 'ios':
        return jsonify({"status": "error", "message": "Screen recording not supported on iOS via this tool"}), 400
        
    if record_process and record_process.poll() is None:
        return jsonify({"status": "error", "message": "Recording already in progress"}), 400
        
    try:
        # Enable touch indicators — try both methods for broad Android compatibility
        subprocess.run(
            build_adb_cmd(serial, "shell", "settings", "put", "system", "show_touches", "1"),
            timeout=5, capture_output=True
        )
        # Small pause to let the setting propagate before recording starts
        time.sleep(0.5)
        record_process = subprocess.Popen(build_adb_cmd(serial, "shell", "screenrecord", "--bit-rate", "2000000", "/sdcard/bug_record.mp4"))
        record_device_serial = serial
        
        # Give it a moment to start and check if it failed immediately
        time.sleep(1.0)
        if record_process.poll() is not None:
            record_process = None
            record_device_serial = None
            return jsonify({"status": "error", "message": "Failed to start screen recording. Device might be disconnected or screenrecord not supported."}), 400
            
        return jsonify({"status": "success", "message": "Screen recording started (touches visible)"})
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500

@app.route('/api/record/stop', methods=['POST'])
def stop_record():
    global record_process, record_device_serial
    data = request.get_json(silent=True) or {}
    target_os = data.get('os', 'android')
    # Prefer the device the recording was actually started on; fall back to
    # whatever the client currently has selected (e.g. server was restarted).
    serial = record_device_serial or data.get('device') or None
    if target_os == 'ios':
        return jsonify({"status": "error", "message": "Not supported on iOS"}), 400
        
    has_remote_recording = False
    try:
        chk = subprocess.run(build_adb_cmd(serial, "shell", "pidof", "screenrecord"), capture_output=True, text=True, timeout=3)
        if chk.returncode == 0 and chk.stdout.strip():
            has_remote_recording = True
    except Exception:
        pass

    if not record_process and not has_remote_recording:
        return jsonify({"status": "error", "message": "No recording in progress"}), 400
        
    try:
        # Signal remote screenrecord process with SIGINT (2) to cleanly finalize MP4 container
        subprocess.run(build_adb_cmd(serial, "shell", "pkill", "-2", "screenrecord"), timeout=5, capture_output=True)
    except Exception:
        pass
        
    if record_process:
        try:
            record_process.wait(timeout=4)
        except Exception:
            try:
                record_process.terminate()
            except Exception:
                pass
        record_process = None
    record_device_serial = None
    
    session_name = data.get('filename', 'bug_log')
    try:
        filepath = get_session_path(session_name, "[video]", ".mp4")
    except ValueError as e:
        return jsonify({"status": "error", "message": str(e)}), 400
    
    try:
        time.sleep(1.0)  # Allow device a moment to finalize and flush MP4 index
        res = subprocess.run(build_adb_cmd(serial, "pull", "/sdcard/bug_record.mp4", filepath), capture_output=True, text=True, timeout=30)
        subprocess.run(build_adb_cmd(serial, "shell", "rm", "-f", "/sdcard/bug_record.mp4"), timeout=5, capture_output=True)
        # Disable touch indicators after stopping
        subprocess.run(
            build_adb_cmd(serial, "shell", "settings", "put", "system", "show_touches", "0"),
            timeout=5, capture_output=True
        )
        if res.returncode == 0:
            return jsonify({"status": "success", "message": f"Saved {os.path.basename(filepath)} to collected_data/{session_name}/"})
        else:
            return jsonify({"status": "error", "message": res.stderr or "Pull failed"}), 400
    except subprocess.TimeoutExpired:
        return jsonify({"status": "error", "message": "Download timed out."}), 408
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500

@app.route('/api/crash', methods=['POST'])
def extract_crash():
    data = request.get_json(silent=True) or {}
    target_os = data.get('os', 'android')
    if target_os == 'ios':
        return jsonify({"status": "error", "message": "Not supported on iOS via this tool"}), 400
        
    serial = data.get('device') or None
    session_name = data.get('filename', 'bug_log')
    try:
        filepath = get_session_path(session_name, "[crash]", ".txt")
    except ValueError as e:
        return jsonify({"status": "error", "message": str(e)}), 400
    
    try:
        res = subprocess.run(build_adb_cmd(serial, "logcat", "-b", "crash", "-d"), capture_output=True, text=True, timeout=10)
        if res.returncode == 0:
            if not res.stdout.strip():
                return jsonify({"status": "error", "message": "No crash logs found on device."}), 404
            with open(filepath, 'w', encoding='utf-8', errors='replace') as f:
                f.write(res.stdout)
            return jsonify({"status": "success", "message": f"Saved {os.path.basename(filepath)} to collected_data/{session_name}/"})
        else:
            return jsonify({"status": "error", "message": res.stderr or "ADB error"}), 400
    except subprocess.TimeoutExpired:
        return jsonify({"status": "error", "message": "ADB timed out."}), 408
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500

@app.route('/api/meminfo', methods=['POST'])
def get_meminfo():
    data = request.get_json(silent=True) or {}
    target_os = data.get('os', 'android')
    if target_os == 'ios':
        return jsonify({"status": "error", "message": "Memory dumpsys not supported on iOS"}), 400
        
    serial = data.get('device') or None
    pkg = (data.get('package') or '').strip()
    session_name = data.get('filename', 'bug_log')
    save_to_file = data.get('save', True)
    
    # Safe package name validation (letters, numbers, dots, underscores)
    if pkg and not re.match(r'^[a-zA-Z0-9_\.]+$', pkg):
        return jsonify({"status": "error", "message": "Invalid package name."}), 400

    adb_args = ["shell", "dumpsys", "meminfo"]
    if pkg:
        adb_args.append(pkg)
        prefix = f"[meminfo_{pkg}]"
    else:
        prefix = "[meminfo_system]"

    try:
        res = subprocess.run(build_adb_cmd(serial, *adb_args), capture_output=True, text=True, timeout=15)
        if res.returncode == 0:
            output = res.stdout
            if not output.strip():
                return jsonify({"status": "error", "message": "Empty meminfo output received from device."}), 404
                
            saved_msg = ""
            if save_to_file:
                try:
                    filepath = get_session_path(session_name, prefix, ".txt")
                    with open(filepath, 'w', encoding='utf-8', errors='replace') as f:
                        f.write(output)
                    saved_msg = f"Saved {os.path.basename(filepath)} to collected_data/{session_name}/"
                except Exception:
                    pass
                    
            return jsonify({
                "status": "success",
                "package": pkg or "system",
                "meminfo": output,
                "message": saved_msg or "Meminfo retrieved successfully."
            })
        else:
            return jsonify({"status": "error", "message": res.stderr.strip() or "ADB error running meminfo"}), 400
    except subprocess.TimeoutExpired:
        return jsonify({"status": "error", "message": "ADB dumpsys meminfo timed out."}), 408
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500

@app.route('/api/health', methods=['GET'])
def health_check():
    target_os = request.args.get('os', 'android')
    serial = request.args.get('device') or None
    status_info = {
        "os": target_os,
        "connected": False,
        "message": ""
    }
    
    try:
        if target_os == 'ios':
            if sys.platform == 'win32':
                status_info["message"] = "iOS not supported on Windows."
            else:
                res = subprocess.run(["idevice_id", "-l"], capture_output=True, text=True, timeout=5)
                if res.returncode == 0 and res.stdout.strip():
                    status_info["connected"] = True
                    status_info["message"] = f"iOS device connected: {res.stdout.strip().splitlines()[0]}"
                else:
                    status_info["message"] = "No iOS device found or libimobiledevice is not installed."
        else:
            res = subprocess.run(build_adb_cmd(serial, "get-state"), capture_output=True, text=True, timeout=5)
            if res.returncode == 0 and res.stdout.strip() == "device":
                status_info["connected"] = True
                status_info["message"] = "Android device connected and authorized."
            else:
                status_info["message"] = res.stderr.strip() or res.stdout.strip() or "No Android device connected."
    except Exception as e:
        status_info["message"] = f"Error checking connection: {str(e)}"
        
    return jsonify(status_info)


@app.route('/api/files/push', methods=['POST'])
def api_files_push():
    serial = request.form.get('device') or None
    try:
        check_adb_status(serial)
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 400
        
    if 'file' not in request.files:
        return jsonify({"status": "error", "message": "No file part"}), 400
    file = request.files['file']
    if not file or file.filename == '':
        return jsonify({"status": "error", "message": "No selected file"}), 400
    
    raw_filename = os.path.basename(file.filename)
    filename = werkzeug.utils.secure_filename(raw_filename)
    if not filename:
        ext = os.path.splitext(raw_filename)[1] or ".bin"
        filename = f"upload_{int(time.time())}{ext}"
        
    # Prefix with a uuid so two near-simultaneous uploads with the same
    # original filename can't race on the same temp path.
    tmp_path = os.path.join(tempfile.gettempdir(), f"{uuid.uuid4().hex}_{filename}")
    file.save(tmp_path)
    
    try:
        subprocess.run(build_adb_cmd(serial, "push", tmp_path, f"/sdcard/Download/{filename}"), check=True, capture_output=True)
        return jsonify({"status": "success", "message": f"Pushed {filename} to /sdcard/Download/"})
    except subprocess.CalledProcessError as e:
        return jsonify({"status": "error", "message": f"Push failed: {e.stderr.decode('utf-8', errors='replace')}"}), 500
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500
    finally:
        if os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except Exception:
                pass

@app.route('/api/files/list', methods=['POST'])
def api_files_list():
    data = request.get_json(silent=True) or {}
    serial = data.get('device') or None
    try:
        check_adb_status(serial)
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 400
        
    path = data.get('path', '/sdcard/Download/')
    # Sanitize path to prevent shell injection while allowing spaces
    if not _SAFE_PATH_RE.match(path):
        return jsonify({"status": "error", "message": "Invalid path characters"}), 400
    try:
        # `adb shell` joins its argv with plain spaces before handing the result
        # to the device's shell, so a bare path containing a space (e.g. the
        # default "WhatsApp Images" folder) would otherwise get split into
        # multiple arguments on the remote end and break the listing.
        # _SAFE_PATH_RE above already forbids quote characters, so it's safe
        # to wrap the path in single quotes ourselves as one remote command.
        remote_cmd = f"ls -1p '{path}'"
        result = subprocess.run(build_adb_cmd(serial, "shell", remote_cmd), check=True, capture_output=True, text=True)
        files = result.stdout.strip().split('\n')
        files = [f.strip() for f in files if f.strip() and not f.startswith('ls:')]
        
        parsed_files = []
        for f in files:
            is_dir = f.endswith('/')
            name = f[:-1] if is_dir else f
            parsed_files.append({"name": name, "is_dir": is_dir})
            
        return jsonify({"status": "success", "files": parsed_files, "path": path})
    except subprocess.CalledProcessError as e:
        return jsonify({"status": "error", "message": f"List failed: {e.stderr.strip()}"}), 500
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500

@app.route('/api/files/pull', methods=['GET'])
def api_files_pull():
    serial = request.args.get('device') or None
    try:
        check_adb_status(serial)
    except Exception as e:
        abort(400, str(e))
        
    path = request.args.get('path')
    if not path:
        abort(400, "Missing path parameter")
    if not _SAFE_PATH_RE.match(path):
        abort(400, "Invalid path characters")
    path = path.rstrip('/')
    filename = path.split('/')[-1]
    if not filename:
        abort(400, "Invalid file path")
    # Prefix with a uuid so two near-simultaneous pulls of same-named files
    # from different folders can't collide on the same temp path.
    tmp_path = os.path.join(tempfile.gettempdir(), f"{uuid.uuid4().hex}_{filename}")
    
    try:
        subprocess.run(build_adb_cmd(serial, "pull", path, tmp_path), check=True, capture_output=True)
        @after_this_request
        def remove_file(response):
            try:
                os.remove(tmp_path)
            except Exception:
                pass
            return response
        return send_file(tmp_path, as_attachment=True, download_name=filename)
    except subprocess.CalledProcessError as e:
        abort(500, f"Pull failed: {e.stderr.decode('utf-8', errors='replace')}")
    except Exception as e:
        abort(500, str(e))

if __name__ == '__main__':
    print("=====================================================")
    print("OmniLog Web Server")
    print("=====================================================")
    print(f"  ADB path: {adb_path}")
    print("  Starting server on http://127.0.0.1:8085")
    print("  Press Ctrl+C to quit.")
    print("=====================================================")
    try:
        app.run(host='127.0.0.1', port=8085, threaded=True, debug=False)
    except OSError as e:
        if "Address already in use" in str(e) or e.errno == 98:
            print("\n[!] Error: Port 8085 is already in use by another process.")
            print("    Please close the existing OmniLog server or kill the process using port 8085.")
        else:
            print(f"\n[!] Server error: {e}")
        sys.exit(1)
