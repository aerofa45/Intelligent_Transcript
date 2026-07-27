$ErrorActionPreference = "Stop"

$keyFile = Join-Path $PSScriptRoot "..\api keys.txt"
if (-not (Test-Path -LiteralPath $keyFile)) {
    throw "Missing local API key file: $keyFile"
}

$keyText = Get-Content -LiteralPath $keyFile -Raw
$youtubeKey = [regex]::Match($keyText, "AIza[0-9A-Za-z_-]{30,}")
if (-not $youtubeKey.Success) {
    throw "No YouTube API key was found in api keys.txt"
}

try {
    $env:YOUTUBE_API_KEY = $youtubeKey.Value
    docker compose up -d --build
} finally {
    Remove-Item Env:YOUTUBE_API_KEY -ErrorAction SilentlyContinue
}

