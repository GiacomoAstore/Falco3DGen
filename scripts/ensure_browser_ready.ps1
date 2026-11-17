# scripts/ensure_browser_ready.ps1
# Wrapper PowerShell per launch_chrome.js
$ErrorActionPreference = "Stop"
$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Definition
$jsScript = Join-Path $scriptDir "launch_chrome.js"

if (Test-Path $jsScript) {
    node $jsScript
    if ($LASTEXITCODE -ne 0) {
        exit $LASTEXITCODE
    }
} else {
    Write-Error "Script launch_chrome.js non trovato in $scriptDir"
    exit 1
}
