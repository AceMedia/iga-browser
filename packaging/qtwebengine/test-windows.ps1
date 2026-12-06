param(
    [Parameter(Mandatory)] [string] $Build,
    [Parameter(Mandatory)] [string] $InstalledRuntime,
    [Parameter(Mandatory)] [string] $UBlockPackage,
    [Parameter(Mandatory)] [string] $ResultsDirectory,
    [string] $NordVPNPackage,
    [string] $QtVersion = '6.11.0',
    [ValidateSet('Release', 'RelWithDebInfo')] [string] $QtConfiguration = 'RelWithDebInfo',
    [string] $QtWheelDirectory,
    [string] $PipPython = 'python'
)

$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'windows-runtime.ps1')
$buildPath = (Resolve-Path -LiteralPath $Build).Path
$installedPath = (Resolve-Path -LiteralPath $InstalledRuntime).Path
$uBlockPath = (Resolve-Path -LiteralPath $UBlockPackage).Path
$browserSource = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '../..')).Path
$resultsPath = (New-Item -ItemType Directory -Path $ResultsDirectory -Force).FullName
$runtime = Join-Path $resultsPath ('runtime-' + [guid]::NewGuid().ToString('N'))

if (-not (Test-Path -LiteralPath (Join-Path $installedPath 'python.exe') -PathType Leaf)) {
    throw 'The installed runtime directory must contain python.exe.'
}
if (-not (Test-Path -LiteralPath (Join-Path $uBlockPath 'manifest.json') -PathType Leaf)) {
    throw 'The uBlock Origin Lite directory must contain an unpacked extension.'
}
Copy-Item -LiteralPath $installedPath -Destination $runtime -Recurse
$python = Join-Path $runtime 'python.exe'
$runtimeVersion = & $python -c 'from PyQt6.QtCore import qVersion; print(qVersion())'
if ($LASTEXITCODE -ne 0) { throw 'Could not read the copied IGA runtime Qt version.' }
if ($runtimeVersion -ne $QtVersion) {
    if (-not $QtWheelDirectory) {
        throw "The copied IGA runtime uses Qt $runtimeVersion. Provide wheels for Qt $QtVersion."
    }
    $wheelDirectory = (Resolve-Path -LiteralPath $QtWheelDirectory).Path
    $wheelStage = Join-Path $runtime 'qt-wheel-stage'
    $installArgs = @(
        '--no-index', '--no-deps', '--only-binary=:all:', '--find-links', $wheelDirectory,
        '--target', $wheelStage, "PyQt6-Qt6==$QtVersion", "PyQt6-WebEngine-Qt6==$QtVersion"
    )
    & $PipPython -m pip install @installArgs
    if ($LASTEXITCODE -ne 0) { throw 'Could not stage the Qt runtime wheels for compatibility testing.' }

    $runtimeRoot = (Resolve-Path -LiteralPath $runtime).Path.TrimEnd('\') + '\'
    $qt = (Resolve-Path -LiteralPath (Join-Path $runtime 'packages/PyQt6/Qt6')).Path
    $matchingQt = (Resolve-Path -LiteralPath (Join-Path $wheelStage 'PyQt6/Qt6')).Path
    foreach ($directory in $qt, $matchingQt) {
        if (-not $directory.StartsWith($runtimeRoot, [StringComparison]::OrdinalIgnoreCase)) {
            throw 'A Qt wheel directory resolved outside the disposable test runtime.'
        }
    }
    Move-Item -LiteralPath $qt -Destination (Join-Path $runtime 'original-Qt6')
    Move-Item -LiteralPath $matchingQt -Destination $qt
}
Install-IgaQtWebEngine -Build $buildPath -Runtime $runtime -QtVersion $QtVersion -Configuration $QtConfiguration

function Invoke-Fixture([string[]] $FixtureArguments, [string] $Log) {
    # Windows PowerShell can treat Qt warnings on stderr as script errors.
    $ErrorActionPreference = 'Continue'
    & $python @FixtureArguments 2>&1 | ForEach-Object { [string] $_ } |
        Out-File -LiteralPath $Log -Encoding utf8
    return $LASTEXITCODE
}

$fixture = Join-Path $browserSource 'tests/fixtures/native_extension_network.py'
$checks = @(
    @{ Name = 'extension-install-and-restart'; Arguments = @((Join-Path $browserSource 'tests/fixtures/native_extensions_smoke.py')) },
    @{ Name = 'extension-sign-in-callback'; Arguments = @((Join-Path $browserSource 'tests/fixtures/native_extension_auth.py')) },
    @{ Name = 'manifest-v3-request-rules'; Arguments = @($fixture, 'dnr') },
    @{ Name = 'ublock-origin-lite'; Arguments = @($fixture, 'dnr', $uBlockPath) },
    @{ Name = 'ublock-origin-lite-popup'; Arguments = @((Join-Path $browserSource 'tests/fixtures/native_ublock_popup.py'), $uBlockPath) },
    @{ Name = 'authenticated-profile-proxy'; Arguments = @($fixture, 'proxy') }
)
$failed = @()
foreach ($check in $checks) {
    $log = Join-Path $resultsPath ($check.Name + '.log')
    if ((Invoke-Fixture $check.Arguments $log) -ne 0) {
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
    $arguments = @($preflight, (Resolve-Path -LiteralPath $NordVPNPackage).Path)
    if ((Invoke-Fixture $arguments $log) -ne 0) {
        throw "NordVPN could not open the vendor sign-in page in IGA. See $log"
    }
    Write-Output "PASS NordVPN sign-in entry ($log)"
}
Write-Output "Isolated test runtime: $runtime"
Write-Output 'Vendor NordVPN sign-in and egress verification are still required.'
