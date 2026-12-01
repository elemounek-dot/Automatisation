# Démonstration complète hors-ligne (PowerShell).
# Usage : .\scripts\demo_simulation.ps1
$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot -Parent)

$env:NET_USERNAME = "admin"
$env:NET_PASSWORD = "Str0ngP@ss"
$env:NET_SECRET = "Str0ngP@ss"

Write-Host "== Tests unitaires et d'intégration ==" -ForegroundColor Cyan
python -m pytest -q

Write-Host "== Pipeline complet sur le lab jumeau ==" -ForegroundColor Cyan
python -m src.main run --simulate
$code = $LASTEXITCODE

Write-Host "== Test de robustesse : SW3-ACC injoignable ==" -ForegroundColor Cyan
python -m src.main run --simulate --simulate-fail SW3-ACC
$partial = $LASTEXITCODE

Write-Host ""
Write-Host "Pipeline nominal : code $code (attendu 0)"
Write-Host "Pipeline degrade : code $partial (attendu 1, les 5 autres equipements traites)"
Write-Host "Rapports : reports\ ; journaux : logs\ ; sauvegardes : backups\"
