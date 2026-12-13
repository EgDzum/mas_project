param([ValidateSet("check","start","stop")][string]$Mode="check")
$ErrorActionPreference="Stop"
function Invoke-StudyCompose {
    & docker compose @args
    if ($LASTEXITCODE -ne 0) { throw "Docker Compose failed: $LASTEXITCODE" }
}
Push-Location $PSScriptRoot
$previous=$env:HEL_SESSION_KEY
$env:HEL_SESSION_KEY="offline"
try {
    if ($Mode -eq "stop") { Invoke-StudyCompose down; return }
    Invoke-StudyCompose version
    $dir=if ($env:HEL_PACKAGES) { $env:HEL_PACKAGES } else { "." }
    foreach ($archive in "submission-v1.0.0.zip","valhalla-hel-3.9.3.zip") {
        if (!(Test-Path -LiteralPath (Join-Path $dir $archive) -PathType Leaf)) { throw "Missing $archive" }
    }
    Invoke-StudyCompose build studio
    Invoke-StudyCompose run --rm -T prepare
    Invoke-StudyCompose up -d --wait valhalla
    if ($Mode -eq "check") {
        Invoke-StudyCompose run --rm -T --no-deps studio python /entry.py check
        Invoke-StudyCompose run --rm -T --no-deps studio python -m unittest tests.integration_routing.LiveRoutingTests.test_pilot_routes
        Invoke-StudyCompose run --rm -T --no-deps studio python research_ui/test_engine.py
    } else {
        $env:HEL_SESSION_KEY=$env:OPENROUTER_API_KEY
        if (!$env:HEL_SESSION_KEY) {
            $secret=Read-Host "OpenRouter API key" -AsSecureString
            $env:HEL_SESSION_KEY=[System.Net.NetworkCredential]::new("",$secret).Password
            $secret.Dispose()
        }
        if (!$env:HEL_SESSION_KEY) { throw "Missing OpenRouter API key" }
    }
    Invoke-StudyCompose up --no-build --no-deps --force-recreate -d --wait studio
    $port=if ($env:HEL_PORT) { $env:HEL_PORT } else { 8501 }
    Write-Host "Helsinki Studio ($Mode): http://127.0.0.1:$port"
} finally {
    $env:HEL_SESSION_KEY=$previous
    Pop-Location
}
