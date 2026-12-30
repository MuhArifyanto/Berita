# 📰 Berita Kini — Portal Berita & Automation Studio (UAS Automation Systems)

Project **News Article Scraper & Organizer** terintegrasi penuh yang menggabungkan **frontend Angular 21** (*Berita Kini*) dengan **backend & engine otomasi Python (FastAPI)** sesuai ketentuan **UAS Automation Systems — Universitas Pelita Bangsa (TA 2026/2027)**.

---

## ✨ Arsitektur Hybrid & Integrasi Wajib

| Komponen / Chapter | Implementasi | File |
|---|---|---|
| **UTS — Scraping & Preprocessing** | Ambil berita multi-sumber RSS resmi (CNN Indonesia, Antara News, CNBC Indonesia + fallback API publik), validasi URL, bersihkan HTML, deduplikasi, normalisasi tanggal, klasifikasi kategori, sentimen, ekstraksi keyword, organisasi folder per tanggal/kategori | [scraper.py](modules/scraper.py), [preprocessing.py](modules/preprocessing.py), `data/raw_data.csv`, `data/processed_data.csv`, `data/organized/` |
| **UTS — Backup Otomatis** | Online hot-backup SQLite (`sqlite3.backup`) & arsip ZIP aman (otomatis mengecualikan `.env` dan file kredensial) | [database.py](modules/database.py), `backup/database_backup.db`, `backup/backup_data.zip` |
| **Ch. 14 — Excel (`OpenPyXL`)** | Generate `output/laporan.xlsx` (4 sheet: `Ringkasan` ber-rumus `COUNTA`/`COUNTIF`/`AVERAGE` + BarChart & PieChart, `Data Berita`, `Hasil OCR & VLM`, `Log Notifikasi`) + fungsi membaca kembali Excel | [excel_report.py](modules/excel_report.py) |
| **Ch. 15 — Google Sheets (`gspread`)** | Sinkronisasi 2 arah: push berita/ringkasan/OCR ke spreadsheet online & tarik keyword alert dari tab `AlertKeywords` ke SQLite (otomatis mode *dry-run* jika belum ada `credentials.json`) | [google_sheets.py](modules/google_sheets.py) |
| **Ch. 16 — SQLite (CRUD & JOIN)** | Skema relasional 9 tabel (`sources`, `categories`, `articles`, `comments`, `ocr_results`, `subscribers`, `alert_rules`, `scrape_logs`, `notification_logs`) dengan full CRUD & multi-table `JOIN` | [database.py](modules/database.py), `database/project.db` |
| **Ch. 20 — Notifikasi Otomatis** | Alert otomatis saat berita baru cocok dengan keyword pantauan, digest email HTML via SMTP (+ lampiran `laporan.xlsx`), Telegram Bot API, dan log persisten `output/notification_log.txt` | [notification.py](modules/notification.py) |
| **Ch. 22 — Hybrid OCR + Gemini VLM** | **Layer 1 (Wajib OCR Lokal):** OpenCV preprocessing + `pytesseract` → `output/hasil_ocr.txt`. **Layer 2 (Nilai Tambah Cloud):** Google Gemini Vision (`google-genai`) untuk pembacaan infografis, koreksi typo, output JSON terstruktur, perbandingan OCR vs VLM, dan pencocokan berita terkait di SQLite | [ocr.py](modules/ocr.py), `images/sample_01.png`–`sample_05.png` |
| **Nilai Tambah — Automation Studio** | Halaman `/studio` di Angular 21 berisi Overview & Analitik, Lab Hybrid OCR vs VLM, Kontrol Pipeline/Excel/Backup, SQLite CRUD & JOIN Explorer, serta Manajemen Alert & Google Sheets | [studio.ts](src/app/studio/studio.ts) |

---

## 📁 Struktur Folder

```text
berita/
├── main.py                    # FastAPI server (port 8000) & CLI runner
├── requirements.txt           # Dependensi Python
├── .env.example               # Template konfigurasi (tanpa rahasia)
├── .gitignore                 # Mengabaikan .env, credentials.json, token.json, dll.
├── modules/                   # Modul Python terintegrasi
│   ├── config.py
│   ├── scraper.py
│   ├── preprocessing.py
│   ├── database.py
│   ├── excel_report.py
│   ├── google_sheets.py
│   ├── notification.py
│   ├── ocr.py
│   └── pipeline.py
├── scripts/
│   └── generate_samples.py    # Generator 5 gambar infografis demo OCR
├── src/                       # Frontend Angular 21 (Berita Kini + /studio)
├── data/                      # raw_data.csv, processed_data.csv, organized/
├── database/                  # project.db
├── images/                    # sample_01.png .. sample_05.png
├── output/                    # laporan.xlsx, hasil_ocr.txt, notification_log.txt
├── backup/                    # backup_data.zip, database_backup.db
├── tests/                     # Pengujian otomatis pytest
└── dokumentasi/               # screenshot/, link_video_demo.txt, laporan_uas.pdf
```

---

## 🔐 Konfigurasi Keamanan (`.env`)

Salin `.env.example` menjadi `.env`, lalu isi kredensial lokal Anda:
```powershell
Copy-Item .env.example .env
```
> **PENTING:** File `.env`, `credentials.json`, dan `token.json` otomatis diabaikan oleh `.gitignore` dan **tidak pernah disertakan** dalam `backup_data.zip` maupun berkas pengumpulan UAS.

---

## 🚀 Cara Menjalankan

### 1. Instal Dependensi Python
```powershell
py -m pip install -r requirements.txt
```

Untuk mengaktifkan **Layer 1 OCR lokal (Tesseract)** di Windows:
```powershell
winget install --id UB-Mannheim.TesseractOCR
```
*(Jalankan di terminal biasa dan klik **Yes** pada dialog UAC Windows; setelah selesai, backend otomatis mendeteksi `C:\Program Files\Tesseract-OCR\tesseract.exe`.)*

### 2. Jalankan Pipeline Otomasi (CLI)
```powershell
py main.py --pipeline          # Scrape -> CSV -> SQLite -> Alert -> Excel -> Sheets -> Backup
py main.py --excel             # Buat ulang output/laporan.xlsx
py main.py --sheets            # Sync Google Sheets 2 arah
py main.py --ocr images/sample_01.png --mode hybrid_compare
py main.py --backup            # Backup SQLite & ZIP aman
```

### 3. Jalankan Backend API & Frontend Web
Terminal 1 (Python FastAPI di `http://localhost:8000`, Swagger docs di `/docs`):
```powershell
py main.py --serve
```

Terminal 2 (Angular 21 di `http://localhost:4200`):
```powershell
npm install
npm start
```
Akses **Portal Berita** di `http://localhost:4200` dan **Automation Studio & Hybrid OCR/VLM Lab** di `http://localhost:4200/studio`.

---

## 🧪 Pengujian

```powershell
py -m pytest -v
npm run build
```

---

## 📄 Catatan Etika & Pengumpulan
- Pengambilan data menggunakan RSS resmi publik (CNN Indonesia, Antara News, CNBC Indonesia) dengan `User-Agent` jelas, timeout, dan jeda antar-request.
- Jangan sertakan `.env`, API key, password SMTP, atau `credentials.json` saat mengumpulkan tugas ke dosen.
- Lengkapi `dokumentasi/laporan_uas.pdf`, `dokumentasi/screenshot/`, dan `dokumentasi/link_video_demo.txt` sebelum pengumpulan.
