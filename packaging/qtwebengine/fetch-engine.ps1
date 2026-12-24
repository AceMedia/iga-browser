param(
    # A new directory to unpack the engine into.
    [Parameter(Mandatory)] [string] $Destination,
    # A copy of the pinned archive already on this computer. Without it the archive is downloaded.
    [string] $Archive
)

# Unpacks the patched Qt WebEngine that IGA's Windows releases ship, as pinned in
# engine.json, and prints its directory for `build.ps1 -QtWebEngineBuild`.
# Every byte is checked: the archive against engine.json, then each file against
# the manifest inside the archive, then the core DLL against engine.json again.

$ErrorActionPreference = 'Stop'
$pin = Get-Content -LiteralPath (Join-Path $PSScriptRoot 'engine.json') -Raw | ConvertFrom-Json
$destinationPath = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Destination)
if (Test-Path -LiteralPath $destinationPath) { throw "Choose a new engine directory: $destinationPath" }

$downloaded = $null
if (!$Archive) {
    $downloaded = Join-Path ([IO.Path]::GetTempPath()) "$([guid]::NewGuid().ToString('N'))-$($pin.archive.name)"
    Invoke-WebRequest -Uri $pin.archive.url -OutFile $downloaded
    $Archive = $downloaded
}
try {
    if ((Get-FileHash -LiteralPath $Archive -Algorithm SHA256).Hash -ne $pin.archive.sha256) {
        throw 'The Qt WebEngine archive does not match the SHA-256 pinned in engine.json.'
    }
    Expand-Archive -LiteralPath $Archive -DestinationPath $destinationPath
} finally {
    if ($downloaded) { Remove-Item -LiteralPath $downloaded -Force -ErrorAction SilentlyContinue }
}

$manifest = Join-Path $destinationPath 'iga-qtwebengine.json'
if (!(Test-Path -LiteralPath $manifest -PathType Leaf)) { throw 'The archive has no iga-qtwebengine.json manifest.' }
$record = Get-Content -LiteralPath $manifest -Raw | ConvertFrom-Json -AsHashtable
if ($record.format -ne 1 -or $record.qt -ne $pin.qt -or $record.configuration -ne $pin.configuration -or
    $record.sha256['bin/Qt6WebEngineCore.dll'] -ne $pin.core_sha256) {
    throw 'The archive manifest does not describe the engine pinned in engine.json.'
}
. (Join-Path $PSScriptRoot 'windows-runtime.ps1')
$files = Get-IgaQtWebEngineFiles $destinationPath $pin.qt $pin.configuration
if ($files.Count -ne $record.sha256.Count) { throw 'The archive and its manifest list different files.' }
foreach ($item in $files.GetEnumerator()) {
    if ((Get-FileHash -LiteralPath $item.Value -Algorithm SHA256).Hash -ne $record.sha256[$item.Key]) {
        throw "The unpacked WebEngine file failed its SHA-256 check: $($item.Key)"
    }
}
Write-Output $destinationPath
