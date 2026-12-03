param([string]$OutputDirectory = (Join-Path $PSScriptRoot 'dist'))
$ErrorActionPreference = 'Stop'
Push-Location -LiteralPath $PSScriptRoot
try {
    py -3 -m PyInstaller --noconfirm --onefile --windowed --name HauntedFestivalLauncher --collect-all frida --add-data 'manifest.json;.' --add-data 'patch.js;.' --add-data 'well_fix.js;.' --distpath "$OutputDirectory" --workpath "$PSScriptRoot/build" app.py
    if ($LASTEXITCODE -ne 0) { throw 'Executable build failed.' }
    Copy-Item -LiteralPath "$PSScriptRoot/README.md" -Destination (Join-Path $OutputDirectory 'README.md')
    foreach ($notice in @('LICENSE', 'THIRD_PARTY_NOTICES.txt')) {
        Copy-Item -LiteralPath (Join-Path $PSScriptRoot $notice) -Destination (Join-Path $OutputDirectory $notice)
    }
    Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'third_party') -Destination $OutputDirectory -Recurse -Force
    $hash = Get-FileHash -LiteralPath (Join-Path $OutputDirectory 'HauntedFestivalLauncher.exe') -Algorithm SHA256
    ($hash.Hash.ToLowerInvariant() + '  HauntedFestivalLauncher.exe') | Set-Content -LiteralPath (Join-Path $OutputDirectory 'SHA256.txt') -Encoding ascii
    $hash
} finally {
    Pop-Location
}
