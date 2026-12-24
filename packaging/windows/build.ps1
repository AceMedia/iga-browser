param(
    [string] $QtWebEngineBuild,
    [string] $QtVersion,
    [ValidateSet('Release', 'RelWithDebInfo')] [string] $QtConfiguration = 'RelWithDebInfo',
    # Payload stops before Inno Setup so IGA.exe can be signed; Installer packs an existing payload.
    [ValidateSet('All', 'Payload', 'Installer')] [string] $Stage = 'All',
    # A pip requirements file with hashes. The runtime then contains exactly those wheels.
    [string] $Lock,
    [string] $InnoCompiler = "${env:ProgramFiles(x86)}/Inno Setup 6/ISCC.exe"
)

$ErrorActionPreference = "Stop"
if ([bool]$QtWebEngineBuild -ne [bool]$QtVersion) {
    throw 'Specify both the patched Qt WebEngine build directory and its Qt version.'
}
if ($Stage -ne 'Payload') {
    if (!(Test-Path -LiteralPath $InnoCompiler -PathType Leaf)) {
        throw 'Install Inno Setup 6.6 or later, or pass the path to ISCC.exe.'
    }
    $iscc = (Resolve-Path -LiteralPath $InnoCompiler).Path
}
function Assert-Command([string]$Name) {
    if ($LASTEXITCODE -ne 0) { throw "$Name exited with code $LASTEXITCODE" }
}

$root = (Resolve-Path "$PSScriptRoot/../..").Path
$dist = Join-Path $root "dist"
$payload = Join-Path $root "build/windows-payload"
$runtime = Join-Path $payload "runtime"
$archive = Join-Path $root "build/python-embedded.zip"
$version = python -c "import platform; print(platform.python_version())"
Assert-Command "Python version"
$appVersion = python -c "import tomllib; print(tomllib.load(open('pyproject.toml','rb'))['project']['version'])"
Assert-Command "IGA package version"
$releaseVersion = python -c "from iga_browser.updates import CURRENT; print(CURRENT.removeprefix('v'))"
Assert-Command "IGA release version"
$minor = $version.Split('.')[0..1] -join ''
if ($Lock -and $QtWebEngineBuild) {
    # The engine replaces files from these two wheels, so the lock must pin the Qt it was built against.
    foreach ($name in 'PyQt6-Qt6', 'PyQt6-WebEngine-Qt6') {
        if (!(Select-String -LiteralPath $Lock -Pattern "^$name==$([regex]::Escape($QtVersion)) " -Quiet)) {
            throw "The dependency lock does not pin $name $QtVersion, which the Qt WebEngine build needs."
        }
    }
}
if ($Stage -eq 'Installer' -and !(Test-Path -LiteralPath (Join-Path $payload 'IGA.exe') -PathType Leaf)) {
    throw 'Build the payload stage first.'
}
if ($Stage -ne 'Installer') {
New-Item -ItemType Directory -Force $payload, $dist | Out-Null
Invoke-WebRequest -Uri "https://www.python.org/ftp/python/$version/python-$version-embed-amd64.zip" -OutFile $archive
Expand-Archive -Path $archive -DestinationPath $runtime -Force
$wheel = Get-ChildItem "$dist/*.whl" | Select-Object -First 1
if (!$wheel) { throw "Build the IGA wheel first." }
$runtimeDependencies = @($wheel.FullName)
if ($QtWebEngineBuild) {
    $runtimeDependencies += @("PyQt6-Qt6==$QtVersion", "PyQt6-WebEngine-Qt6==$QtVersion")
}
if ($Lock) {
    python -m pip install --only-binary=:all: --no-deps --require-hashes --target "$runtime/packages" -r $Lock
    Assert-Command "Locked Python dependencies"
    python -m pip install --no-deps --no-index --target "$runtime/packages" $wheel.FullName
} else {
    python -m pip install --only-binary=:all: --target "$runtime/packages" @runtimeDependencies
}
Assert-Command "Bundled Python dependencies"
@("python$minor.zip", ".", "packages") | Set-Content -Encoding ascii "$runtime/python$minor._pth"
if ($QtWebEngineBuild) {
    $engineSource = Join-Path $root 'packaging/qtwebengine'
    . (Join-Path $engineSource 'windows-runtime.ps1')
    Install-IgaQtWebEngine -Build $QtWebEngineBuild -Runtime $runtime -QtVersion $QtVersion -Configuration $QtConfiguration
    $engineNotes = New-Item -ItemType Directory -Path (Join-Path $runtime 'qtwebengine-source') -Force
    Copy-Item -LiteralPath (Join-Path $engineSource 'README.md') -Destination $engineNotes.FullName
    Get-ChildItem -LiteralPath $engineSource -Filter '*.patch' -File |
        Copy-Item -Destination $engineNotes.FullName
}
Copy-Item "$root/launcher.py" "$runtime/launcher.py"
Copy-Item "$root/LICENSE" "$payload/LICENSE.txt"
Copy-Item "$root/THIRD_PARTY_NOTICES.md" "$payload/THIRD_PARTY_NOTICES.md"

$vswhere = "${env:ProgramFiles(x86)}/Microsoft Visual Studio/Installer/vswhere.exe"
$installation = & $vswhere -latest -products '*' -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath
if (!$installation) { throw "Visual C++ x64 compiler not found." }
$versionNumbers = (@($appVersion.Split('.')) + 0, 0, 0, 0)[0..3] -join ','
$cmd = Join-Path $root "build/iga-launcher-build.cmd"
@(
    "@echo off",
    "call `"$installation\VC\Auxiliary\Build\vcvars64.bat`" || exit /b 1",
    "pushd `"$PSScriptRoot`" || exit /b 1",
    "rc /nologo /dIGA_VERSION_TEXT=\`"$releaseVersion\`" /dIGA_VERSION_NUMBERS=$versionNumbers /fo `"$root\build\iga-icon.res`" launcher.rc || exit /b 1",
    "cl /nologo /O2 /MT /W4 /Fo:`"$root\build\iga-launcher.obj`" /Fe:`"$payload\IGA.exe`" `"$PSScriptRoot\launcher.c`" `"$root\build\iga-icon.res`" user32.lib /link /SUBSYSTEM:WINDOWS"
) | Set-Content -Encoding ascii $cmd
cmd.exe /d /c $cmd
Assert-Command "Windows launcher build"
}
if ($Stage -eq 'Payload') { return }

& $iscc "/DIGAversion=$releaseVersion" "/DIGANumericVersion=$appVersion" "/DPayload=$payload" "/O$dist" "$PSScriptRoot/IGA.iss"
Assert-Command "Inno Setup"
