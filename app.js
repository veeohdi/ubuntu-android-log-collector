/* ═══════════════════════════════════════════════════
   OmniLog — App Logic
   ═══════════════════════════════════════════════════ */

document.addEventListener('DOMContentLoaded', () => {

    // ── DOM refs ────────────────────────────────────
    const $  = (id) => document.getElementById(id);

    const filenameInput   = $('log-filename');
    const appTitle        = $('app-title');
    const appSubtitle     = $('app-subtitle');
    const prereqContent   = $('prereq-content');
    const cmdClear        = $('cmd-clear');
    const cmdStart        = $('cmd-start');
    const stepClearDesc   = $('step-clear-desc');
    const btnClearText    = $('btn-clear-text');
    const btnClear        = $('btn-clear');
    const btnStart        = $('btn-start');
    const btnStop         = $('btn-stop');
    const btnDownloadSh   = $('btn-download-sh');
    const btnCopyLog      = $('btn-copy-log');
    const btnClearTerm    = $('btn-clear-terminal');
    const stepClear       = $('step-clear');
    const stepStart       = $('step-start');
    const stepStop        = $('step-stop');
    const recordingBar    = $('recording-bar');
    const terminalOutput  = $('terminal-output');
    const searchInput     = $('log-search');
    const searchClear     = $('btn-search-clear');
    const lineCount       = $('line-count');
    const matchCount      = $('match-count');
    const statusDot       = $('status-dot');
    const statusLabel     = $('status-label');
    const btnScreenshot   = $('btn-screenshot');
    const btnRecordStart  = $('btn-record-start');
    const btnRecordStop   = $('btn-record-stop');
    const btnCrash        = $('btn-crash');
    const btnHealthCheck  = $('btn-health-check');
    const advancedBadge   = $('advanced-badge');

    // ── State ────────────────────────────────────────
    let isRecording  = false;
    let logBuffer    = [];
    let eventSource  = null;
    let currentOS    = 'android';
    let searchTerm   = '';
    let scrollTimer  = null;
    let currentDevice = '';

    const deviceSelectGroup = $('device-select-group');
    const deviceSelect      = $('device-select');
    const btnRefreshDevices = $('btn-refresh-devices');

    // ── Utility: escape HTML to prevent XSS ─────────
    function escapeHtml(str) {
        str = String(str ?? '');
        return str
            .replace(/&/g, '&amp;')
            .replace(/</g, '&lt;')
            .replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;')
            .replace(/'/g, '&#39;');
    }

    // ── Utility: clean filename ──────────────────────
    function getCleanFilename() {
        let name = filenameInput.value.trim();
        if (!name) name = 'bug_log';
        // Match server-side sanitisation
        name = name.replace(/[^a-zA-Z0-9_\-]/g, '_').replace(/_+/g, '_').replace(/^_|_$/g, '');
        if (!name) name = 'bug_log';
        if (name.length > 64) name = name.slice(0, 64);
        return name;
    }

    // ── Toast system ─────────────────────────────────
    const toastContainer = $('toast-container');
    const TOAST_ICONS = {
        success: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polyline points="20 6 9 17 4 12"/></svg>',
        error:   '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="10"/><line x1="12" y1="8" x2="12" y2="12"/><line x1="12" y1="16" x2="12.01" y2="16"/></svg>',
        info:    '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="10"/><line x1="12" y1="16" x2="12" y2="12"/><line x1="12" y1="8" x2="12.01" y2="8"/></svg>',
        warn:    '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M10.29 3.86L1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z"/><line x1="12" y1="9" x2="12" y2="13"/><line x1="12" y1="17" x2="12.01" y2="17"/></svg>',
    };

    function showToast(message, type = 'info', duration = 2500) {
        const el = document.createElement('div');
        el.className = `toast ${type}`;
        el.innerHTML = `${TOAST_ICONS[type] || ''}<div class="toast-content">${escapeHtml(message)}</div>`;
        toastContainer.appendChild(el);
        setTimeout(() => {
            el.classList.add('toast-exit');
            setTimeout(() => el.remove(), 320);
        }, duration);
    }

    // ── Status indicator ─────────────────────────────
    function setStatus(state, label) {
        statusDot.className = `status-dot ${state}`;
        statusLabel.textContent = label;
    }

    // ── Step state helpers ───────────────────────────
    function setStepActive(card)   { card.classList.remove('step-disabled', 'step-done'); card.classList.add('step-active'); }
    function setStepDone(card)     { card.classList.remove('step-active', 'step-disabled'); card.classList.add('step-done'); }
    function setStepDisabled(card) { card.classList.remove('step-active', 'step-done'); card.classList.add('step-disabled'); }
    function setStepIdle(card)     { card.classList.remove('step-active', 'step-done', 'step-disabled'); }

    // ── Filename update ──────────────────────────────
    filenameInput.addEventListener('input', () => {
        const name = getCleanFilename();
        document.querySelectorAll('.display-filename').forEach(el => el.textContent = name);
        // Reflect the sanitised name live in cmdStart
        updateCmdStart(name);
    });

    function updateCmdStart(name) {
        if (currentOS === 'ios') {
            cmdStart.innerHTML = `idevicesyslog &gt; <span class="display-filename">${escapeHtml(name)}</span>`;
        } else {
            cmdStart.innerHTML = `adb logcat -v threadtime &gt; <span class="display-filename">${escapeHtml(name)}</span>`;
        }
    }


    // ── OS Toggle ────────────────────────────────────
    document.querySelectorAll('input[name="os-toggle"]').forEach(radio => {
        radio.addEventListener('change', (e) => {
            currentOS = e.target.value;
            document.documentElement.dataset.os = currentOS;
            
            const name = getCleanFilename();

            if (currentOS === 'ios') {
                if (appSubtitle) appSubtitle.textContent = 'iOS Log Mode';
                if (prereqContent) prereqContent.innerHTML = '<strong>Requirement:</strong> Install libimobiledevice for iOS support: <code class="inline-code">sudo apt-get install libimobiledevice-utils</code>';
                if (cmdClear) cmdClear.textContent = 'Not required for iOS';
                if (stepClearDesc) stepClearDesc.textContent = 'iOS streams live logs and does not require manual clearing.';
                if (btnClearText) btnClearText.textContent  = 'Not needed';
                if (btnClear) btnClear.disabled = true;
                if (stepClear) setStepDisabled(stepClear);

                updateCmdStart(name);

                // Hide Android-only tools
                if (btnRecordStart) btnRecordStart.classList.add('hidden');
                if (btnRecordStop) btnRecordStop.classList.add('hidden');
                if (btnCrash) btnCrash.classList.add('hidden');
                if (advancedBadge) advancedBadge.textContent = 'iOS: screenshot only';
                if (deviceSelectGroup) deviceSelectGroup.classList.add('hidden');
            } else {
                if (appSubtitle) appSubtitle.textContent = 'Android Log Mode';
                if (prereqContent) prereqContent.innerHTML = '<strong>Requirement:</strong> ADB is bundled — no install needed. For iOS, run: <code class="inline-code">sudo apt-get install libimobiledevice-utils</code>';
                if (cmdClear) cmdClear.textContent = 'adb logcat -c';
                if (stepClearDesc) stepClearDesc.textContent = 'Wipe previous device logs to ensure a clean capture.';
                if (btnClearText) btnClearText.textContent  = 'Clear Logs';
                if (btnClear) btnClear.disabled = false;
                if (stepClear) setStepIdle(stepClear);

                updateCmdStart(name);

                // Show Android-only tools
                if (btnRecordStart) btnRecordStart.classList.remove('hidden');
                if (btnCrash) btnCrash.classList.remove('hidden');
                if (advancedBadge) advancedBadge.textContent = 'Android Only';
                if (deviceSelectGroup) deviceSelectGroup.classList.remove('hidden');
            }
        });
    });

    // ── Device picker (multi-device support) ─────────
    // Without this, every adb call implicitly targets "the" device and fails
    // with "more than one device/emulator" as soon as a tester has two
    // devices or an emulator connected at once.
    async function refreshDevices() {
        if (!deviceSelect) return;
        try {
            const res = await fetch('/api/devices');
            const data = await res.json();
            const devices = (data.status === 'success' && Array.isArray(data.devices)) ? data.devices : [];

            const previous = currentDevice;
            deviceSelect.innerHTML = '';

            if (devices.length === 0) {
                const opt = document.createElement('option');
                opt.value = '';
                opt.textContent = 'No devices detected';
                deviceSelect.appendChild(opt);
                deviceSelect.disabled = true;
                currentDevice = '';
                return;
            }

            deviceSelect.disabled = false;
            devices.forEach(d => {
                const opt = document.createElement('option');
                opt.value = d.serial;
                opt.textContent = d.model ? `${d.model} (${d.serial})` : d.serial;
                deviceSelect.appendChild(opt);
            });

            // Keep the previous selection if it's still connected, otherwise
            // default to the first device in the list.
            if (previous && devices.some(d => d.serial === previous)) {
                deviceSelect.value = previous;
                currentDevice = previous;
            } else {
                deviceSelect.value = devices[0].serial;
                currentDevice = devices[0].serial;
            }
        } catch (e) {
            // Leave whatever was last shown — a stale list beats wiping the UI on a transient error
        }
    }

    if (deviceSelect) {
        deviceSelect.addEventListener('change', () => { currentDevice = deviceSelect.value; });
    }
    if (btnRefreshDevices) {
        btnRefreshDevices.addEventListener('click', refreshDevices);
    }
    refreshDevices();

    // ── Terminal helpers ─────────────────────────────
    function updateLineCount() {
        const n = terminalOutput.children.length;
        lineCount.textContent = `${n} line${n !== 1 ? 's' : ''}`;
    }

    function highlightText(rawText, term) {
        if (!term) return escapeHtml(rawText);
        const escapedTerm = term.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
        const regex = new RegExp(`(${escapedTerm})`, 'gi');
        const parts = String(rawText).split(regex);
        return parts.map(part => {
            if (part.toLowerCase() === term.toLowerCase()) {
                return `<mark>${escapeHtml(part)}</mark>`;
            }
            return escapeHtml(part);
        }).join('');
    }

    function logToTerminal(message, type = 'sys') {
        const div = document.createElement('div');
        div.className = `log-line`;
        div.setAttribute('data-raw', message);
        
        const innerContent = highlightText(message, searchTerm);
        div.innerHTML = `<span class="${type}">${innerContent}</span>`;
        terminalOutput.appendChild(div);

        // Keep DOM lean: max 800 lines
        while (terminalOutput.children.length > 800) {
            terminalOutput.removeChild(terminalOutput.firstChild);
        }

        updateLineCount();

        // Debounced auto-scroll
        if (!scrollTimer) {
            scrollTimer = requestAnimationFrame(() => {
                terminalOutput.scrollTop = terminalOutput.scrollHeight;
                scrollTimer = null;
            });
        }

        if (type !== 'sys') logBuffer.push(message);
    }

    // ── Log level colorizer (handles Android V/D/I/W/E/F) ──
    function parseLogLine(line) {
        // Android logcat threadtime format: "MM-DD HH:MM:SS PID TID LEVEL TAG: msg"
        const lvlMatch = line.match(/^\d{2}-\d{2}\s+\d{2}:\d{2}:\d{2}\.\d+\s+\d+\s+\d+\s+([VDIWEF])\s/);
        if (lvlMatch) {
            const lvl = lvlMatch[1];
            if (lvl === 'E' || lvl === 'F') return lvl === 'F' ? 'fatal' : 'error';
            if (lvl === 'W') return 'warn';
            if (lvl === 'I') return 'info';
            if (lvl === 'D') return 'debug';
            if (lvl === 'V') return 'verbose';
        }
        // Fallbacks for iOS / generic patterns
        if (line.includes(' E ') || line.toLowerCase().includes('error') || line.toLowerCase().includes('fatal')) return 'error';
        if (line.includes(' W ') || line.toLowerCase().includes('warn')) return 'warn';
        if (line.includes(' D ')) return 'debug';
        return 'info';
    }

    // ── Live search ──────────────────────────────────
    searchInput.addEventListener('input', (e) => {
        searchTerm = e.target.value.trim();
        searchClear.classList.toggle('hidden', !e.target.value);

        let hits = 0;
        for (const div of terminalOutput.children) {
            const typeSpan = div.querySelector('span');
            const raw = div.getAttribute('data-raw') || (typeSpan ? typeSpan.textContent : div.textContent);
            if (!div.hasAttribute('data-raw')) {
                div.setAttribute('data-raw', raw);
            }
            
            if (searchTerm && raw.toLowerCase().includes(searchTerm.toLowerCase())) {
                hits++;
            }
            
            const innerContent = highlightText(raw, searchTerm);
            if (typeSpan) {
                typeSpan.innerHTML = innerContent;
            } else {
                div.innerHTML = innerContent;
            }
        }

        if (searchTerm) {
            matchCount.textContent = `${hits} match${hits !== 1 ? 'es' : ''}`;
            matchCount.classList.remove('hidden');
        } else {
            matchCount.classList.add('hidden');
        }
    });

    searchClear.addEventListener('click', () => {
        searchInput.value = '';
        searchInput.dispatchEvent(new Event('input'));
        searchInput.focus();
    });

    // ── Clear terminal button ────────────────────────
    btnClearTerm.addEventListener('click', () => {
        terminalOutput.innerHTML = '';
        logBuffer = [];
        updateLineCount();
        logToTerminal('Terminal cleared.', 'sys');
    });

    // ── Copy log ─────────────────────────────────────
    btnCopyLog.addEventListener('click', () => {
        if (!logBuffer.length) { showToast('Nothing to copy yet.', 'warn'); return; }
        if (navigator.clipboard && navigator.clipboard.writeText) {
            navigator.clipboard.writeText(logBuffer.join('\n')).then(() => {
                showToast('Logs copied to clipboard!', 'success');
            }).catch(() => {
                showToast('Clipboard access denied by browser.', 'error');
            });
        } else {
            // Fallback for non-secure contexts (plain HTTP over LAN)
            const ta = document.createElement('textarea');
            ta.value = logBuffer.join('\n');
            document.body.appendChild(ta);
            ta.select();
            try { document.execCommand('copy'); showToast('Logs copied!', 'success'); }
            catch { showToast('Copy failed.', 'error'); }
            document.body.removeChild(ta);
        }
    });

    // ── Download .sh script ──────────────────────────
    btnDownloadSh.addEventListener('click', () => {
        const filename = getCleanFilename();
        let script = '';
        if (currentOS === 'ios') {
            script = `#!/usr/bin/env bash
echo "=== OmniLog — iOS ==="
if ! command -v idevicesyslog &>/dev/null; then
    echo "libimobiledevice not installed. Run: sudo apt-get install libimobiledevice-utils"
    exit 1
fi
echo "Recording to ${filename}... Press Ctrl+C when done."
idevicesyslog > "${filename}"
echo "Saved to ${filename}"
`;
        } else {
            script = `#!/usr/bin/env bash
echo "=== OmniLog — Android ==="
if ! command -v adb &>/dev/null; then
    echo "ADB not installed. Run: sudo apt-get install adb"
    exit 1
fi
echo "Clearing old logs..."
adb logcat -c
echo "Recording to ${filename}... Press Ctrl+C when done."
adb logcat -v threadtime > "${filename}"
echo "Saved to ${filename}"
`;
        }
        const blob = new Blob([script], { type: 'text/x-sh' });
        const url  = URL.createObjectURL(blob);
        const a    = document.createElement('a');
        a.href     = url;
        a.download = 'collect_logs.sh';
        a.click();
        URL.revokeObjectURL(url);
        showToast('Shell script downloaded!', 'success');
    });

    // ── Clear logs API ───────────────────────────────
    btnClear.addEventListener('click', async () => {
        if (currentOS === 'ios') return;
        btnClear.disabled = true;
        setStepActive(stepClear);
        logToTerminal('> adb logcat -c', 'sys');

        try {
            const res  = await fetch('/api/clear', { method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify({ os: currentOS, device: currentDevice }) });
            const data = await res.json();

            if (data.status === 'success') {
                setStepDone(stepClear);
                logToTerminal('Device log buffer cleared successfully.', 'success');
                showToast('Old logs cleared — ready to record!', 'success');
            } else {
                setStepIdle(stepClear);
                logToTerminal(`Clear Error: ${data.message}`, 'error');
                showToast(`Clear failed: ${data.message}`, 'error');
            }
        } catch (e) {
            setStepIdle(stepClear);
            logToTerminal(`Server error: ${e.message}`, 'error');
            showToast('Cannot reach server. Is it running?', 'error');
        } finally {
            btnClear.disabled = false;
        }
    });

    // ── Start logging API ────────────────────────────
    btnStart.addEventListener('click', async () => {
        const filename = getCleanFilename();

        btnStart.disabled = true;
        btnClear.disabled = true;
        btnStop.disabled  = false;
        setStepActive(stepStart);
        setStepDisabled(stepClear);

        const appFilterEl = document.getElementById('app-filter');
        const appFilter = appFilterEl ? appFilterEl.value.trim() : '';

        if (currentOS === 'ios') {
            logToTerminal(`> idevicesyslog > ${filename}`, 'sys');
        } else {
            const filterText = appFilter ? ` | filter: ${appFilter}` : '';
            logToTerminal(`> adb logcat -v threadtime${filterText} > ${filename}`, 'sys');
        }

        try {
            const res  = await fetch('/api/start', { 
                method: 'POST', 
                headers: {'Content-Type':'application/json'}, 
                body: JSON.stringify({ filename, os: currentOS, app_filter: appFilter, device: currentDevice }) 
            });
            const data = await res.json();

            if (data.status === 'success') {
                isRecording = true;
                setStepDone(stepStart);
                setStepActive(stepStop);
                recordingBar.classList.remove('hidden');
                setStatus('recording', 'Recording');

                showToast('Recording started — reproduce your bug now!', 'info', 5000);

                // Clear log buffer for fresh session
                logBuffer = [];

                // Start SSE stream
                if (eventSource) eventSource.close();
                eventSource = new EventSource('/api/stream');
                eventSource.onmessage = (event) => {
                    if (event.data && !event.data.startsWith('[SYS]')) {
                        logToTerminal(event.data, parseLogLine(event.data));
                    } else if (event.data && event.data.startsWith('[SYS]')) {
                        logToTerminal(event.data.slice(6), 'sys');
                    }
                };
                eventSource.onerror = () => {
                    // SSE connection drop — close to prevent infinite reconnect
                    if (eventSource) { eventSource.close(); eventSource = null; }
                    if (isRecording) {
                        logToTerminal('[Stream disconnected]', 'sys');
                    }
                };
            } else {
                logToTerminal(`Start Error: ${data.message}`, 'error');
                showToast(`Failed to start: ${data.message}`, 'error');
                resetUI();
            }
        } catch (e) {
            logToTerminal(`Server error: ${e.message}`, 'error');
            showToast('Cannot reach server. Is it running?', 'error');
            resetUI();
        }
    });

    // ── Stop logging ─────────────────────────────────
    async function stopLogging(forceUIReset = false) {
        if (!isRecording && !forceUIReset) return;

        const filename = getCleanFilename();
        isRecording = false;

        if (eventSource) { eventSource.close(); eventSource = null; }

        logToTerminal('^C', 'sys');

        if (!forceUIReset) {
            try {
                await fetch('/api/stop', { method: 'POST', headers: {'Content-Type':'application/json'}, body: '{}' });
                setStepDone(stepStop);
                setStatus('success', 'Saved');
                logToTerminal(`Log saved to collected_data/${filename}`, 'success');
                showToast(`Saved to collected_data/${filename}`, 'success', 5000);

                // Auto-reset status after a few seconds
                setTimeout(() => setStatus('idle', 'Idle'), 4000);
            } catch (e) {
                logToTerminal(`Error stopping: ${e.message}`, 'error');
                showToast(`Stop failed: ${e.message}`, 'error');
            }
        }
        resetUI();
    }

    function resetUI() {
        btnStart.disabled = false;
        btnStop.disabled  = true;
        if (currentOS !== 'ios') btnClear.disabled = false;
        recordingBar.classList.add('hidden');
        setStepIdle(stepStart);
        setStepIdle(stepStop);
        if (currentOS !== 'ios') setStepIdle(stepClear);
        setStatus('idle', 'Idle');
    }

    btnStop.addEventListener('click', () => stopLogging());

    // Ctrl+C shortcut
    document.addEventListener('keydown', (e) => {
        if (e.ctrlKey && (e.key === 'c' || e.key === 'C') && isRecording) {
            // Only intercept if user isn't trying to copy selected text
            if (!window.getSelection().toString()) {
                e.preventDefault();
                stopLogging();
            }
        }
    });

    // Escape key closes any open modal
    document.addEventListener('keydown', (e) => {
        if (e.key === 'Escape') {
            document.querySelectorAll('.modal-overlay:not(.hidden)').forEach(m => m.classList.add('hidden'));
        }
    });

    // ── Advanced: Screenshot ─────────────────────────
    btnScreenshot.addEventListener('click', async () => {
        btnScreenshot.disabled = true;
        logToTerminal(`> ${currentOS === 'ios' ? 'idevicescreenshot' : 'adb exec-out screencap -p'} screenshot.png`, 'sys');
        try {
            const filename = getCleanFilename();
            const res  = await fetch('/api/screenshot', { method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify({ filename, os: currentOS, device: currentDevice }) });
            const data = await res.json();
            if (data.status === 'success') {
                logToTerminal(data.message, 'success');
                showToast(data.message, 'success');
            } else {
                logToTerminal(`Screenshot Error: ${data.message}`, 'error');
                showToast(`Screenshot failed: ${data.message}`, 'error');
            }
        } catch(e) {
            logToTerminal(`Error: ${e.message}`, 'error');
            showToast('Server error during screenshot.', 'error');
        } finally {
            btnScreenshot.disabled = false;
        }
    });

    // ── Advanced: Screen Record ──────────────────────
    let recordTimerInterval = null;
    let recordStartTime = 0;
    const recordTimerDesc = $('record-timer-desc');

    function updateRecordTimer() {
        if (!recordTimerDesc) return;
        const elapsed = Math.floor((Date.now() - recordStartTime) / 1000);
        const m = String(Math.floor(elapsed / 60)).padStart(2, '0');
        const s = String(elapsed % 60).padStart(2, '0');
        if (elapsed >= 180) {
            recordTimerDesc.textContent = `${m}:${s} (3m max limit reached)`;
        } else {
            recordTimerDesc.textContent = `${m}:${s} - Tap to stop`;
        }
    }

    function clearRecordTimer() {
        if (recordTimerInterval) clearInterval(recordTimerInterval);
        recordTimerInterval = null;
        if (recordTimerDesc) recordTimerDesc.textContent = 'Save video to collected_data';
    }
    btnRecordStart.addEventListener('click', async () => {
        btnRecordStart.disabled = true;
        logToTerminal('> adb shell screenrecord /sdcard/bug_record.mp4', 'sys');
        try {
            const filename = getCleanFilename();
            const res  = await fetch('/api/record/start', { method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify({ filename, os: currentOS, device: currentDevice }) });
            const data = await res.json();
            if (data.status === 'success') {
                logToTerminal('Screen recording started on device.', 'sys');
                showToast('Screen recording — tap Stop when done.', 'info');
                
                recordStartTime = Date.now();
                updateRecordTimer();
                recordTimerInterval = setInterval(updateRecordTimer, 1000);
                
                btnRecordStart.classList.add('hidden');
                btnRecordStop.classList.remove('hidden');
                btnRecordStop.disabled = false;
            } else {
                logToTerminal(`Record Error: ${data.message}`, 'error');
                showToast(`Record failed: ${data.message}`, 'error');
                btnRecordStart.disabled = false;
            }
        } catch(e) {
            logToTerminal(`Error: ${e.message}`, 'error');
            showToast('Server error starting recording.', 'error');
            btnRecordStart.disabled = false;
        }
    });

    btnRecordStop.addEventListener('click', async () => {
        btnRecordStop.disabled = true;
        logToTerminal('Stopping screen record and pulling video...', 'sys');
        try {
            const filename = getCleanFilename();
            const res  = await fetch('/api/record/stop', { method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify({ filename, os: currentOS, device: currentDevice }) });
            const data = await res.json();
            if (data.status === 'success') {
                logToTerminal(data.message, 'success');
                showToast(data.message, 'success');
            } else {
                logToTerminal(`Record Stop Error: ${data.message}`, 'error');
                showToast(`Stop failed: ${data.message}`, 'error');
            }
        } catch(e) {
            logToTerminal(`Error: ${e.message}`, 'error');
            showToast('Server error stopping recording.', 'error');
        } finally {
            clearRecordTimer();
            btnRecordStop.classList.add('hidden');
            btnRecordStart.classList.remove('hidden');
            btnRecordStart.disabled = false;
        }
    });

    // ── System Health Check ─────────────────────────
    if (btnHealthCheck) {
        btnHealthCheck.addEventListener('click', async () => {
            btnHealthCheck.disabled = true;
            logToTerminal('Running System Health Check...', 'sys');
            try {
                const res = await fetch(`/api/health?os=${currentOS}&device=${encodeURIComponent(currentDevice)}`);
                const data = await res.json();
                if (data.connected) {
                    logToTerminal(`Health Check Pass: ${data.message}`, 'success');
                    showToast(data.message, 'success');
                } else {
                    logToTerminal(`Health Check Fail: ${data.message}`, 'error');
                    showToast(data.message, 'error');
                }
            } catch(e) {
                logToTerminal(`Health Check Error: ${e.message}`, 'error');
                showToast('Server error during health check.', 'error');
            } finally {
                btnHealthCheck.disabled = false;
            }
        });
    }

    // ── Advanced: Crash log ──────────────────────────
    btnCrash.addEventListener('click', async () => {
        btnCrash.disabled = true;
        logToTerminal('> adb logcat -b crash -d', 'sys');
        try {
            const filename = getCleanFilename();
            const res  = await fetch('/api/crash', { method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify({ filename, os: currentOS, device: currentDevice }) });
            const data = await res.json();
            if (data.status === 'success') {
                logToTerminal(data.message, 'success');
                showToast(data.message, 'success');
            } else {
                logToTerminal(`Crash Error: ${data.message}`, 'error');
                showToast(`Crash dump failed: ${data.message}`, 'error');
            }
        } catch(e) {
            logToTerminal(`Error: ${e.message}`, 'error');
            showToast('Server error.', 'error');
        } finally {
            btnCrash.disabled = false;
        }
    });

    // ── Advanced: Wireless Connect Modal ─────────────
    const btnWireless = document.getElementById('btn-wireless');
    const modalWireless = document.getElementById('wireless-modal');
    const btnWirelessClose = document.getElementById('btn-wireless-close');
    
    // Tabs and Sections
    const tabConnect = document.getElementById('tab-wireless-connect');
    const tabPair = document.getElementById('tab-wireless-pair');
    const tabUsb = document.getElementById('tab-wireless-usb');
    const secConnect = document.getElementById('wireless-connect-section');
    const secPair = document.getElementById('wireless-pair-section');
    const secUsb = document.getElementById('wireless-usb-section');

    // Inputs & Buttons
    const inputWirelessIp = document.getElementById('wireless-ip');
    const btnWirelessConnect = document.getElementById('btn-wireless-connect');
    const btnWirelessDisconnect = document.getElementById('btn-wireless-disconnect');
    
    const inputPairIp = document.getElementById('pair-ip');
    const inputPairCode = document.getElementById('pair-code');
    const btnPairSubmit = document.getElementById('btn-wireless-pair-submit');
    const btnTcpip = document.getElementById('btn-wireless-tcpip');

    if (btnWireless && modalWireless) {
        // Tab logic
        const switchTab = (activeTab, activeSec) => {
            [tabConnect, tabPair, tabUsb].forEach(t => {
                t.classList.remove('btn-primary');
                t.classList.add('btn-outline');
            });
            activeTab.classList.remove('btn-outline');
            activeTab.classList.add('btn-primary');
            
            [secConnect, secPair, secUsb].forEach(s => s.classList.add('hidden'));
            activeSec.classList.remove('hidden');
        };

        tabConnect.addEventListener('click', () => switchTab(tabConnect, secConnect));
        tabPair.addEventListener('click', () => switchTab(tabPair, secPair));
        tabUsb.addEventListener('click', () => switchTab(tabUsb, secUsb));

        // Open/Close
        btnWireless.addEventListener('click', () => {
            modalWireless.classList.remove('hidden');
            switchTab(tabConnect, secConnect); // default tab
            inputWirelessIp.focus();
        });

        const closeWirelessModal = () => {
            modalWireless.classList.add('hidden');
        };
        if (btnWirelessClose) btnWirelessClose.addEventListener('click', closeWirelessModal);

        // Connect logic
        btnWirelessConnect.addEventListener('click', async () => {
            const ip = inputWirelessIp.value.trim();
            if (!ip || ip === '192.168.') {
                showToast('Please enter a valid IP address', 'warn');
                return;
            }
            closeWirelessModal();
            btnWireless.disabled = true;
            logToTerminal(`> adb connect ${ip}`, 'sys');
            try {
                const res  = await fetch('/api/connect_wireless', { method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify({ ip }) });
                const data = await res.json();
                if (data.status === 'success') {
                    logToTerminal(data.message, 'success');
                    showToast(data.message, 'success');
                } else {
                    logToTerminal(`Connect Error: ${data.message}`, 'error');
                    showToast(`Connection failed: ${data.message}`, 'error');
                }
            } catch(e) {
                logToTerminal(`Error: ${e.message}`, 'error');
                showToast('Server error.', 'error');
            } finally {
                btnWireless.disabled = false;
            }
        });

        if (btnWirelessDisconnect) {
            btnWirelessDisconnect.addEventListener('click', async () => {
                closeWirelessModal();
                btnWireless.disabled = true;
                logToTerminal(`> adb disconnect`, 'sys');
                try {
                    const res  = await fetch('/api/disconnect_wireless', { method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify({}) });
                    const data = await res.json();
                    if (data.status === 'success') {
                        logToTerminal(data.message, 'success');
                        showToast('Disconnected all wireless devices', 'success');
                    } else {
                        logToTerminal(`Disconnect Error: ${data.message}`, 'error');
                        showToast(`Disconnect failed: ${data.message}`, 'error');
                    }
                } catch(e) {
                    logToTerminal(`Error: ${e.message}`, 'error');
                    showToast('Server error.', 'error');
                } finally {
                    btnWireless.disabled = false;
                }
            });
        }

        // Pair Logic
        if (btnPairSubmit) {
            btnPairSubmit.addEventListener('click', async () => {
                const ip = inputPairIp.value.trim();
                const code = inputPairCode.value.trim();
                if (!ip || !code) {
                    showToast('IP/Port and Pairing Code are required', 'warn');
                    return;
                }
                
                btnPairSubmit.disabled = true;
                logToTerminal(`> adb pair ${ip} ******`, 'sys');
                try {
                    const res = await fetch('/api/wireless/pair', { method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify({ ip, code }) });
                    const data = await res.json();
                    if (data.status === 'success') {
                        logToTerminal(data.message, 'success');
                        showToast(data.message, 'success');
                        inputWirelessIp.value = ip.split(':')[0]; // Autofill IP for connect tab
                        switchTab(tabConnect, secConnect); // jump back to connect
                    } else {
                        logToTerminal(`Pair Error: ${data.message}`, 'error');
                        showToast(`Pairing failed: ${data.message}`, 'error');
                    }
                } catch (e) {
                    logToTerminal(`Error: ${e.message}`, 'error');
                    showToast('Server error.', 'error');
                } finally {
                    btnPairSubmit.disabled = false;
                }
            });
        }

        // TCP Logic
        if (btnTcpip) {
            btnTcpip.addEventListener('click', async () => {
                btnTcpip.disabled = true;
                logToTerminal(`> adb tcpip 5555`, 'sys');
                try {
                    const res = await fetch('/api/wireless/tcpip', { 
                        method: 'POST',
                        headers: {'Content-Type': 'application/json'},
                        body: JSON.stringify({ device: currentDevice })
                    });
                    const data = await res.json();
                    if (data.status === 'success') {
                        logToTerminal(data.message, 'success');
                        showToast(data.message, 'success');
                        switchTab(tabConnect, secConnect);
                    } else {
                        logToTerminal(`TCP Mode Error: ${data.message}`, 'error');
                        showToast(`TCP failed: ${data.message}`, 'error');
                    }
                } catch (e) {
                    logToTerminal(`Error: ${e.message}`, 'error');
                    showToast('Server error.', 'error');
                } finally {
                    btnTcpip.disabled = false;
                }
            });
        }
    }



    // ── File Transfer ────────────────────────────────
    const btnFileTransfer = $('btn-file-transfer');
    const modalFileTransfer = $('file-transfer-modal');
    const btnFileTransferClose = $('btn-file-transfer-close');
    const tabPush = $('tab-push');
    const tabPull = $('tab-pull');
    const sectionPush = $('file-push-section');
    const sectionPull = $('file-pull-section');
    const fileDropZone = $('file-drop-zone');
    const fileInput = $('file-input');
    const btnPullList = $('btn-pull-list');
    const pullPath = $('pull-path');
    const fileListContainer = $('file-list-container');
    const btnPullUp = $('btn-pull-up');
    const btnPullHome = $('btn-pull-home');
    const pullBreadcrumbs = $('pull-breadcrumbs');

    if(btnFileTransfer) {
        btnFileTransfer.addEventListener('click', () => {
            modalFileTransfer.classList.remove('hidden');
        });
    }

    if(btnFileTransferClose) {
        btnFileTransferClose.addEventListener('click', () => {
            modalFileTransfer.classList.add('hidden');
        });
    }

    if(tabPush && tabPull) {
        tabPush.addEventListener('click', () => {
            tabPush.classList.replace('btn-outline', 'btn-primary');
            tabPull.classList.replace('btn-primary', 'btn-outline');
            sectionPush.classList.remove('hidden');
            sectionPull.classList.add('hidden');
        });
        tabPull.addEventListener('click', () => {
            tabPull.classList.replace('btn-outline', 'btn-primary');
            tabPush.classList.replace('btn-primary', 'btn-outline');
            sectionPull.classList.remove('hidden');
            sectionPush.classList.add('hidden');
            loadFileList();
        });
    }

    // Drag and Drop Logic
    if(fileDropZone) {
        ['dragenter', 'dragover', 'dragleave', 'drop'].forEach(eventName => {
            fileDropZone.addEventListener(eventName, preventDefaults, false);
        });
        function preventDefaults (e) { e.preventDefault(); e.stopPropagation(); }

        ['dragenter', 'dragover'].forEach(eventName => {
            fileDropZone.addEventListener(eventName, () => fileDropZone.classList.add('dragover'), false);
        });
        ['dragleave', 'drop'].forEach(eventName => {
            fileDropZone.addEventListener(eventName, () => fileDropZone.classList.remove('dragover'), false);
        });

        fileDropZone.addEventListener('drop', (e) => {
            let dt = e.dataTransfer;
            let files = dt.files;
            handleFiles(files);
        });

        fileDropZone.addEventListener('click', () => {
            fileInput.click();
        });
        fileInput.addEventListener('change', function() {
            handleFiles(this.files);
        });
    }

    async function handleFiles(files) {
        if(files.length === 0) return;
        const file = files[0];
        
        const formData = new FormData();
        formData.append('file', file);
        formData.append('device', currentDevice);
        
        logToTerminal(`Uploading ${file.name} to device...`, 'sys');
        fileDropZone.querySelector('p').textContent = `Uploading ${file.name}...`;
        
        try {
            const res = await fetch('/api/files/push', {
                method: 'POST',
                body: formData
            });
            const data = await res.json();
            if(data.status === 'success') {
                showToast(data.message, 'success');
                logToTerminal(data.message, 'success');
            } else {
                showToast(`Push failed: ${data.message}`, 'error');
                logToTerminal(`Push failed: ${data.message}`, 'error');
            }
        } catch(e) {
            showToast('Server error uploading file', 'error');
            logToTerminal(`Error: ${e.message}`, 'error');
        } finally {
            fileDropZone.querySelector('p').textContent = 'Drop file here or click to upload';
            fileInput.value = '';
        }
    }

    // Pull Logic
    if(btnPullList) {
        btnPullList.addEventListener('click', loadFileList);
        pullPath.addEventListener('keypress', (e) => {
            if(e.key === 'Enter') loadFileList();
        });
    }

    if(btnPullUp) {
        btnPullUp.addEventListener('click', () => {
            const current = pullPath.value.trim();
            const parent = getParentDirectory(current);
            pullPath.value = parent;
            loadFileList();
        });
    }

    if(btnPullHome) {
        btnPullHome.addEventListener('click', () => {
            pullPath.value = '/sdcard/Download/';
            loadFileList();
        });
    }

    function getParentDirectory(path) {
        let trimmed = path.trim().replace(/\/+$/, '');
        if (!trimmed || trimmed === '/' || trimmed === '.') {
            return '/';
        }
        let parts = trimmed.split('/');
        parts.pop();
        let parent = parts.join('/');
        if (!parent) parent = '/';
        if (!parent.endsWith('/')) parent += '/';
        return parent;
    }

    async function loadFileList() {
        const path = pullPath.value.trim();
        fileListContainer.innerHTML = '<div style="padding: 1rem; text-align: center; color: var(--text-muted);">Loading...</div>';
        try {
            const res = await fetch('/api/files/list', {
                method: 'POST',
                headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({ path, device: currentDevice })
            });
            const data = await res.json();
            
            if(data.status === 'success') {
                if (pullBreadcrumbs) {
                    pullBreadcrumbs.textContent = data.path;
                }
                if (btnPullUp) {
                    btnPullUp.disabled = (data.path === '/' || data.path === '');
                }
                renderFileList(data.files, data.path);
            } else {
                fileListContainer.innerHTML = `<div style="padding: 1rem; color: var(--color-danger);">${escapeHtml(data.message)}</div>`;
            }
        } catch(e) {
            fileListContainer.innerHTML = `<div style="padding: 1rem; color: var(--color-danger);">Error: ${escapeHtml(e.message)}</div>`;
        }
    }

    function renderFileList(files, currentPath) {
        fileListContainer.innerHTML = '';
        if(files.length === 0) {
            fileListContainer.innerHTML = '<div style="padding: 1rem; text-align: center; color: var(--text-muted);">Empty folder</div>';
            return;
        }
        
        // Sort: folders first
        files.sort((a, b) => {
            if(a.is_dir && !b.is_dir) return -1;
            if(!a.is_dir && b.is_dir) return 1;
            return a.name.localeCompare(b.name);
        });

        files.forEach(f => {
            const div = document.createElement('div');
            div.className = 'file-item';
            
            const icon = f.is_dir ? 
                `<svg class="file-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2z"></path></svg>` : 
                `<svg class="file-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M13 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V9z"></path><polyline points="13 2 13 9 20 9"></polyline></svg>`;
            
            div.innerHTML = `${icon} <span style="flex:1; overflow:hidden; text-overflow:ellipsis; white-space:nowrap;">${escapeHtml(f.name)}</span>`;
            
            div.addEventListener('click', () => {
                let newPath = currentPath.endsWith('/') ? currentPath + f.name : currentPath + '/' + f.name;
                if(f.is_dir) {
                    pullPath.value = newPath + '/';
                    loadFileList();
                } else {
                    // Download file
                    logToTerminal(`Pulling ${newPath}...`, 'sys');
                    showToast(`Pulling ${f.name}...`, 'info');
                    window.location.href = `/api/files/pull?path=${encodeURIComponent(newPath)}&device=${encodeURIComponent(currentDevice)}`;
                }
            });
            fileListContainer.appendChild(div);
        });
    }

    // ── Advanced: Memory Monitor (dumpsys meminfo) ───
    const btnMeminfo = $('btn-meminfo');
    const modalMeminfo = $('meminfo-modal');
    const btnMeminfoClose = $('btn-meminfo-close');
    const inputMeminfoPackage = $('meminfo-package');
    const btnMeminfoSnapshot = $('btn-meminfo-snapshot');
    const btnMeminfoPollToggle = $('btn-meminfo-poll-toggle');
    const btnMeminfoClear = $('btn-meminfo-clear');
    const meminfoOutput = $('meminfo-output');
    const meminfoStatusText = $('meminfo-status-text');

    let meminfoPollInterval = null;

    if (btnMeminfo && modalMeminfo) {
        btnMeminfo.addEventListener('click', () => {
            if (currentOS === 'ios') {
                showToast('Memory Monitor is only supported for Android devices.', 'warn');
                return;
            }
            // Prefill with target app filter if specified
            const appFilterEl = $('app-filter');
            if (appFilterEl && appFilterEl.value.trim() && !inputMeminfoPackage.value.trim()) {
                inputMeminfoPackage.value = appFilterEl.value.trim();
            }
            modalMeminfo.classList.remove('hidden');
            inputMeminfoPackage.focus();
        });

        const closeMeminfoModal = () => {
            modalMeminfo.classList.add('hidden');
            stopMeminfoPolling();
        };

        if (btnMeminfoClose) btnMeminfoClose.addEventListener('click', closeMeminfoModal);

        async function fetchMeminfo(saveToFile = true) {
            const pkg = inputMeminfoPackage.value.trim();
            const filename = getCleanFilename();
            const cmdText = pkg ? `> adb shell dumpsys meminfo ${pkg}` : `> adb shell dumpsys meminfo`;
            
            meminfoStatusText.textContent = `Fetching meminfo${pkg ? ` for ${pkg}` : ''}...`;

            try {
                const res = await fetch('/api/meminfo', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({
                        package: pkg,
                        filename: filename,
                        device: currentDevice,
                        os: currentOS,
                        save: saveToFile
                    })
                });

                let data = null;
                const contentType = res.headers.get('content-type') || '';
                if (contentType.includes('application/json')) {
                    data = await res.json();
                } else {
                    const rawText = await res.text();
                    data = {
                        status: 'error',
                        message: res.status === 404
                            ? 'The server does not have the new /api/meminfo endpoint active. Please restart the OmniLog server.'
                            : `Server returned HTTP ${res.status}: ${rawText.slice(0, 100)}`
                    };
                }

                if (data.status === 'success') {
                    const timeStr = new Date().toLocaleTimeString();
                    meminfoOutput.textContent = `=== [${timeStr}] meminfo (${data.package}) ===\n\n${data.meminfo}`;
                    meminfoStatusText.textContent = `[${timeStr}] ${data.message}`;
                    logToTerminal(`${cmdText} -> ${data.message}`, 'success');
                    if (saveToFile) {
                        showToast(`Meminfo snapshot saved!`, 'success');
                    }
                } else {
                    meminfoStatusText.textContent = `Error: ${data.message}`;
                    meminfoOutput.textContent = `[Error] ${data.message}`;
                    logToTerminal(`Meminfo Error: ${data.message}`, 'error');
                    showToast(`Meminfo failed: ${data.message}`, 'error');
                }
            } catch (e) {
                meminfoStatusText.textContent = `Server error: ${e.message}`;
                meminfoOutput.textContent = `[Server Error] ${e.message}`;
                logToTerminal(`Meminfo Error: ${e.message}`, 'error');
                showToast('Server error running meminfo.', 'error');
            }
        }

        btnMeminfoSnapshot.addEventListener('click', () => {
            fetchMeminfo(true);
        });

        function stopMeminfoPolling() {
            if (meminfoPollInterval) {
                clearInterval(meminfoPollInterval);
                meminfoPollInterval = null;
            }
            btnMeminfoPollToggle.textContent = 'Start Polling (5s)';
            btnMeminfoPollToggle.classList.remove('btn-primary');
            btnMeminfoPollToggle.classList.add('btn-outline');
        }

        btnMeminfoPollToggle.addEventListener('click', () => {
            if (meminfoPollInterval) {
                stopMeminfoPolling();
                meminfoStatusText.textContent = 'Live polling stopped.';
            } else {
                fetchMeminfo(false); // Immediate first fetch
                meminfoPollInterval = setInterval(() => {
                    fetchMeminfo(false);
                }, 5000);
                btnMeminfoPollToggle.textContent = 'Stop Polling';
                btnMeminfoPollToggle.classList.remove('btn-outline');
                btnMeminfoPollToggle.classList.add('btn-primary');
                meminfoStatusText.textContent = 'Live polling active (every 5s)...';
            }
        });

        btnMeminfoClear.addEventListener('click', () => {
            meminfoOutput.textContent = 'Output cleared.';
            meminfoStatusText.textContent = 'Ready.';
        });
    }

    // ── Heartbeat & Auto-Shutdown on Window Close ────
    function sendHeartbeat() {
        fetch('/api/heartbeat').catch(() => {});
    }

    // Immediate ping on load
    sendHeartbeat();

    // Ping every 2.5 seconds to keep server alive while tab is open.
    // Note: this alone isn't reliable proof-of-life for a backgrounded tab —
    // browsers throttle repeating timers when hidden (Chrome can drop this to
    // ~once/minute after ~5 minutes hidden). The server tolerates that with a
    // generous DISCONNECT_TIMEOUT_SECONDS; a real tab close is instead reported
    // immediately below via pagehide, independent of this interval.
    setInterval(sendHeartbeat, 2500);

    // visibilitychange is an event, not a timer, so it isn't subject to the
    // background throttling above — fire an immediate heartbeat the moment
    // the tab becomes visible again after being backgrounded.
    document.addEventListener('visibilitychange', () => {
        if (document.visibilityState === 'visible') {
            sendHeartbeat();
        }
    });

    // Notify server when tab is closing
    window.addEventListener('pagehide', () => {
        if (navigator.sendBeacon) {
            navigator.sendBeacon('/api/tab_closed', '{}');
        } else {
            fetch('/api/tab_closed', { method: 'POST', keepalive: true }).catch(() => {});
        }
    });

}); // end DOMContentLoaded
