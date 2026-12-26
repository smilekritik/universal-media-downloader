# Optional, per-user import. Only copy the two extension packages, never profile databases.
$ErrorActionPreference = 'Stop'
$chrome = Join-Path $env:LOCALAPPDATA 'Google\Chrome\User Data'
$destination = Join-Path $env:LOCALAPPDATA 'UniversalMediaDownloader\PlayerExtensions'
foreach ($id in 'gighmmpiobklfepjocnamgkkbiglidom','bgnkhhnnamicmpeenaelnjfhikgbkllg') {
    $packages = Get-ChildItem -Path "$chrome\*\Extensions\$id\*\manifest.json" -File |
        Where-Object { $_.Directory.Name -match '^\d+(\.\d+){1,3}_\d+$' } |
        Sort-Object { [version]($_.Directory.Name.Split('_')[0]) } -Descending
    $package = $packages | Select-Object -First 1
    if (!$package) { Write-Warning "Missing Chrome extension $id"; continue }
    $manifest = Get-Content -LiteralPath $package.FullName -Raw -Encoding UTF8 | ConvertFrom-Json
    if ($manifest.manifest_version -ne 3 -or !$manifest.key) { throw "Unsupported package $id" }
    $source = $package.Directory
    $folder = Join-Path $destination "$id\$($source.Name)"
    if (Test-Path -LiteralPath "$folder\manifest.json") {
        Write-Output "Already copied $id $($manifest.version)"
        continue
    }
    New-Item -ItemType Directory -Force -Path $folder | Out-Null
    Get-ChildItem -LiteralPath $source.FullName -Force |
        Where-Object { $_.Name -notin '_metadata', 'manifest.json' } |
        Copy-Item -Destination $folder -Recurse -Force
    Copy-Item -LiteralPath $package.FullName -Destination $folder
    Write-Output "Imported $id $($manifest.version)"
}
