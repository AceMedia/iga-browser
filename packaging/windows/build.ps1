$ErrorActionPreference = "Stop"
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
Assert-Command "IGA version"
$minor = $version.Split('.')[0..1] -join ''
New-Item -ItemType Directory -Force $payload, $dist | Out-Null
Invoke-WebRequest -Uri "https://www.python.org/ftp/python/$version/python-$version-embed-amd64.zip" -OutFile $archive
Expand-Archive -Path $archive -DestinationPath $runtime -Force
$wheel = Get-ChildItem "$dist/*.whl" | Select-Object -First 1
if (!$wheel) { throw "Build the IGA wheel first." }
python -m pip install --only-binary=:all: --target "$runtime/packages" $wheel.FullName
Assert-Command "Bundled Python dependencies"
@("python$minor.zip", ".", "packages") | Set-Content -Encoding ascii "$runtime/python$minor._pth"
Copy-Item "$root/launcher.py" "$runtime/launcher.py"
Copy-Item "$root/LICENSE" "$payload/LICENSE.txt"
Copy-Item "$root/THIRD_PARTY_NOTICES.md" "$payload/THIRD_PARTY_NOTICES.md"

$vswhere = "${env:ProgramFiles(x86)}/Microsoft Visual Studio/Installer/vswhere.exe"
$installation = & $vswhere -latest -products '*' -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath
if (!$installation) { throw "Visual C++ x64 compiler not found." }
$cmd = Join-Path $root "build/iga-launcher-build.cmd"
@(
    "@echo off",
    "call `"$installation\VC\Auxiliary\Build\vcvars64.bat`" || exit /b 1",
    "pushd `"$PSScriptRoot`" || exit /b 1",
    "rc /nologo /fo `"$root\build\iga-icon.res`" launcher.rc || exit /b 1",
    "cl /nologo /O2 /MT /W4 /Fo:`"$root\build\iga-launcher.obj`" /Fe:`"$payload\IGA.exe`" `"$PSScriptRoot\launcher.c`" `"$root\build\iga-icon.res`" user32.lib /link /SUBSYSTEM:WINDOWS"
) | Set-Content -Encoding ascii $cmd
cmd.exe /d /c $cmd
Assert-Command "Windows launcher build"

$iscc = "${env:ProgramFiles(x86)}/Inno Setup 6/ISCC.exe"
if (!(Test-Path $iscc)) { throw "Install Inno Setup 6.6 or later before building." }
$compiler = [System.Diagnostics.FileVersionInfo]::GetVersionInfo($iscc)
if ([version]::new($compiler.FileMajorPart, $compiler.FileMinorPart) -lt [version]"6.6") {
    throw "Inno Setup 6.6 or later is required for light and dark setup styles."
}
& $iscc "/DIGAversion=$appVersion" "/DPayload=$payload" "/O$dist" "$PSScriptRoot/IGA.iss"
Assert-Command "Inno Setup"
