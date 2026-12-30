# Share Berita Kini via Cloudflare Tunnel (Gratis, 1 Port, HTTPS)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root

Write-Host "==========================================================" -ForegroundColor Cyan
Write-Host "  Berita Kini - Share Gratis via Cloudflare Tunnel" -ForegroundColor Cyan
Write-Host "==========================================================" -ForegroundColor Cyan

# 1. Cek cloudflared
if (-not (Get-Command cloudflared -ErrorAction SilentlyContinue)) {
    Write-Host "[ERROR] cloudflared belum terinstal." -ForegroundColor Red
    Write-Host "Instal sekali saja dengan perintah:" -ForegroundColor Yellow
    Write-Host "  winget install --id Cloudflare.cloudflared" -ForegroundColor White
    exit 1
}

# 2. Build Angular production (apiBaseUrl = '/api', 1 origin tanpa CORS!)
Write-Host "[1/3] Membangun frontend Angular production..." -ForegroundColor Green
npm run build
if ($LASTEXITCODE -ne 0) {
    Write-Host "[ERROR] npm run build gagal." -ForegroundColor Red
    exit 1
}

# 3. Pastikan FastAPI berjalan di 127.0.0.1:8000 (melayani UI + /api/*)
Write-Host "[2/3] Menyalakan FastAPI di http://127.0.0.1:8000 ..." -ForegroundColor Green
Start-Process powershell -ArgumentList "-NoExit", "-Command", "Set-Location '$root'; py main.py --serve"
Start-Sleep -Seconds 3

# 4. Buka HTTPS tunnel sementara gratis
Write-Host "[3/3] Membuka Cloudflare Tunnel (salin URL https://*.trycloudflare.com yang muncul)..." -ForegroundColor Green
Write-Host "Catatan: endpoint admin & Gemini OCR/AI tetap terkunci ADMIN_API_KEY." -ForegroundColor Yellow
Write-Host "Tekan Ctrl+C untuk menutup akses publik kapan saja." -ForegroundColor Yellow
cloudflared tunnel --url http://127.0.0.1:8000 --protocol http2
