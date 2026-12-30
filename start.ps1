# Launcher 1-klik Berita Kini (Backend Python FastAPI + Frontend Angular 21)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path

Write-Host "=====================================================" -ForegroundColor Cyan
Write-Host "  Berita Kini - UAS Automation Systems Launcher" -ForegroundColor Cyan
Write-Host "=====================================================" -ForegroundColor Cyan

if (-not (Test-Path "$root\.env")) {
    Write-Host "[INFO] File .env belum ada, menyalin dari .env.example..." -ForegroundColor Yellow
    Copy-Item "$root\.env.example" "$root\.env"
}

Write-Host "[1/2] Menjalankan Backend Python FastAPI (http://127.0.0.1:8000)..." -ForegroundColor Green
Start-Process powershell -ArgumentList "-NoExit", "-Command", "Set-Location '$root'; py main.py --serve"

Start-Sleep -Seconds 2

Write-Host "[2/2] Menjalankan Frontend Angular 21 (http://localhost:4200)..." -ForegroundColor Green
Start-Process powershell -ArgumentList "-NoExit", "-Command", "Set-Location '$root'; npm start"

Write-Host ""
Write-Host "Portal Berita     : http://localhost:4200" -ForegroundColor Cyan
Write-Host "Automation Studio : http://localhost:4200/studio" -ForegroundColor Cyan
Write-Host "Swagger API Docs  : http://127.0.0.1:8000/docs" -ForegroundColor Cyan
Write-Host "Catatan: Salin ADMIN_API_KEY dari file .env untuk membuka Mode Admin di /studio." -ForegroundColor Yellow
