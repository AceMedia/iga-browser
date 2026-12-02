$ErrorActionPreference = "Stop"
$destination = Join-Path $env:RUNNER_TEMP "IGA Installer Smoke"
function Run-Checked($Program, $Arguments) {
    $process = Start-Process -FilePath $Program -ArgumentList $Arguments -Wait -PassThru
    if ($process.ExitCode) { throw "$Program exited with code $($process.ExitCode)" }
}
$setup = (Resolve-Path "dist/IGA-Setup-windows-x64.exe").Path
$previousSetup = Join-Path $env:RUNNER_TEMP "IGA-Preview-7.exe"
$previousRelease = "https://github.com/AceMedia/iga-browser/releases/download/v0.1.0-preview.7"
$previousDigest = "30f7f2651bc4ad56cbddcae94c76a94b262a8a1719833858d855106ece50e265"
$expectedVersion = python -c "from iga_browser.updates import CURRENT; print(CURRENT.removeprefix('v'))"
if ($LASTEXITCODE -ne 0) { throw "Could not read the candidate version." }
$setupArguments = "/VERYSILENT /SUPPRESSMSGBOXES /NORESTART /DIR=`"$destination`""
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
    $staging = Join-Path $env:RUNNER_TEMP "IGA Staged Update"
    New-Item -ItemType Directory -Path $staging | Out-Null
    $probe = @'
import hashlib
import shutil
import sys
from pathlib import Path

from iga_browser import updates

folder, install, source = map(Path, sys.argv[1:])
setup = folder / updates.WINDOWS_SETUP
shutil.copyfile(source, setup)
with setup.open("rb") as file:
    digest = hashlib.file_digest(file, "sha256").hexdigest()
sys.executable = str(install / "runtime" / "pythonw.exe")
updates.start_install(folder, (updates.CURRENT, digest, setup.stat().st_size), relaunch=False)
'@
    $probe | python - $staging $destination $setup
    if ($LASTEXITCODE -ne 0) { throw "Could not start the staged update." }
    $resultPath = Join-Path $staging "update-result.json"
    $marker = Join-Path $staging "applying-update"
    $deadline = (Get-Date).AddSeconds(120)
    while ((!(Test-Path $resultPath) -or (Test-Path $marker)) -and (Get-Date) -lt $deadline) {
        Start-Sleep -Milliseconds 250
    }
    if (Test-Path $marker) { throw "The staged upgrade did not finish." }
    $result = Get-Content -Raw $resultPath | ConvertFrom-Json
    if (!$result.ok -or $result.tag -ne "v$expectedVersion") { throw "The staged upgrade failed: $(Get-Content -Raw $resultPath)" }
    Run-Checked "$destination/IGA.exe" "--smoke-test"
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
    $uninstaller = Get-ChildItem "$destination/unins*.exe" | Select-Object -First 1
    if ($uninstaller) {
        Run-Checked $uninstaller.FullName "/VERYSILENT /SUPPRESSMSGBOXES /NORESTART"
    }
}
if (Test-Path "$destination/IGA.exe") { throw "Uninstall left the executable behind." }
