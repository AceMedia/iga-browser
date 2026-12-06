function Get-IgaQtWebEngineFiles($BuildPath, $QtVersion, $Configuration) {

    $chromium = Join-Path $buildPath "src/core/$Configuration/AMD64"
    $files = [ordered]@{}
    foreach ($name in 'Qt6WebEngineCore.dll', 'Qt6WebEngineWidgets.dll', 'Qt6WebEngineQuick.dll',
                      'Qt6WebEngineQuickDelegatesQml.dll', 'QtWebEngineProcess.exe') {
        $files["bin/$name"] = Join-Path $buildPath "bin/$name"
    }
    foreach ($name in 'v8_context_snapshot.bin', 'qtwebengine_resources.pak',
                      'qtwebengine_resources_100p.pak', 'qtwebengine_resources_200p.pak',
                      'qtwebengine_devtools_resources.pak') {
        $files["resources/$name"] = Join-Path $chromium $name
    }
    foreach ($name in 'QtWebEngine/qtwebenginequickplugin.dll',
                      'QtWebEngine/ControlsDelegates/qtwebenginequickdelegatesplugin.dll') {
        $files["qml/$name"] = Join-Path $buildPath "qml/$name"
    }
    $releaseResources = Join-Path $buildPath 'src/core/Release/AMD64'
    $resourcePaths = @($chromium, $releaseResources) | Select-Object -Unique
    $icu = $resourcePaths | ForEach-Object { Join-Path $_ 'icudtl.dat' } |
        Where-Object { Test-Path -LiteralPath $_ -PathType Leaf } | Select-Object -First 1
    $locales = $resourcePaths | ForEach-Object { Join-Path $_ 'qtwebengine_locales' } |
        Where-Object { Test-Path -LiteralPath (Join-Path $_ 'en-US.pak') -PathType Leaf } |
        Select-Object -First 1
    if (-not $icu -or -not $locales) {
        throw 'The Qt build did not produce matching WebEngine ICU data and locales.'
    }
    $files['resources/icudtl.dat'] = $icu
    foreach ($file in Get-ChildItem -LiteralPath $locales -File -Filter '*.pak') {
        $files["translations/qtwebengine_locales/$($file.Name)"] = $file.FullName
    }
    foreach ($item in $files.GetEnumerator()) {
        if (-not (Test-Path -LiteralPath $item.Value -PathType Leaf)) {
            throw "Missing matching Qt WebEngine build artifact: $($item.Value)"
        }
    }
    $coreVersionInfo = (Get-Item -LiteralPath $files['bin/Qt6WebEngineCore.dll']).VersionInfo
    $coreVersion = "$($coreVersionInfo.FileMajorPart).$($coreVersionInfo.FileMinorPart).$($coreVersionInfo.FileBuildPart)"
    if ($coreVersion -ne $QtVersion) {
        throw "Compiled Qt WebEngine reports version $coreVersion, expected $QtVersion."
    }
    return $files
}

function Install-IgaQtWebEngine {
    param(
        [Parameter(Mandatory)] [string] $Build,
        [Parameter(Mandatory)] [string] $Runtime,
        [Parameter(Mandatory)] [string] $QtVersion,
        [ValidateSet('Release', 'RelWithDebInfo')] [string] $Configuration = 'RelWithDebInfo'
    )

    $buildPath = (Resolve-Path -LiteralPath $Build).Path
    $runtimePath = (Resolve-Path -LiteralPath $Runtime).Path
    $python = Join-Path $runtimePath 'python.exe'
    $qt = Join-Path $runtimePath 'packages/PyQt6/Qt6'
    $runtimeVersion = & $python -c 'from PyQt6.QtCore import qVersion; print(qVersion())'
    if ($LASTEXITCODE -ne 0 -or $runtimeVersion -ne $QtVersion) {
        throw "Patch build targets Qt $QtVersion, but the IGA runtime reports Qt $runtimeVersion."
    }

    $files = Get-IgaQtWebEngineFiles $buildPath $QtVersion $Configuration
    $manifest = Join-Path $buildPath 'iga-qtwebengine.json'
    if (Test-Path -LiteralPath $manifest -PathType Leaf) {
        $record = Get-Content -LiteralPath $manifest -Raw | ConvertFrom-Json -AsHashtable
        if ($record.format -ne 1 -or $record.qt -ne $QtVersion -or $record.configuration -ne $Configuration -or
            $record.sha256.Count -ne $files.Count) {
            throw 'The archived WebEngine manifest does not match the package build.'
        }
        foreach ($item in $files.GetEnumerator()) {
            if ((Get-FileHash -LiteralPath $item.Value -Algorithm SHA256).Hash -ne $record.sha256[$item.Key]) {
                throw "The archived WebEngine file failed its SHA-256 check: $($item.Key)"
            }
        }
    }

    foreach ($item in $files.GetEnumerator()) {
        $destination = Join-Path $qt $item.Key
        New-Item -ItemType Directory -Path (Split-Path -Parent $destination) -Force | Out-Null
        Copy-Item -LiteralPath $item.Value -Destination $destination -Force
    }
    & $python -c 'from PyQt6.QtWebEngineWidgets import QWebEngineView; from PyQt6.QtWebEngineCore import qWebEngineChromiumVersion; print(qWebEngineChromiumVersion())'
    if ($LASTEXITCODE -ne 0) {
        throw 'IGA could not load the patched WebEngine Qt bindings.'
    }
}
