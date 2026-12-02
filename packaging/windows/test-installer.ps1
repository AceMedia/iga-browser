$ErrorActionPreference = "Stop"
$destination = Join-Path $env:RUNNER_TEMP "IGA Installer Smoke"
function Run-Checked($Program, $Arguments) {
    $process = Start-Process -FilePath $Program -ArgumentList $Arguments -Wait -PassThru
    if ($process.ExitCode) { throw "$Program exited with code $($process.ExitCode)" }
}
$setup = (Resolve-Path "dist/IGA-Setup-windows-x64.exe").Path
$setupArguments = "/VERYSILENT /SUPPRESSMSGBOXES /NORESTART /DIR=`"$destination`""
$company = [string][System.Diagnostics.FileVersionInfo]::GetVersionInfo($setup).CompanyName
$company = $company.TrimEnd([char]0).Trim()
if ($company -ne "AceMedia") {
    throw "Unexpected installer company metadata: '$company'."
}
Run-Checked $setup $setupArguments
try {
    Run-Checked "$destination/IGA.exe" "--smoke-test"
    $shortcut = Join-Path ([Environment]::GetFolderPath("Programs")) "IGA Browser.lnk"
    if (!(Test-Path $shortcut)) { throw "Start menu shortcut missing." }
    $registration = Get-ItemProperty "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\AceMedia.IGABrowser_is1"
    if ($registration.Publisher -ne "AceMedia") { throw "Windows uninstall entry is missing the publisher." }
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
