$ErrorActionPreference = "Stop"
$root = (Resolve-Path "$PSScriptRoot/../..").Path
$project = Join-Path $PSScriptRoot "addon-host/AddonHost.csproj"
$dist = Join-Path $root "dist"
$published = Join-Path $root "build/addon-host"
$notices = Join-Path $published "notices"
New-Item -ItemType Directory -Force $dist, $published, $notices | Out-Null
dotnet publish $project --configuration Release --runtime win-x64 --self-contained true -p:PublishSingleFile=true -p:IncludeNativeLibrariesForSelfExtract=true -p:EnableCompressionInSingleFile=true --output $published
if ($LASTEXITCODE -ne 0) { throw "Could not build the Windows add-on host." }
Copy-Item "$published/AddonHost.exe" "$dist/IGA-AddonHost-windows-x64.exe"

$assets = Get-Content -Raw "$PSScriptRoot/addon-host/obj/project.assets.json" | ConvertFrom-Json -AsHashtable
$packages = @($assets.libraries.Keys | Where-Object { $_ -like "Microsoft.Web.WebView2/*" })
foreach ($framework in $assets.project.frameworks.Values) {
    foreach ($dependency in $framework.downloadDependencies) {
        if ($dependency.name -match "^Microsoft\.(NETCore|WindowsDesktop)\.App\.Runtime\.win-x64$") {
            $version = ($dependency.version.TrimStart("[") -split ",", 2)[0]
            $packages += "$($dependency.name)/$version"
        }
    }
}
foreach ($package in $packages) {
    $packageDir = $assets.packageFolders.Keys | ForEach-Object { Join-Path $_ $package.ToLowerInvariant() } |
        Where-Object { Test-Path -LiteralPath $_ } | Select-Object -First 1
    if (!$packageDir) { throw "Could not locate notices for $package." }
    $files = @(Get-ChildItem -LiteralPath $packageDir -File |
        Where-Object { $_.Name -match "^(LICENSE|NOTICE|THIRD-PARTY-NOTICES)(\.TXT)?$" })
    if (!$files.Count) { throw "The package $package did not contain its licence." }
    foreach ($file in $files) {
        $name = ($package -replace "/", "-") + "-" + $file.Name
        Copy-Item -LiteralPath $file.FullName -Destination (Join-Path $notices $name)
    }
}
Compress-Archive -Path "$notices/*" -DestinationPath "$dist/IGA-AddonHost-notices.zip" -Force
