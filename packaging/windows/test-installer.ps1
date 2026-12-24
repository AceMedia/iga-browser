param(
    [string] $ExpectedQtVersion,
    [string] $ExpectedWebEngineSha256
)

$ErrorActionPreference = "Stop"
if ([bool]$ExpectedQtVersion -ne [bool]$ExpectedWebEngineSha256 -or
    ($ExpectedWebEngineSha256 -and $ExpectedWebEngineSha256 -notmatch '^[0-9a-f]{64}$')) {
    throw 'Supply both the tested Qt version and the SHA-256 of the tested Qt6WebEngineCore.dll.'
}
$destination = Join-Path $env:RUNNER_TEMP "IGA Installer Smoke"
function Run-Checked($Program, $Arguments) {
    $process = Start-Process -FilePath $Program -ArgumentList $Arguments -Wait -PassThru
    if ($process.ExitCode) { throw "$Program exited with code $($process.ExitCode)" }
}
function Stop-TestBrowser {
    Get-Process -Name IGA, pythonw -ErrorAction SilentlyContinue |
        Where-Object { $_.Path -in @("$destination\IGA.exe", "$destination\runtime\pythonw.exe",
                                      "$destination\runtime-a\pythonw.exe", "$destination\runtime-b\pythonw.exe") } |
        Stop-Process
}
function Get-ActiveRuntime {
    $selector = Join-Path $destination "active-runtime.txt"
    if (!(Test-Path -LiteralPath $selector)) { throw "The installer did not activate a runtime." }
    $slot = Get-Content -LiteralPath $selector -Raw
    if ($slot -cnotin @("runtime-a", "runtime-b")) { throw "Invalid runtime selector: '$slot'." }
    return Join-Path $destination $slot
}
function Confirm-TestTabRestore($runtime) {
    $scope = [System.Windows.Automation.TreeScope]
    $element = [System.Windows.Automation.AutomationElement]
    $invokePattern = [System.Windows.Automation.InvokePattern]
    $dialogName = [System.Windows.Automation.PropertyCondition]::new($element::NameProperty, 'Reopen previous tabs?')
    $buttonName = [System.Windows.Automation.PropertyCondition]::new($element::NameProperty, 'Reopen tabs')
    foreach ($process in Get-Process -Name pythonw -ErrorAction SilentlyContinue) {
        if ($process.Path -ne (Join-Path $runtime 'pythonw.exe')) { continue }
        $processId = [System.Windows.Automation.PropertyCondition]::new($element::ProcessIdProperty, $process.Id)
        $dialogCondition = [System.Windows.Automation.AndCondition]::new($processId, $dialogName)
        try {
            $dialog = $element::RootElement.FindFirst($scope::Children, $dialogCondition)
            if (!$dialog) { continue }
            $button = $dialog.FindFirst($scope::Descendants, $buttonName)
            $action = $null
            if ($button -and $button.Current.IsEnabled -and $button.TryGetCurrentPattern($invokePattern::Pattern, [ref]$action)) {
                $action.Invoke()
                return $true
            }
        } catch [System.Windows.Automation.ElementNotAvailableException] {
            continue
        }
    }
    return $false
}
$setup = (Resolve-Path "dist/IGA-Setup-windows-x64.exe").Path
$previousSetup = Join-Path $env:RUNNER_TEMP "IGA-Upgrade-Baseline.exe"
$previousRelease = "https://github.com/AceMedia/iga-browser/releases/download/v0.1.0-preview.39"
$previousDigest = "26050ab421f27f0eecdef139cf947465ebdae2931d4033ef34d32e5f7e9b121a"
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
    $previousRuntime = Get-ActiveRuntime
    $staging = if ($browserProfile) { $browserProfile } else { Join-Path $env:RUNNER_TEMP "IGA Staged Update" }
    New-Item -ItemType Directory -Path $staging -Force | Out-Null
    $previousVersion = $previousRelease.Split("/")[-1]
    python packaging/windows/test-update-blocker.py $staging $previousRuntime $setup $previousVersion
    if ($LASTEXITCODE -ne 0) { throw "The blocked update regression test failed." }
    python packaging/windows/test-update-qt-blocker.py $previousRuntime
    if ($LASTEXITCODE -ne 0) { throw "The IGA Qt blocker test failed." }
    python packaging/windows/test-update-orphan.py $staging $previousRuntime "$env:SystemRoot\System32\where.exe"
    if ($LASTEXITCODE -ne 0) { throw "The stale session update regression test failed." }
    python packaging/windows/test-update-qt-orphan.py $previousRuntime
    if ($LASTEXITCODE -ne 0) { throw "The orphaned IGA Qt helper test failed." }
    python packaging/windows/test-update-timeout.py $staging $previousRuntime "$env:SystemRoot\System32\where.exe"
    if ($LASTEXITCODE -ne 0) { throw "The browser-exit timeout regression test failed." }
    $probe = @'
import hashlib
import shutil
import sys
from pathlib import Path

from iga_browser import updates
from PyQt6.QtCore import QSettings

folder, runtime, source = map(Path, sys.argv[1:4])
assert updates.CURRENT == sys.argv[6], updates.CURRENT
assert Path(updates.__file__).resolve().is_relative_to((runtime / "packages").resolve())
setup = folder / updates.WINDOWS_SETUP
shutil.copyfile(source, setup)
with setup.open("rb") as file:
    digest = hashlib.file_digest(file, "sha256").hexdigest()
settings = QSettings(str(folder / "settings.ini"), QSettings.Format.IniFormat)
for key, value in {
    "terminal_font": "Consolas",
    "terminal_size": 15,
    "terminal_opacity": 86,
    "terminal_scheme": "light",
    "devtools_placement": "right",
    "tab_location": "left",
    "high_contrast": True,
    "iga_search": "duckduckgo",
}.items():
    settings.setValue(key, value)
if sys.argv[4] == "true":
    settings.setValue("restore_tabs", True)
    settings.setValue("browser_setup_seen", True)
    settings.setValue("saved_tabs", [f"https://example.org/?tab={index}" for index in range(4)])
settings.sync()
sys.executable = str(runtime / "pythonw.exe")
updates.start_install(folder, ("v" + sys.argv[5], digest, setup.stat().st_size), relaunch=sys.argv[4] == "true")
'@
    $relaunch = if ($browserProfile) { "true" } else { "false" }
    $probe | & "$previousRuntime/python.exe" - $staging $previousRuntime $setup $relaunch $expectedVersion $previousVersion
    if ($LASTEXITCODE -ne 0) { throw "Could not start the staged update." }
    $resultPath = Join-Path $staging "update-result.json"
    $marker = Join-Path $staging "applying-update"
    $deadline = (Get-Date).AddSeconds(120)
    if ($browserProfile) {
        Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes
        $restoreConfirmed = $false
        $logPath = Join-Path $browserProfile "update-log.txt"
        $log = ""
        while ((Get-Date) -lt $deadline) {
            $activeRuntime = Get-ActiveRuntime
            if (!$restoreConfirmed -and $activeRuntime -ne $previousRuntime) {
                $restoreConfirmed = Confirm-TestTabRestore $activeRuntime
                if ($restoreConfirmed) { Write-Output 'Confirmed the installed browser tab restore prompt.' }
            }
            if (Test-Path $logPath) {
                $log = Get-Content -Raw $logPath
                if ($restoreConfirmed -and $log -match "Changelog (loaded|did not load|load timed out)" -and
                    $log -match "Restored 4 web tabs\.") { break }
            }
            Start-Sleep -Milliseconds 250
        }
        $version = [regex]::Escape("v$expectedVersion")
        if (!$restoreConfirmed) { throw "The installed browser did not offer its tab restore prompt: $log" }
        if ($log -notmatch "Setup installed IGA $version\." -or
            $log -notmatch "The updater relaunched IGA $version\." -or
            $log -notmatch "Restored 4 web tabs\." -or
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
    $runtime = Get-ActiveRuntime
    if ($runtime -eq $previousRuntime) { throw "The upgrade overwrote the active runtime." }
    if ($ExpectedQtVersion) {
        $installedQtVersion = & "$runtime/python.exe" -c 'from PyQt6.QtCore import qVersion; print(qVersion())'
        if ($LASTEXITCODE -ne 0 -or $installedQtVersion -ne $ExpectedQtVersion) {
            throw "The updated runtime did not load Qt $ExpectedQtVersion."
        }
        $installedEngine = Join-Path $runtime 'packages/PyQt6/Qt6/bin/Qt6WebEngineCore.dll'
        if ((Get-FileHash -LiteralPath $installedEngine -Algorithm SHA256).Hash -ne $ExpectedWebEngineSha256) {
            throw 'The updated runtime differs from the Qt WebEngine used for the vendor checks.'
        }
        Write-Output "Verified the tested Qt $ExpectedQtVersion engine after the in-place upgrade."
        # Extension tabs, the store's uBlock Origin Lite and NordVPN packages, private tabs and Tor tabs,
        # run by the installed runtime. One log per check is kept in build/regression-logs.
        & "$runtime/python.exe" "$PWD/tests/regression.py" --installed --results "$PWD/build/regression-logs"
        if ($LASTEXITCODE -ne 0) { throw 'The installed runtime failed the feature regression suite.' }
        Write-Output 'Verified the feature regression suite in the installed runtime.'
    }
    $verifyPreferences = @'
import sys
from pathlib import Path

from PyQt6.QtCore import QSettings
from iga_browser.terminal import load_appearance

settings = QSettings(str(Path(sys.argv[1]) / "settings.ini"), QSettings.Format.IniFormat)
assert load_appearance(settings) == {
    "font": "Consolas", "size": 15, "opacity": 86, "scheme": "light", "opaque_fullscreen": True,
}
for key, expected in {
    "devtools_placement": "right",
    "tab_location": "left",
    "high_contrast": True,
    "iga_search": "duckduckgo",
}.items():
    assert settings.value(key, type=type(expected)) == expected, key
print("Verified browser and terminal settings after an in-place upgrade.")
'@
    $verifyPreferences | & "$runtime/python.exe" - $staging
    if ($LASTEXITCODE -ne 0) { throw "The upgrade changed browser or terminal settings." }
    if ($browserProfile) {
        & "$runtime/python.exe" "$runtime/launcher.py" --desktop-services-smoke
        if ($LASTEXITCODE -ne 0) { throw "The installed Tor or Windows Credential Manager check failed." }
        & "$runtime/python.exe" "$runtime/launcher.py" --tor-tab-smoke
        if ($LASTEXITCODE -eq 75) {
            # IGA did its part: the tab opened and Tor was running, but the Tor network did not connect in time.
            Write-Host "::warning::Tor tab check inconclusive: the Tor network did not connect in time."
        } elseif ($LASTEXITCODE -ne 0) { throw "The installed Tor tab failed to open and close a live onion service." }
        python packaging/ssh-ci.py "$runtime/python.exe" "$runtime/launcher.py"
        if ($LASTEXITCODE -ne 0) { throw "The installed OpenSSH and ConPTY check failed." }
        & "$runtime/python.exe" "$PWD/packaging/windows/test-session-restart.py"
        if ($LASTEXITCODE -ne 0) { throw "The installed ordinary tab restart check failed." }
    }
    $registrationPath = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\AceMedia.IGABrowser_is1"
    $repairFolder = Join-Path $env:RUNNER_TEMP "IGA Repair Fixture"
    New-Item -ItemType Directory -Path $repairFolder -Force | Out-Null
    $repairRegistry = Get-ItemProperty -LiteralPath $registrationPath
    if ($repairRegistry.DisplayVersion -ne $expectedVersion) { throw "Windows did not register the initial upgrade." }
    Set-ItemProperty -LiteralPath $registrationPath -Name DisplayVersion -Value $previousVersion.TrimStart('v')
    $repairProbe = @'
import hashlib
import json
import shutil
import sys
from pathlib import Path
from iga_browser import updates

folder, source = map(Path, sys.argv[1:])
assert updates.windows_install_needs_repair(), "Windows registration mismatch was not detected"
installer = folder / updates.WINDOWS_SETUP
shutil.copyfile(source, installer)
with installer.open("rb") as content:
    sha256 = hashlib.file_digest(content, "sha256").hexdigest()
data = {"tag": updates.CURRENT, "digest": sha256, "size": installer.stat().st_size}
(folder / "pending-update.json").write_text(json.dumps(data), encoding="utf-8")
assert updates.pending_update(folder) is None
candidate = updates.pending_update(folder, allow_repair=True)
assert candidate and candidate[0] == updates.CURRENT
updates.start_install(folder, candidate, relaunch=False)
'@
    $repairProbe | & "$runtime/python.exe" - $repairFolder $setup
    if ($LASTEXITCODE -ne 0) { throw "The installed updater did not start the repair." }
    $repairMarker = Join-Path $repairFolder "applying-update"
    $repairResult = Join-Path $repairFolder "update-result.json"
    $repairDeadline = (Get-Date).AddSeconds(150)
    while ((Get-Date) -lt $repairDeadline -and ((Test-Path $repairMarker) -or !(Test-Path $repairResult))) {
        Start-Sleep -Milliseconds 300
    }
    if ((Test-Path $repairMarker) -or !(Test-Path $repairResult)) { throw "Repair did not finish." }
    $repair = Get-Content -LiteralPath $repairResult -Raw | ConvertFrom-Json
    $setupLog = Join-Path $repairFolder "update-setup.log"
    if (!$repair.ok -or $repair.tag -ne "v$expectedVersion") { throw "Repair failed: $($repair.detail)" }
    if (!(Test-Path $setupLog) -or (Get-Item -LiteralPath $setupLog).Length -eq 0) {
        throw "Setup did not write its log."
    }
    if ((Get-ItemProperty -LiteralPath $registrationPath).DisplayVersion -ne $expectedVersion) {
        throw "Repair did not correct the Windows registration."
    }
    $repairedRuntime = Get-ActiveRuntime
    if ($repairedRuntime -eq $runtime) { throw "Repair overwrote the active runtime." }
    $runtime = $repairedRuntime
    Write-Host "PASS: existing Windows installation repaired from its own cached, verified installer."
    $shortcut = Join-Path ([Environment]::GetFolderPath("Programs")) "IGA Browser.lnk"
    if (!(Test-Path $shortcut)) { throw "Start menu shortcut missing." }
    $registration = Get-ItemProperty "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\AceMedia.IGABrowser_is1"
    if ($registration.Publisher -ne "AceMedia") { throw "Windows uninstall entry is missing the publisher." }
    if ($registration.DisplayVersion -ne $expectedVersion) { throw "The upgrade did not register $expectedVersion." }
    if (!(Test-Path "$destination/THIRD_PARTY_NOTICES.md")) { throw "Third-party notices missing." }
    foreach ($asset in @("caption-dark.png", "caption-light.png", "iga-icon.png")) {
        if (!(Test-Path "$runtime/packages/iga_browser/art/$asset")) {
            throw "Installed artwork missing: $asset"
        }
    }
    Run-Checked $setup $setupArguments
    Run-Checked "$destination/IGA.exe" "--smoke-test"
    $beforeFailure = Get-ActiveRuntime
    $runtimeScript = Join-Path $beforeFailure 'packages/iga_browser/updates.py'
    $hashBeforeFailure = (Get-FileHash -LiteralPath $runtimeScript -Algorithm SHA256).Hash
    # Deny the final selector replacement to reproduce a failed activation after extraction and validation.
    $selector = [System.IO.File]::Open((Join-Path $destination "active-runtime.txt"),
                                     'Open', 'Read', 'Read')
    try {
        $failureLog = Join-Path $env:RUNNER_TEMP "iga-interrupted-install.log"
        $failed = Start-Process -FilePath $setup -ArgumentList "$setupArguments /LOG=`"$failureLog`"" -Wait -PassThru
        if (!$failed.ExitCode) { throw "Setup succeeded even though the active runtime selector was locked." }
        if (!(Test-Path -LiteralPath $failureLog) -or
            !(Select-String -LiteralPath $failureLog -SimpleMatch "Setup could not switch the active IGA runtime." -Quiet)) {
            throw "Setup failed before the expected activation step."
        }
    } finally {
        $selector.Dispose()
    }
    if ((Get-ActiveRuntime) -ne $beforeFailure -or
        (Get-FileHash -LiteralPath $runtimeScript -Algorithm SHA256).Hash -ne $hashBeforeFailure) {
        throw "The failed setup changed the active runtime."
    }
    Run-Checked "$destination/IGA.exe" "--smoke-test"
    Write-Host "PASS: a failed activation left the previous browser runnable."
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
