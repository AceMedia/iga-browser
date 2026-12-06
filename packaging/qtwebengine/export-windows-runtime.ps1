param(
    [Parameter(Mandatory)] [string] $Build,
    [Parameter(Mandatory)] [string] $Destination,
    [Parameter(Mandatory)] [string] $QtVersion,
    [ValidateSet('Release', 'RelWithDebInfo')] [string] $Configuration = 'RelWithDebInfo',
    [Parameter(Mandatory)] [ValidatePattern('^[0-9a-fA-F]{64}$')] [string] $ExpectedWebEngineSha256
)

$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'windows-runtime.ps1')
$buildPath = (Resolve-Path -LiteralPath $Build).Path
$destinationPath = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Destination)
if (Test-Path -LiteralPath $destinationPath) { throw "Choose a new archive directory: $destinationPath" }
$files = Get-IgaQtWebEngineFiles $buildPath $QtVersion $Configuration
if ((Get-FileHash -LiteralPath $files['bin/Qt6WebEngineCore.dll'] -Algorithm SHA256).Hash -ne $ExpectedWebEngineSha256) {
    throw 'The build directory differs from the verified engine binary.'
}

$staging = New-Item -ItemType Directory -Path (Split-Path -Parent $destinationPath) -Name ([guid]::NewGuid().ToString('N'))
$hashes = [ordered]@{}
foreach ($item in $files.GetEnumerator()) {
    $relative = [IO.Path]::GetRelativePath($buildPath, $item.Value)
    $target = Join-Path $staging.FullName $relative
    New-Item -ItemType Directory -Path (Split-Path -Parent $target) -Force | Out-Null
    Copy-Item -LiteralPath $item.Value -Destination $target
    $hashes[$item.Key] = (Get-FileHash -LiteralPath $target -Algorithm SHA256).Hash
}
if ($hashes['bin/Qt6WebEngineCore.dll'] -ne $ExpectedWebEngineSha256) {
    throw "The archive's engine differs from the verified binary. Temporary files are in $($staging.FullName)."
}
@{ format = 1; qt = $QtVersion; configuration = $Configuration; sha256 = $hashes } |
    ConvertTo-Json -Depth 3 | Set-Content -LiteralPath (Join-Path $staging.FullName 'iga-qtwebengine.json') -Encoding utf8NoBOM
[IO.Directory]::Move($staging.FullName, $destinationPath)
Write-Output "Archived the verified Qt $QtVersion engine at $destinationPath"
