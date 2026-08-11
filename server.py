#!/usr/bin/env python3
import os
import sys
import re
import subprocess
import time
import datetime
import shutil
import tempfile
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
                print("\n[✓] Dependencies installed successfully! Restarting server...\n")
                os.execv(sys.executable, ['python'] + sys.argv)
            except Exception as e:
                print(f"\n[!] Error during installation: {e}")
                sys.exit(1)
        elif sys.platform == 'darwin':
            # macOS: use pip3
            try:
                subprocess.run([sys.executable, "-m", "pip", "install", "flask"], check=True)
                print("\n[✓] Dependencies installed successfully! Restarting server...\n")
                os.execv(sys.executable, ['python3'] + sys.argv)
            except Exception as e:
                print(f"\n[!] Error during installation: {e}")
                sys.exit(1)
        else:
            # Linux: use apt-get
            print("You may be prompted for your password to authorize the installation.\n")

            install_commands = ["apt-get install -y python3-flask"]
            full_command = "apt-get update && " + " && ".join(install_commands)
            if shutil.which("pkexec"):
                cmd = ["pkexec", "bash", "-c", full_command]
            else:
                cmd = ["sudo", "bash", "-c", full_command]
            try:
                res = subprocess.run(cmd)
                if res.returncode != 0:
                    print("\n[!] Failed to install dependencies. You may need to install them manually.")
                    sys.exit(1)
                print("\n[✓] Dependencies installed successfully! Restarting server...\n")
                os.execv(sys.executable, ['python3'] + sys.argv)
            except Exception as e:
                print(f"\n[!] Error during installation: {e}")
                sys.exit(1)

# Check and install Flask before importing it
check_dependencies()

from flask import Flask, request, jsonify, Response, send_from_directory, abort, send_file, after_this_request

app = Flask(__name__)

# Global state
log_process = None
log_file_handle = None
record_process = None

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

# ─────────────────────────────────────────────
# ADB device check
# ─────────────────────────────────────────────
_SAFE_PATH_RE = re.compile(r'^[a-zA-Z0-9/_\-.]+$')

def check_adb_status():
    """Verify an ADB device is connected. Raises RuntimeError if not."""
    try:
        res = subprocess.run([adb_path, "get-state"], capture_output=True, text=True, timeout=5)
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
        if request.path == '/api/files/push':
            return
        if not request.is_json:
            return jsonify({"status": "error", "message": "Content-Type must be application/json"}), 415

@app.route('/')
def index():
    return send_from_directory('.', 'index.html')

@app.route('/<path:path>')
def static_files(path):
    allowed_files = {'index.html', 'style.css', 'app.js', 'icon.svg'}
    if path in allowed_files:
        return send_from_directory('.', path)
    abort(404)

@app.route('/api/clear', methods=['POST'])
def clear_logs():
    data = request.json or {}
    target_os = data.get('os', 'android')
    
    if target_os == 'ios':
        return jsonify({"status": "success", "message": "iOS does not require manual clearing."})
        
    try:
        res = subprocess.run([adb_path, "logcat", "-c"], capture_output=True, text=True, timeout=10)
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
    data = request.json or {}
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
    try:
        res = subprocess.run([adb_path, "tcpip", "5555"], capture_output=True, text=True, timeout=10)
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
    data = request.json or {}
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
    global log_process, log_file_handle
    data = request.json or {}
    raw_filename = data.get('filename', 'bug_log.txt')
    target_os = data.get('os', 'android')
    app_filter = data.get('app_filter', '').strip()
    
    # Sanitize filename and build safe path
    session_name = raw_filename
    try:
        filepath = get_session_path(session_name, "[logs]", ".txt")
    except ValueError as e:
        return jsonify({"status": "error", "message": str(e)}), 400
    
    # If already running, clean up first
    if log_process:
        try:
            log_process.terminate()
            log_process.wait(timeout=3)
        except:
            pass
        log_process = None
    if log_file_handle and not log_file_handle.closed:
        log_file_handle.close()
        log_file_handle = None
            
    try:
        log_file_handle = open(filepath, 'w')
        
        if target_os == 'ios':
            cmd = ["idevicesyslog"]
        else:
            cmd = [adb_path, "logcat", "-v", "threadtime"]
            if app_filter:
                cmd.extend(["-e", app_filter])
            
        log_process = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1
        )
        return jsonify({"status": "success", "filepath": filepath})
    except FileNotFoundError as e:
        return jsonify({"status": "error", "message": f"Command not found: {e.filename}. Is the tool installed?"}), 500
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500

@app.route('/api/stream')
def stream_logs():
    def generate():
        global log_process, log_file_handle
        time.sleep(0.3)  # Allow process to start
        
        if not log_process:
            yield "data: [SYS] No log process found.\n\n"
            return
            
        try:
            while True:
                # Check if process has exited
                if log_process.poll() is not None:
                    yield "data: [SYS] Log process ended.\n\n"
                    break

                line = log_process.stdout.readline()
                if not line:
                    # Yield a heartbeat comment to keep SSE alive, then loop
                    yield ": heartbeat\n\n"
                    time.sleep(0.1)
                    continue
                
                # Write to local file
                if log_file_handle and not log_file_handle.closed:
                    log_file_handle.write(line)
                    log_file_handle.flush()
                
                clean_line = line.rstrip('\n\r')
                if clean_line:
                    yield f"data: {clean_line}\n\n"
                    
        except Exception as e:
            yield f"data: [SYS] Stream error: {str(e)}\n\n"
            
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
    global log_process, log_file_handle
    if log_process:
        try:
            log_process.terminate()
            log_process.wait(timeout=5)
        except:
            try:
                log_process.kill()
            except:
                pass
        log_process = None
    if log_file_handle and not log_file_handle.closed:
        log_file_handle.close()
        log_file_handle = None
    return jsonify({"status": "success", "message": "Log collection stopped."})

@app.route('/api/screenshot', methods=['POST'])
def take_screenshot():
    data = request.json or {}
    target_os = data.get('os', 'android')
    session_name = data.get('filename', 'bug_log')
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
                res = subprocess.run([adb_path, "exec-out", "screencap", "-p"], stdout=f, stderr=subprocess.PIPE, timeout=10)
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
    global record_process
    data = request.json or {}
    target_os = data.get('os', 'android')
    if target_os == 'ios':
        return jsonify({"status": "error", "message": "Screen recording not supported on iOS via this tool"}), 400
        
    if record_process and record_process.poll() is None:
        return jsonify({"status": "error", "message": "Recording already in progress"}), 400
        
    try:
        # Enable touch indicators — try both methods for broad Android compatibility
        subprocess.run(
            [adb_path, "shell", "settings", "put", "system", "show_touches", "1"],
            timeout=5, capture_output=True
        )
        # Small pause to let the setting propagate before recording starts
        time.sleep(0.5)
        record_process = subprocess.Popen([adb_path, "shell", "screenrecord", "--bit-rate", "2000000", "/sdcard/bug_record.mp4"])
        
        # Give it a moment to start and check if it failed immediately
        time.sleep(1.0)
        if record_process.poll() is not None:
            record_process = None
            return jsonify({"status": "error", "message": "Failed to start screen recording. Device might be disconnected or screenrecord not supported."}), 400
            
        return jsonify({"status": "success", "message": "Screen recording started (touches visible)"})
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500

@app.route('/api/record/stop', methods=['POST'])
def stop_record():
    global record_process
    data = request.json or {}
    target_os = data.get('os', 'android')
    if target_os == 'ios':
        return jsonify({"status": "error", "message": "Not supported on iOS"}), 400
        
    if not record_process or record_process.poll() is not None:
        return jsonify({"status": "error", "message": "No recording in progress"}), 400
        
    try:
        record_process.terminate()
        record_process.wait(timeout=5)
    except:
        pass
    record_process = None
    
    session_name = data.get('filename', 'bug_log')
    try:
        filepath = get_session_path(session_name, "[video]", ".mp4")
    except ValueError as e:
        return jsonify({"status": "error", "message": str(e)}), 400
    
    try:
        time.sleep(1.5)  # Give device a moment to finalize the mp4
        res = subprocess.run([adb_path, "pull", "/sdcard/bug_record.mp4", filepath], capture_output=True, text=True, timeout=30)
        subprocess.run([adb_path, "shell", "rm", "/sdcard/bug_record.mp4"], timeout=5)
        # Disable touch indicators after stopping
        subprocess.run(
            [adb_path, "shell", "settings", "put", "system", "show_touches", "0"],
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
    data = request.json or {}
    target_os = data.get('os', 'android')
    if target_os == 'ios':
        return jsonify({"status": "error", "message": "Not supported on iOS via this tool"}), 400
        
    session_name = data.get('filename', 'bug_log')
    try:
        filepath = get_session_path(session_name, "[crash]", ".txt")
    except ValueError as e:
        return jsonify({"status": "error", "message": str(e)}), 400
    
    try:
        res = subprocess.run([adb_path, "logcat", "-b", "crash", "-d"], capture_output=True, text=True, timeout=10)
        if res.returncode == 0:
            if not res.stdout.strip():
                return jsonify({"status": "error", "message": "No crash logs found on device."}), 404
            with open(filepath, 'w') as f:
                f.write(res.stdout)
            return jsonify({"status": "success", "message": f"Saved {os.path.basename(filepath)} to collected_data/{session_name}/"})
        else:
            return jsonify({"status": "error", "message": res.stderr or "ADB error"}), 400
    except subprocess.TimeoutExpired:
        return jsonify({"status": "error", "message": "ADB timed out."}), 408
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500

@app.route('/api/health', methods=['GET'])
def health_check():
    target_os = request.args.get('os', 'android')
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
            res = subprocess.run([adb_path, "get-state"], capture_output=True, text=True, timeout=5)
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
    try:
        check_adb_status()
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 400
        
    if 'file' not in request.files:
        return jsonify({"status": "error", "message": "No file part"}), 400
    file = request.files['file']
    if file.filename == '':
        return jsonify({"status": "error", "message": "No selected file"}), 400
    
    filename = werkzeug.utils.secure_filename(file.filename)
    tmp_path = os.path.join(tempfile.gettempdir(), filename)
    file.save(tmp_path)
    
    try:
        subprocess.run([adb_path, "push", tmp_path, f"/sdcard/Download/{filename}"], check=True, capture_output=True)
        return jsonify({"status": "success", "message": f"Pushed {filename} to /sdcard/Download/"})
    except subprocess.CalledProcessError as e:
        return jsonify({"status": "error", "message": f"Push failed: {e.stderr.decode('utf-8', errors='replace')}"}), 500
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500
    finally:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)

@app.route('/api/files/list', methods=['POST'])
def api_files_list():
    try:
        check_adb_status()
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 400
        
    data = request.json or {}
    path = data.get('path', '/sdcard/Download/')
    # I3: Sanitize path to prevent shell injection
    if not _SAFE_PATH_RE.match(path):
        return jsonify({"status": "error", "message": "Invalid path characters"}), 400
    try:
        result = subprocess.run([adb_path, "shell", "ls", "-1p", path], check=True, capture_output=True, text=True)
        files = result.stdout.strip().split('\n')
        files = [f.strip() for f in files if f.strip() and not f.startswith('ls:')]
        
        parsed_files = []
        for f in files:
            is_dir = f.endswith('/')
            name = f[:-1] if is_dir else f
            parsed_files.append({"name": name, "is_dir": is_dir})
            
        return jsonify({"status": "success", "files": parsed_files, "path": path})
    except subprocess.CalledProcessError as e:
        return jsonify({"status": "error", "message": f"List failed: {e.stderr}"}), 500
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500

@app.route('/api/files/pull', methods=['GET'])
def api_files_pull():
    try:
        check_adb_status()
    except Exception as e:
        abort(400, str(e))
        
    path = request.args.get('path')
    if not path:
        abort(400, "Missing path parameter")
    # I3: Sanitize path
    if not _SAFE_PATH_RE.match(path):
        abort(400, "Invalid path characters")
    # I2: Strip trailing slashes to avoid empty filename
    path = path.rstrip('/')
    filename = path.split('/')[-1]
    if not filename:
        abort(400, "Invalid file path")
    tmp_path = os.path.join(tempfile.gettempdir(), filename)
    
    try:
        subprocess.run([adb_path, "pull", path, tmp_path], check=True, capture_output=True)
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
    print("📱 OmniLog Web Server")
    print("=====================================================")
    print(f"  ADB path: {adb_path}")
    print("  Starting server on http://127.0.0.1:8085")
    print("  Press Ctrl+C to quit.")
    print("=====================================================")
    app.run(host='127.0.0.1', port=8085, threaded=True, debug=False)
