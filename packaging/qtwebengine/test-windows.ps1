param(
    [Parameter(Mandatory)] [string] $Build,
    [Parameter(Mandatory)] [string] $InstalledRuntime,
    [Parameter(Mandatory)] [string] $UBlockPackage,
    [Parameter(Mandatory)] [string] $ResultsDirectory,
    [string] $NordVPNPackage
)

$ErrorActionPreference = 'Stop'
$buildPath = (Resolve-Path -LiteralPath $Build).Path
$installedPath = (Resolve-Path -LiteralPath $InstalledRuntime).Path
$uBlockPath = (Resolve-Path -LiteralPath $UBlockPackage).Path
$browserSource = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '../..')).Path
$resultsPath = (New-Item -ItemType Directory -Path $ResultsDirectory -Force).FullName
$runtime = Join-Path $resultsPath ('runtime-' + [guid]::NewGuid().ToString('N'))
$chromium = Join-Path $buildPath 'src/core/RelWithDebInfo/AMD64'

if (-not (Test-Path -LiteralPath (Join-Path $installedPath 'python.exe') -PathType Leaf)) {
    throw 'The installed runtime directory must contain python.exe.'
}
if (-not (Test-Path -LiteralPath (Join-Path $uBlockPath 'manifest.json') -PathType Leaf)) {
    throw 'The uBlock Origin Lite directory must contain an unpacked extension.'
}
Copy-Item -LiteralPath $installedPath -Destination $runtime -Recurse
$qt = Join-Path $runtime 'packages/PyQt6/Qt6'

foreach ($name in 'Qt6WebEngineCore.dll', 'Qt6WebEngineWidgets.dll', 'QtWebEngineProcess.exe') {
    Copy-Item -LiteralPath (Join-Path $buildPath "bin/$name") -Destination (Join-Path $qt "bin/$name") -Force
}
foreach ($name in 'v8_context_snapshot.bin', 'qtwebengine_resources.pak',
                  'qtwebengine_resources_100p.pak', 'qtwebengine_resources_200p.pak',
                  'qtwebengine_devtools_resources.pak') {
    Copy-Item -LiteralPath (Join-Path $chromium $name) -Destination (Join-Path $qt "resources/$name") -Force
}
# Qt's Windows install recipe shares ICU data and locales across configurations.
$icu = @((Join-Path $chromium 'icudtl.dat'),
         (Join-Path $buildPath 'src/core/Release/AMD64/icudtl.dat')) |
    Where-Object { Test-Path -LiteralPath $_ -PathType Leaf } | Select-Object -First 1
$locales = @((Join-Path $chromium 'qtwebengine_locales'),
             (Join-Path $buildPath 'src/core/Release/AMD64/qtwebengine_locales')) |
    Where-Object { Test-Path -LiteralPath (Join-Path $_ 'en-US.pak') -PathType Leaf } | Select-Object -First 1
if (-not $icu -or -not $locales) {
    throw 'The build did not produce matching WebEngine ICU data and locales.'
}
Copy-Item -LiteralPath $icu -Destination (Join-Path $qt 'resources/icudtl.dat') -Force
Copy-Item -LiteralPath $locales -Destination (Join-Path $qt 'translations') -Recurse -Force

$python = Join-Path $runtime 'python.exe'
$fixture = Join-Path $browserSource 'tests/fixtures/native_extension_network.py'
$checks = @(
    @{ Name = 'manifest-v3-request-rules'; Arguments = @('dnr') },
    @{ Name = 'ublock-origin-lite'; Arguments = @('dnr', $uBlockPath) },
    @{ Name = 'authenticated-profile-proxy'; Arguments = @('proxy') }
)
$failed = @()
foreach ($check in $checks) {
    $log = Join-Path $resultsPath ($check.Name + '.log')
    $probeArgs = $check.Arguments
    & $python $fixture @probeArgs 2>&1 | Out-File -LiteralPath $log -Encoding utf8
    if ($LASTEXITCODE -ne 0) {
        $failed += $check.Name
        Write-Output "FAIL $($check.Name) ($log)"
    } else {
        Write-Output "PASS $($check.Name) ($log)"
    }
}
if ($failed.Count) {
    throw "Windows native extension checks failed: $($failed -join ', ')"
}
if ($NordVPNPackage) {
    $preflight = Join-Path $browserSource 'tests/fixtures/native_nordvpn_preflight.py'
    $log = Join-Path $resultsPath 'nordvpn-sign-in-entry.log'
    & $python $preflight (Resolve-Path -LiteralPath $NordVPNPackage).Path 2>&1 |
        Out-File -LiteralPath $log -Encoding utf8
    if ($LASTEXITCODE -ne 0) {
        throw "NordVPN could not open the vendor sign-in page in IGA. See $log"
    }
    Write-Output "PASS NordVPN sign-in entry ($log)"
}
Write-Output "Isolated test runtime: $runtime"
Write-Output 'Vendor NordVPN sign-in and egress verification are still required.'
