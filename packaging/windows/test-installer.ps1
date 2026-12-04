$ErrorActionPreference = "Stop"
$destination = Join-Path $env:RUNNER_TEMP "IGA Installer Smoke"
function Run-Checked($Program, $Arguments) {
    $process = Start-Process -FilePath $Program -ArgumentList $Arguments -Wait -PassThru
    if ($process.ExitCode) { throw "$Program exited with code $($process.ExitCode)" }
}
function Stop-TestBrowser {
    Get-Process -Name IGA, pythonw -ErrorAction SilentlyContinue |
        Where-Object { $_.Path -in @("$destination\IGA.exe", "$destination\runtime\pythonw.exe") } |
        Stop-Process
}
$setup = (Resolve-Path "dist/IGA-Setup-windows-x64.exe").Path
$previousSetup = Join-Path $env:RUNNER_TEMP "IGA-Preview-31.exe"
$previousRelease = "https://github.com/AceMedia/iga-browser/releases/download/v0.1.0-preview.31"
$previousDigest = "386782a1f9bd2e9eed98c20ad46a0ebcf0f58c831d8d45762a5e500d082d0348"
$expectedVersion = python -c "from iga_browser.updates import CURRENT; print(CURRENT.removeprefix('v'))"
if ($LASTEXITCODE -ne 0) { throw "Could not read the candidate version." }
$setupArguments = "/VERYSILENT /SUPPRESSMSGBOXES /NORESTART /DIR=`"$destination`""
$browserProfile = $null
if ($env:GITHUB_ACTIONS -eq "true") {
    $browserProfile = python -c "from PyQt6.QtCore import QCoreApplication, QStandardPaths; app = QCoreApplication([]); app.setOrganizationName('AceMedia'); app.setApplicationName('IGA Browser'); print(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppLocalDataLocation))"
    if ($LASTEXITCODE -ne 0 -or !$browserProfile) {
        throw "Could not locate the Windows IGA profile."
    }
    foreach ($name in @("settings.ini", "update-result.json", "update-log.txt", "applying-update")) {
        if (Test-Path (Join-Path $browserProfile $name)) {
            throw "The restart smoke test requires a fresh IGA profile."
        }
    }
}
$company = [string][System.Diagnostics.FileVersionInfo]::GetVersionInfo($setup).CompanyName
$company = $company.TrimEnd([char]0).Trim()
if ($company -ne "AceMedia") {
    throw "Unexpected installer company metadata: '$company'."
}
Invoke-WebRequest "$previousRelease/IGA-Setup-windows-x64.exe" -OutFile $previousSetup
if ((Get-FileHash $previousSetup -Algorithm SHA256).Hash -ine $previousDigest) {
    throw "The baseline installer checksum did not match."
}
Run-Checked $previousSetup $setupArguments
try {
    Run-Checked "$destination/IGA.exe" "--smoke-test"
    $staging = if ($browserProfile) { $browserProfile } else { Join-Path $env:RUNNER_TEMP "IGA Staged Update" }
    New-Item -ItemType Directory -Path $staging -Force | Out-Null
    $previousVersion = $previousRelease.Split("/")[-1]
    python packaging/windows/test-update-blocker.py $staging $destination $setup $previousVersion
    if ($LASTEXITCODE -ne 0) { throw "The blocked update regression test failed." }
    python packaging/windows/test-update-qt-blocker.py "$destination/runtime"
    if ($LASTEXITCODE -ne 0) { throw "The IGA Qt blocker test failed." }
    python packaging/windows/test-update-orphan.py $staging $destination "$env:SystemRoot\System32\where.exe"
    if ($LASTEXITCODE -ne 0) { throw "The stale session update regression test failed." }
    python packaging/windows/test-update-qt-orphan.py "$destination/runtime"
    if ($LASTEXITCODE -ne 0) { throw "The orphaned IGA Qt helper test failed." }
    python packaging/windows/test-update-timeout.py $staging $destination "$env:SystemRoot\System32\where.exe"
    if ($LASTEXITCODE -ne 0) { throw "The browser-exit timeout regression test failed." }
    $probe = @'
import hashlib
import shutil
import sys
from pathlib import Path

from iga_browser import updates
from PyQt6.QtCore import QSettings

folder, install, source = map(Path, sys.argv[1:4])
assert updates.CURRENT == sys.argv[6], updates.CURRENT
assert Path(updates.__file__).resolve().is_relative_to((install / "runtime" / "packages").resolve())
setup = folder / updates.WINDOWS_SETUP
shutil.copyfile(source, setup)
with setup.open("rb") as file:
    digest = hashlib.file_digest(file, "sha256").hexdigest()
if sys.argv[4] == "true":
    settings = QSettings(str(folder / "settings.ini"), QSettings.Format.IniFormat)
    settings.setValue("restore_tabs", True)
    settings.setValue("saved_tabs", [f"https://example.org/?tab={index}" for index in range(4)])
    settings.sync()
sys.executable = str(install / "runtime" / "pythonw.exe")
updates.start_install(folder, ("v" + sys.argv[5], digest, setup.stat().st_size), relaunch=sys.argv[4] == "true")
'@
    $relaunch = if ($browserProfile) { "true" } else { "false" }
    $probe | & "$destination/runtime/python.exe" - $staging $destination $setup $relaunch $expectedVersion $previousVersion
    if ($LASTEXITCODE -ne 0) { throw "Could not start the staged update." }
    $resultPath = Join-Path $staging "update-result.json"
    $marker = Join-Path $staging "applying-update"
    $deadline = (Get-Date).AddSeconds(120)
    if ($browserProfile) {
        $logPath = Join-Path $browserProfile "update-log.txt"
        $log = ""
        while ((Get-Date) -lt $deadline) {
            if (Test-Path $logPath) {
                $log = Get-Content -Raw $logPath
                if ($log -match "Changelog (loaded|did not load|load timed out)" -and
                    $log -match "Restored 4 regular tabs\.") { break }
            }
            Start-Sleep -Milliseconds 250
        }
        $version = [regex]::Escape("v$expectedVersion")
        if ($log -notmatch "Setup installed IGA $version\." -or
            $log -notmatch "The updater relaunched IGA $version\." -or
            $log -notmatch "Restored 4 regular tabs\." -or
            $log -notmatch "Changelog loaded in IGA\.") {
            throw "The installed browser did not record a complete restart and changelog load: $log"
        }
        Stop-TestBrowser
    } else {
        while ((!(Test-Path $resultPath) -or (Test-Path $marker)) -and (Get-Date) -lt $deadline) {
            Start-Sleep -Milliseconds 250
        }
        $result = Get-Content -Raw $resultPath | ConvertFrom-Json
        if (!$result.ok -or $result.tag -ne "v$expectedVersion") { throw "The staged upgrade failed: $(Get-Content -Raw $resultPath)" }
    }
    if (Test-Path $marker) { throw "The staged upgrade did not finish." }
    Run-Checked "$destination/IGA.exe" "--smoke-test"
    if ($browserProfile) {
        $runtime = Join-Path $destination "runtime"
        & "$runtime/python.exe" "$runtime/launcher.py" --desktop-services-smoke
        if ($LASTEXITCODE -ne 0) { throw "The installed Tor or Windows Credential Manager check failed." }
        & "$runtime/python.exe" "$runtime/launcher.py" --tor-tab-smoke
        if ($LASTEXITCODE -ne 0) { throw "The installed Tor tab failed to open and close a live onion service." }
        python packaging/ssh-ci.py "$runtime/python.exe" "$runtime/launcher.py"
        if ($LASTEXITCODE -ne 0) { throw "The installed OpenSSH and ConPTY check failed." }
        & "$runtime/python.exe" "$PWD/packaging/windows/test-session-restart.py"
        if ($LASTEXITCODE -ne 0) { throw "The installed ordinary tab restart check failed." }
    }
    $shortcut = Join-Path ([Environment]::GetFolderPath("Programs")) "IGA Browser.lnk"
    if (!(Test-Path $shortcut)) { throw "Start menu shortcut missing." }
    $registration = Get-ItemProperty "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\AceMedia.IGABrowser_is1"
    if ($registration.Publisher -ne "AceMedia") { throw "Windows uninstall entry is missing the publisher." }
    if ($registration.DisplayVersion -ne $expectedVersion) { throw "The upgrade did not register $expectedVersion." }
    if (!(Test-Path "$destination/THIRD_PARTY_NOTICES.md")) { throw "Third-party notices missing." }
    foreach ($asset in @("caption-dark.png", "caption-light.png", "iga-icon.png")) {
        if (!(Test-Path "$destination/runtime/packages/iga_browser/art/$asset")) {
            throw "Installed artwork missing: $asset"
        }
    }
    Run-Checked $setup $setupArguments
    Run-Checked "$destination/IGA.exe" "--smoke-test"
} finally {
    if ($browserProfile) {
        Stop-TestBrowser
    }
    $uninstaller = Get-ChildItem "$destination/unins*.exe" | Select-Object -First 1
    if ($uninstaller) {
        Run-Checked $uninstaller.FullName "/VERYSILENT /SUPPRESSMSGBOXES /NORESTART"
    }
}
if (Test-Path "$destination/IGA.exe") { throw "Uninstall left the executable behind." }
