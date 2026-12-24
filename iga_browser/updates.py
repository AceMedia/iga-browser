"""Check official IGA releases without blocking the desktop UI."""
import base64
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import Request, urlopen

from . import dialogs, restart as app_restart

RELEASES = "https://github.com/AceMedia/iga-browser/releases"
FEED = "https://api.github.com/repos/AceMedia/iga-browser/releases?per_page=10"
WINDOWS_FEED = "https://iga.acemedia.ninja/updates.json"
TAG = re.compile(r"v(\d+)\.(\d+)\.(\d+)(?:-preview\.(\d+))?")
CURRENT = "v0.1.0-preview.52"
CHANGELOG = "https://iga.acemedia.ninja/changelog/"
WINDOWS_SETUP = "IGA-Setup-windows-x64.exe"
MAX_SETUP_BYTES = 500 * 1024 * 1024


def version(tag):
    match = TAG.fullmatch(tag) if isinstance(tag, str) else None
    if match is None:
        return None
    major, minor, patch, preview = match.groups()
    return int(major), int(minor), int(patch), preview is None, int(preview or 0)


def latest(entries, current=CURRENT, windows=False, *, allow_repair=False):
    baseline = version(current)
    releases = []
    for entry in entries:
        tag = entry.get("tag_name", "")
        key = version(tag)
        if (not entry.get("draft") and key is not None
                and (key > baseline or windows and allow_repair and key == baseline)):
            setup = windows_asset(entry) if windows else None
            if not windows or setup:
                releases.append((key, tag, setup))
    return max(releases, key=lambda release: release[0])[1:] if releases else None


def windows_asset(entry, *, name=WINDOWS_SETUP):
    tag = entry["tag_name"]
    url = f"{RELEASES}/download/{tag}/{name}"
    for asset in entry.get("assets", ()):
        if asset.get("name") != name or asset.get("browser_download_url") != url:
            continue
        digest = asset.get("digest") or ""
        size = asset.get("size")
        if re.fullmatch(r"sha256:[a-f0-9]{64}", digest) and type(size) is int and 2 <= size <= MAX_SETUP_BYTES:
            return url, digest.removeprefix("sha256:"), size
    return None


def download_setup(asset, folder=None, progress=None, *, name=WINDOWS_SETUP):
    url, digest, size = asset
    directory = Path(tempfile.mkdtemp(prefix="iga-update-", dir=folder))
    installer = directory / name
    hasher = hashlib.sha256()
    total = 0
    try:
        if progress is not None:
            progress(0, size)
        with urlopen(url, timeout=30) as response, installer.open("xb") as output:
            for block in iter(lambda: response.read(256 * 1024), b""):
                total += len(block)
                if total > size:
                    raise ValueError("The installer exceeded the release size.")
                hasher.update(block)
                output.write(block)
                if progress is not None:
                    progress(total, size)
        if total != size or hasher.hexdigest() != digest:
            raise ValueError("The installer did not match the release digest.")
        with installer.open("rb") as output:
            if output.read(2) != b"MZ":
                raise ValueError("The installer is not a Windows executable.")
        return installer
    except BaseException:
        shutil.rmtree(directory, ignore_errors=True)
        raise


def read_feed(url):
    request = Request(url, headers={"Accept": "application/json", "User-Agent": "Ace-IGA-update-check",
                                    "Cache-Control": "no-cache"})
    with urlopen(request, timeout=10) as response:
        data = response.read(2_000_001)
    if len(data) > 2_000_000:
        raise ValueError("The release list exceeded the response limit.")
    entries = json.loads(data)
    if not isinstance(entries, list) or any(not isinstance(entry, dict) for entry in entries):
        raise ValueError("The update feed must be a list of releases.")
    return entries


def check(current=CURRENT, windows=False, verify_if_current=False, allow_repair=False):
    if windows:
        try:
            offered = latest(read_feed(WINDOWS_FEED), current, windows=True, allow_repair=allow_repair)
            if offered is not None or not verify_if_current:
                return offered
        except (OSError, ValueError):
            pass
    return latest(read_feed(FEED), current, windows, allow_repair=allow_repair)


def stage_update(folder, tag, asset, progress=None):
    installer = download_setup(asset, folder, progress)
    try:
        _, digest, size = asset
        manifest = installer.parent / "pending.json"
        manifest.write_text(json.dumps({"tag": tag, "digest": digest, "size": size}), encoding="utf-8")
        installer.replace(folder / WINDOWS_SETUP)
        manifest.replace(folder / "pending-update.json")
    finally:
        shutil.rmtree(installer.parent, ignore_errors=True)


def windows_install_needs_repair():
    """Compare the installed runtime with the registry entry written when Setup completes."""
    import winreg

    uninstall_key = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\AceMedia.IGABrowser_is1"
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, uninstall_key) as key:
            registered, _ = winreg.QueryValueEx(key, "DisplayVersion")
            location, _ = winreg.QueryValueEx(key, "InstallLocation")
        install_dir = Path(sys.executable).resolve().parent.parent
        if not isinstance(registered, str) or not isinstance(location, str) or not location:
            return False
        installed = version("v" + registered)
        return Path(location).resolve() == install_dir and installed is not None and installed < version(CURRENT)
    except (OSError, ValueError):
        return False


def pending_update(folder, *, allow_repair=False):
    try:
        data = json.loads((folder / "pending-update.json").read_text(encoding="utf-8"))
        tag, digest, size = data["tag"], data["digest"], data["size"]
        target = version(tag)
        current = version(CURRENT)
        if (target is not None and (target > current or allow_repair and target == current)
                and re.fullmatch(r"[a-f0-9]{64}", digest)
                and type(size) is int and 2 <= size <= MAX_SETUP_BYTES
                and (folder / WINDOWS_SETUP).stat().st_size == size):
            return tag, digest, size
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return None


def update_in_progress(folder):
    try:
        return time.time() - (folder / "applying-update").stat().st_mtime < 30 * 60
    except FileNotFoundError:
        return False


def start_install(folder, candidate, relaunch, *, open_extensions=False):
    """Start a helper outside the installed runtime, so setup can replace it after IGA exits."""
    tag, digest, size = candidate
    launcher = Path(sys.executable).resolve().parent.parent / "IGA.exe"
    installer = folder / WINDOWS_SETUP
    marker = folder / "applying-update"
    report = folder / "update-result.json"

    def quote(value):
        return "'" + str(value).replace("'", "''") + "'"

    # Pass the script as UTF-16LE, avoiding command-line quoting through cmd.exe.
    script = f"""
$ErrorActionPreference = 'Stop'
$installer = {quote(installer)}
$launcher = {quote(launcher)}
$report = {quote(report)}
$ok = $false
$discard = $false
$detail = ""
try {{
    $browser = Get-Process -Id {os.getpid()} -ErrorAction SilentlyContinue
    if ($browser) {{
        try {{ $browser | Wait-Process -Timeout 45 }}
        catch {{ throw 'IGA_BROWSER_EXIT_TIMEOUT' }}
    }}
    $launchers = @(Get-Process -Name IGA -ErrorAction SilentlyContinue |
        Where-Object {{ $_.Path -eq $launcher }})
    if ($launchers.Count) {{ $launchers | Wait-Process -Timeout 20 }}
    Add-Type -TypeDefinition @"
using System;
using System.Runtime.InteropServices;
using System.Text;
public static class IgaWindowsPaths {{
    [DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
    public static extern uint GetLongPathName(string path, StringBuilder result, uint length);
}}
"@
    function Get-LongPath($path) {{
        if (!$path) {{ return $null }}
        $buffer = New-Object System.Text.StringBuilder 32768
        $length = [IgaWindowsPaths]::GetLongPathName($path, $buffer, $buffer.Capacity)
        if ($length -gt 0 -and $length -lt $buffer.Capacity) {{ return $buffer.ToString() }}
        return $path
    }}
    $installRoot = Split-Path -Parent $launcher
    $runtimePaths = @()
    $qtHelpers = @()
    foreach ($slot in @('runtime', 'runtime-a', 'runtime-b')) {{
        $runtime = Join-Path $installRoot $slot
        $qtHelper = Join-Path $runtime 'packages\\PyQt6\\Qt6\\bin\\QtWebEngineProcess.exe'
        $qtHelpers += $qtHelper
        $runtimePaths += @((Join-Path $runtime 'pythonw.exe'), (Join-Path $runtime 'python.exe'), $qtHelper)
    }}
    $processFilter = "Name = 'pythonw.exe' OR Name = 'python.exe' OR Name = 'QtWebEngineProcess.exe'"
    # Qt's renderer can take a moment to exit after the browser closes.
    for ($attempt = 0; $attempt -lt 10; $attempt++) {{
        $qtInstances = @(Get-CimInstance Win32_Process -Filter "Name = 'QtWebEngineProcess.exe'" |
            Where-Object {{ (Get-LongPath $_.ExecutablePath) -in $qtHelpers }})
        if (!$qtInstances.Count) {{ break }}
        Start-Sleep -Milliseconds 500
    }}
    $instances = @(Get-CimInstance Win32_Process -Filter $processFilter |
        Where-Object {{ (Get-LongPath $_.ExecutablePath) -in $runtimePaths -and $_.ProcessId -ne {os.getpid()} }})
    foreach ($instance in $instances) {{
        $candidateProcess = Get-Process -Id $instance.ProcessId -ErrorAction SilentlyContinue
        $parentProcess = Get-Process -Id $instance.ParentProcessId -ErrorAction SilentlyContinue
        $children = @(Get-CimInstance Win32_Process -Filter ("ParentProcessId = " + $instance.ProcessId))
        $age = ([DateTime]::UtcNow - $instance.CreationDate.ToUniversalTime()).TotalSeconds
        if ($candidateProcess -and !$parentProcess -and $candidateProcess.MainWindowHandle -eq [IntPtr]::Zero -and
            $children.Count -eq 0 -and $age -ge 120 -and
            ((Get-LongPath $instance.ExecutablePath) -in $qtHelpers -or
             $instance.CommandLine -match '(?:^|\\s)--(?:private|tor)(?:\\s|$)')) {{
            $current = Get-CimInstance Win32_Process -Filter ("ProcessId = " + $instance.ProcessId)
            $currentParent = Get-Process -Id $instance.ParentProcessId -ErrorAction SilentlyContinue
            $currentChildren = @(Get-CimInstance Win32_Process -Filter ("ParentProcessId = " + $instance.ProcessId))
            if ($current -and $current.CreationDate -eq $instance.CreationDate -and
                $current.ExecutablePath -eq $instance.ExecutablePath -and !$currentParent -and
                $currentChildren.Count -eq 0) {{
                Stop-Process -Id $instance.ProcessId -Force -ErrorAction Stop
                # Termination is asynchronous; do not mistake an exiting helper for an active window.
                try {{ Wait-Process -Id $instance.ProcessId -Timeout 5 -ErrorAction Stop }} catch {{ }}
            }}
        }}
    }}
    $remaining = @(Get-CimInstance Win32_Process -Filter $processFilter |
        Where-Object {{ (Get-LongPath $_.ExecutablePath) -in $runtimePaths -and $_.ProcessId -ne {os.getpid()} }})
    if ($remaining.Count) {{ throw 'IGA_OTHER_INSTANCES' }}
    $hash = [System.Security.Cryptography.SHA256]::Create()
    $file = [System.IO.File]::OpenRead($installer)
    try {{
        $length = $file.Length
        $checksum = [System.BitConverter]::ToString($hash.ComputeHash($file)).Replace('-', '')
    }} finally {{
        $file.Dispose()
        $hash.Dispose()
    }}
    if ($length -ne {size} -or $checksum -ine {quote(digest)}) {{
        $discard = $true
        throw 'IGA_INVALID_HASH'
    }}
    $setupLog = Join-Path (Split-Path -Parent $report) 'update-setup.log'
    $argument = '/VERYSILENT /SUPPRESSMSGBOXES /NORESTART /NOCLOSEAPPLICATIONS /DIR="' +
        (Split-Path -Parent $launcher) + '" /LOG="' + $setupLog + '"'
    $setup = Start-Process -FilePath $installer -WorkingDirectory (Split-Path -Parent $installer) -Wait -PassThru -ArgumentList $argument
    $ok = $setup.ExitCode -eq 0
    if (!$ok) {{ $detail = "IGA_SETUP_EXIT_" + $setup.ExitCode }}
}} catch {{
    $ok = $false
    $detail = $_.Exception.Message
}} finally {{
    @{{tag={quote(tag)}; ok=$ok; detail=$detail}} | ConvertTo-Json -Compress | Set-Content -LiteralPath $report -Encoding UTF8
    if ($ok -or $discard) {{
        Remove-Item -LiteralPath {quote(folder / "pending-update.json")}, $installer -ErrorAction SilentlyContinue
    }}
    Remove-Item -LiteralPath {quote(marker)} -ErrorAction SilentlyContinue
}}
if ({'$true' if relaunch else '$false'}) {{
    $env:IGA_UPDATE_RESTART_TAG = {quote(tag)}
    if ({'$true' if open_extensions else '$false'}) {{
        $env:{app_restart.EXTENSIONS_ENV} = '1'
    }}
    Start-Process -FilePath $launcher
}}
"""
    system_root = os.environ.get("SystemRoot")
    if not system_root:
        raise OSError("Windows system directory is unavailable")
    powershell = Path(system_root) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
    encoded = base64.b64encode(script.encode("utf-16le")).decode("ascii")
    marker.touch()
    try:
        subprocess.Popen([str(powershell), "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded],
                         creationflags=subprocess.CREATE_NO_WINDOW)
    except OSError:
        marker.unlink(missing_ok=True)
        raise


UPDATE_LOG = "update-log.txt"
UPDATE_LOG_LINES = 40


def read_update_log(folder):
    try:
        with (folder / UPDATE_LOG).open("rb") as stream:
            stream.seek(max(0, os.fstat(stream.fileno()).st_size - 8192))
            return stream.read(8192).decode("utf-8", "replace").splitlines()[-UPDATE_LOG_LINES:]
    except OSError:
        return []


def log_update(folder, message):
    """Remember only update milestones. No browsing data, paths or diagnostic output."""
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    lines = [*read_update_log(folder), f"{now}  {message}"][-UPDATE_LOG_LINES:]
    path = folder / UPDATE_LOG
    staged = path.with_suffix(".tmp")
    try:
        staged.write_text("\n".join(lines) + "\n", encoding="utf-8")
        staged.replace(path)
    except OSError:
        pass


def update_failure_message(result):
    """Explain known failures without copying paths or arbitrary exception text into the update log."""
    detail = result.get("detail", "") if isinstance(result, dict) else ""
    if detail == "IGA_BROWSER_EXIT_TIMEOUT":
        return "IGA did not close in time to update. Close its existing window or update warning, then try again."
    if detail == "IGA_OTHER_INSTANCES":
        return "Another IGA window or background session is still running. Close it, then choose Restart to update."
    if detail == "IGA_INVALID_HASH":
        return "The downloaded installer did not match its checksum. Check for updates to download it again."
    match = re.fullmatch(r"IGA_SETUP_EXIT_(\d+)", detail) if isinstance(detail, str) else None
    if match:
        return f"Setup stopped with code {match.group(1)}. The update remains ready to retry."
    return "IGA could not finish the update. If it is still ready, choose Restart to update; otherwise check for updates."


def release_notice(preferences, folder, recorder=None):
    """Consume one install result and show release notes once per known upgrade."""
    restart_tag = os.environ.pop("IGA_UPDATE_RESTART_TAG", None)
    previous = version(preferences.value("last_opened_version", ""))
    preferences.setValue("last_opened_version", CURRENT)
    preferences.sync()
    result_path = folder / "update-result.json"
    try:
        result = json.loads(result_path.read_text(encoding="utf-8-sig"))
        result_path.unlink()
    except (OSError, ValueError):
        result = {}
    if isinstance(result, dict) and result:
        if result.get("ok") is not True or result.get("tag") != CURRENT:
            message = update_failure_message(result)
            if recorder is not None:
                recorder.record("update", state="setup_failed")
            preferences.setValue("last_update_failure", message)
            preferences.sync()
            log_update(folder, "Update did not complete: " + message)
            return "failed"
        if recorder is not None:
            recorder.record("update", state="setup_ok")
        log_update(folder, f"Setup installed IGA {CURRENT}.")
        if restart_tag == CURRENT:
            log_update(folder, f"The updater relaunched IGA {CURRENT}.")
        else:
            log_update(folder, f"IGA {CURRENT} opened after setup. Automatic relaunch was not recorded.")
        return "updated"
    if previous is not None and previous < version(CURRENT):
        log_update(folder, f"IGA {CURRENT} opened after an upgrade.")
        return "updated"
    return None


def add_menu(window, menu, preferences, folder, enabled=True):
    from concurrent.futures import ThreadPoolExecutor
    from datetime import datetime, timezone

    from PyQt6.QtCore import QTimer, QUrl
    from PyQt6.QtGui import QDesktopServices
    from PyQt6.QtWidgets import QMessageBox

    recorder = getattr(window, "diagnostics", None)

    def record(state):
        if recorder is not None:
            recorder.record("update", state=state)

    help_menu = menu.addMenu("Help")
    manual = help_menu.addAction("Check for updates")
    restart = help_menu.addAction("Restart to update")
    restart.setVisible(False)
    automatic = help_menu.addAction("Check for updates automatically")
    automatic.setCheckable(True)
    automatic.setChecked(preferences.value("automatic_updates", True, type=bool))
    debug = help_menu.addAction("Local update diagnostics")
    debug.setCheckable(True)
    debug.setChecked(preferences.value("update_diagnostics", False, type=bool))

    for action, key in ((automatic, "automatic_updates"), (debug, "update_diagnostics")):
        action.toggled.connect(lambda value, key=key: preferences.setValue(key, value))

    timer = QTimer(window)
    timer.setInterval(60 * 60 * 1000)
    poll = QTimer(window)
    poll.setInterval(250)
    executor = None
    pending = None
    requested = False
    verifying = False
    announced = None
    downloading = False
    transfer = [(0, 0)]
    native_setup = sys.platform == "win32" and (Path(sys.executable).parent.parent / "IGA.exe").is_file()

    repair = native_setup and enabled and windows_install_needs_repair()
    staged = pending_update(folder, allow_repair=repair) if native_setup and enabled else None
    restart.setVisible(staged is not None)
    reopen = False

    def apply_on_close(*, relaunch_requested=False, open_extensions=False):
        if staged is None:
            return True
        if window.separate_private_window_open():
            record("restart_blocked")
            window.say("Close the other private or Tor IGA window before applying the update.")
            return False
        if not window.close_tor_tabs_for_update():
            record("restart_blocked")
            window.say("A Tor tab is still shutting down. Choose Restart to update again in a moment.")
            return False
        relaunch = reopen or relaunch_requested
        try:
            start_install(folder, staged, relaunch, open_extensions=open_extensions)
            record("setup_started")
        except OSError:
            record("setup_failed")
            dialogs.warning(window, "IGA update", "IGA could not start the update. You can try again from Help.")
            return not relaunch
        return True

    def restart_now():
        nonlocal reopen
        reopen = True
        window.close()
        reopen = False

    window.apply_update_on_close = apply_on_close
    window.update_ready = lambda: staged is not None
    restart.triggered.connect(restart_now)

    def submit(callback, *args):
        nonlocal executor, pending
        executor = ThreadPoolExecutor(max_workers=1)
        pending = executor.submit(callback, *args)
        poll.start()

    def start(manual_check=False):
        nonlocal requested, verifying
        if staged is not None:
            if manual_check:
                window.say("The update is ready. Choose Restart to update in Help.")
            return
        if downloading:
            if manual_check:
                window.say("IGA is downloading the update.")
            return
        requested = requested or manual_check
        if pending is not None:
            return
        verifying = manual_check
        record("check")
        submit(check, CURRENT, native_setup, verifying, repair and manual_check)

    def diagnostics(message):
        if not debug.isChecked():
            return
        try:
            when = datetime.now(timezone.utc).isoformat(timespec="seconds")
            (folder / "update-diagnostics.txt").write_text(f"{when} {CURRENT}: {message}\n", encoding="utf-8")
        except OSError:
            window.say("IGA could not save local update diagnostics.")

    def progress(received, total):
        transfer[0] = (received, total)

    def complete():
        nonlocal executor, pending, requested, announced, downloading, staged, verifying
        if downloading:
            window.set_transfer_progress("update", *transfer[0])
        if not pending.done():
            return
        poll.stop()
        completed, pending = pending, None
        executor.shutdown(wait=False)
        executor = None
        if downloading:
            downloading = False
            try:
                completed.result()
                staged = pending_update(folder, allow_repair=repair)
                if staged is None:
                    raise ValueError("Staged update is missing")
            except Exception as error:
                window.set_transfer_progress("update")
                diagnostics(type(error).__name__)
                record("download_failed")
                dialogs.warning(window, "IGA update", "IGA could not download or verify the update.")
                return
            record("staged")
            window.complete_transfer_progress("update")
            restart.setVisible(True)
            result = dialogs.question(
                window, "IGA update ready",
                "Restart IGA now? If you keep browsing, the update will apply when you close IGA.",
                accept="Restart to update", decline="Later",
            )
            if result == QMessageBox.StandardButton.Yes:
                restart_now()
            return
        show_result, requested = requested, False
        try:
            release = completed.result()
        except Exception as error:
            diagnostics(type(error).__name__)
            record("check_failed")
            if show_result:
                window.say("Could not check for IGA updates. Try again later.")
            return
        diagnostics(f"Latest offered release {release[0]}" if release else "No newer release")
        if not release:
            record("current")
            if show_result:
                if native_setup and not verifying:
                    requested = verifying = True
                    submit(check, CURRENT, native_setup, True, repair)
                    return
                window.say(f"IGA {CURRENT} is up to date.")
            return
        tag, setup = release
        record("available")
        if tag == announced and not show_result:
            return
        announced = tag
        action = ("The update downloads in the background and applies when IGA closes."
                  if setup else "The release page has downloads and release notes.")
        message = (f"The previous installation of IGA {tag} did not finish."
                   if tag == CURRENT else f"IGA {tag} is available.")
        result = dialogs.question(window, "IGA update available", f"{message} {action}",
                                  accept="Download update" if setup else "Open release", decline="Later")
        if result == QMessageBox.StandardButton.Yes:
            if setup:
                downloading = True
                window.say("Downloading IGA in the background.")
                transfer[0] = (0, setup[2])
                window.set_transfer_progress("update", *transfer[0])
                submit(stage_update, folder, tag, setup, progress)
            else:
                QDesktopServices.openUrl(QUrl(f"{RELEASES}/tag/{tag}"))

    def check_if_enabled():
        if automatic.isChecked():
            start()

    manual.triggered.connect(lambda: start(True))
    if getattr(window, "private_mode", False):
        manual.setVisible(False)
        automatic.setVisible(False)
        debug.setVisible(False)
    window.iga_about_actions = (manual, restart) if manual.isVisible() else ()
    window.iga_update_settings = (automatic, debug) if automatic.isVisible() else ()
    timer.timeout.connect(check_if_enabled)
    poll.timeout.connect(complete)
    if enabled:
        QTimer.singleShot(15000, check_if_enabled)
        timer.start()
    return help_menu
