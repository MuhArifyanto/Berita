# 📰 Berita Kini — Pemantauan Bencana Alam Indonesia (UAS Automation Systems)

Project **News Article Scraper & Organizer — Berita Bencana Alam** yang merupakan pengembangan langsung dari **project UTS (`detik.com` Berita Bencana Alam)** dengan mengintegrasikan **frontend Angular 21** (*Berita Kini*) dan **backend & engine otomasi Python (FastAPI)** sesuai ketentuan **UAS Automation Systems — Universitas Pelita Bangsa (TA 2026/2027, Dosen: Anggi Muhammad Rifa’i, M.Kom)**.

<img width="1353" height="595" alt="portal_berita" src="https://github.com/user-attachments/assets/fe6b0c0a-cede-4ab6-bd11-0a667227f9a0" />

---

## 👥 Anggota Kelompok

| No | Nama | NIM | Kelas | Peran Utama |
|---|---|---|---|---|
| 1 | *[Isi Nama Anggota 1]* | *[Isi NIM]* | *[Isi Kelas]* | *[Contoh: Backend, Scraper & Pipeline]* |
| 2 | *[Isi Nama Anggota 2]* | *[Isi NIM]* | *[Isi Kelas]* | *[Contoh: SQLite, Excel & Google Sheets]* |
| 3 | *[Isi Nama Anggota 3]* | *[Isi NIM]* | *[Isi Kelas]* | *[Contoh: Frontend Angular, OCR/VLM & Dokumentasi]* |

---

## ✨ Arsitektur Hybrid & Integrasi Wajib

| Komponen / Chapter | Implementasi | File |
|---|---|---|
| **UTS — Scraping & Preprocessing** | Pengembangan langsung scraper **`detik.com/indeks`** (HTML BeautifulSoup) + **13 RSS resmi** (CNN Indonesia, Antara News, CNBC Indonesia) dengan `defusedxml`, filter ketat word-boundary **kata kunci bencana alam UTS** (`banjir`, `longsor`, `gempa`, `tsunami`, `erupsi`, `letusan`, `puting beliung`, `kekeringan`, `karhutla`, `kebakaran hutan`, `likuefaksi`, `abrasi`, `bencana`, `bnpb`, `bpbd`, `bmkg`, dll.), klasifikasi 9 jenis bencana, upgrade gambar **HD (`w=1200`)**, deduplikasi, normalisasi tanggal, sentimen, ekstraksi keyword, dan organisasi folder per tanggal/jenis bencana | [scraper.py](modules/scraper.py), [preprocessing.py](modules/preprocessing.py), `data/raw_data.txt`, `data/raw_data.csv`, `data/processed_data.csv`, `data/organized/`, `output/hasil_scraping.csv`, `output/laporan.txt` |
| **UTS — Backup Otomatis** | Online hot-backup SQLite (`sqlite3.backup`), arsip ZIP aman (otomatis mengecualikan `.env` dan file kredensial), rotasi riwayat backup, serta verifikasi integritas (`PRAGMA integrity_check` & `testzip()`) | [database.py](modules/database.py), `backup/database_backup.db`, `backup/backup_data.zip` |
| **Ch. 14 — Excel (`OpenPyXL`)** | Generate `output/laporan.xlsx` (4 sheet: `Ringkasan` ber-rumus `COUNTA`/`COUNTIF`/`AVERAGE` + BarChart & PieChart, `Data Berita`, `Hasil OCR & VLM`, `Log Notifikasi`) dengan sanitasi formula-injection + fungsi membaca kembali Excel | [excel_report.py](modules/excel_report.py) |
| **Ch. 15 — Google Sheets (`gspread`)** | Sinkronisasi 2 arah atomik (overwrite-then-trim): push berita/ringkasan/OCR ke spreadsheet online & tarik keyword alert dari tab `AlertKeywords` ke SQLite (otomatis mode *dry-run* jika belum ada `credentials.json`) | [google_sheets.py](modules/google_sheets.py) |
| **Ch. 16 — SQLite (CRUD & JOIN)** | Skema relasional **10 tabel** (`sources`, `categories`, `articles`, `comments`, `ocr_results`, `subscribers`, `subscriber_categories`, `alert_rules`, `scrape_logs`, `notification_logs`) dengan full CRUD, WAL mode, FK, & multi-table `JOIN` | [database.py](modules/database.py), `database/project.db` |
| **Ch. 20 — Notifikasi Otomatis** | Alert otomatis saat berita baru cocok dengan keyword pantauan (word-boundary regex), digest email HTML via SMTP (Mailtrap/Gmail) + lampiran `laporan.xlsx`, **langganan publik terfilter per topik/keyword (`/langganan`)** + tautan *unsubscribe* satu klik, Telegram Bot API opsional, dan log persisten `output/notification_log.txt` (email tersamarkan) | [notification.py](modules/notification.py), [subscribe.ts](src/app/subscribe/subscribe.ts) |
| **Ch. 22 — Hybrid OCR + Gemini VLM** | **Layer 1 (Wajib OCR Lokal):** OpenCV preprocessing + `pytesseract` (single-pass) → `output/hasil_ocr.txt`. **Layer 2 (Nilai Tambah Cloud):** Google Gemini Vision (`google-genai`) dengan prompt-delimiter & validasi skema ketat untuk membaca **5 infografis bencana alam** (BMKG cuaca ekstrem, gempa Trenggalek, erupsi Semeru, tanah longsor, mitigasi karhutla/BNPB), koreksi typo, perbandingan OCR vs VLM, dan pencocokan berita terkait di SQLite | [ocr.py](modules/ocr.py), `images/sample_01.png`–`sample_05.png` |
| **Keamanan Aplikasi** | Autentikasi `ADMIN_API_KEY` (`X-Admin-Key`, *fail-closed*) pada endpoint admin & OCR/AI, rate limiter, validasi magic-byte upload gambar, sanitasi XSS/header email/formula Excel/XXE, CORS ketat, security headers, dan `anonymize_pii()` | [security.py](modules/security.py), [main.py](main.py) |
| **Nilai Tambah — Automation Studio & Public Share** | Portal berita 2-tier + *scrolling breaking news ticker*, halaman publik `/langganan`, dan dashboard `/studio` (Overview & Analitik, Lab Hybrid OCR vs VLM, Kontrol Pipeline async 7 langkah, Excel/Backup + verifikasi restore, SQLite CRUD & JOIN Explorer, Alert & Google Sheets), serta skrip berbagi gratis 1 port via Cloudflare Tunnel | [studio.ts](src/app/studio/studio.ts), [share_tunnel.ps1](share_tunnel.ps1) |

---

## 📁 Struktur Folder

```text
berita/
├── main.py                    # FastAPI server (port 8000, API + SPA) & CLI runner
├── requirements.txt           # Dependensi Python
├── pyproject.toml             # Konfigurasi pytest & Pyrefly
├── .env.example               # Template konfigurasi (tanpa rahasia)
├── .gitignore                 # Mengabaikan .env, credentials.json, token.json, dll.
├── start.ps1                  # Launcher lokal (FastAPI + Angular dev server)
├── share_tunnel.ps1           # Share publik gratis HTTPS 1 port (Cloudflare Tunnel)
├── modules/                   # Modul Python terintegrasi
│   ├── config.py
│   ├── security.py
│   ├── scraper.py
│   ├── preprocessing.py
│   ├── database.py
│   ├── excel_report.py
│   ├── google_sheets.py
│   ├── notification.py
│   ├── ocr.py
│   └── pipeline.py
├── scripts/
│   ├── generate_samples.py    # Generator 5 gambar infografis demo OCR
│   └── pack_submission.py     # Generator ZIP pengumpulan bersih (audit rahasia otomatis)
├── src/                       # Frontend Angular 21 (Portal, /langganan, /studio)
├── data/                      # raw_data.txt, raw_data.csv, processed_data.csv, organized/
├── database/                  # project.db (khusus berita bencana alam)
├── images/                    # sample_01.png .. sample_05.png (5 infografis bencana alam)
├── output/                    # hasil_scraping.csv, laporan.txt, laporan.xlsx, hasil_ocr.txt, notification_log.txt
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
Variabel penting:
- `ADMIN_API_KEY`: kunci rahasia minimal 16 karakter untuk membuka endpoint admin (`/api/pipeline/*`, `/api/backup/*`, CRUD, unduhan, daftar subscriber, serta endpoint OCR/Ringkas AI yang memanggil Gemini). Masukkan di card **Admin Access** pada halaman `/studio` (disimpan hanya di `sessionStorage`).
- `GEMINI_API_KEY` & `GEMINI_MODEL`: API key Google Gemini untuk Layer 2 VLM & ringkasan AI.
- `GOOGLE_SHEETS_CREDENTIALS_FILE` & `GOOGLE_SHEET_ID`: kredensial Service Account & ID spreadsheet Google Sheets (Ch. 15).
- `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `EMAIL_FROM`: SMTP pengiriman email notifikasi (contoh: Mailtrap Email Sandbox untuk demo aman tanpa risiko blokir akun Gmail).
- `PUBLIC_API_BASE_URL`: base URL untuk tautan *unsubscribe* di dalam email.

> **PENTING:** File `.env`, `credentials.json`, dan `token.json` otomatis diabaikan oleh `.gitignore` dan **tidak pernah disertakan** dalam `backup_data.zip` maupun ZIP pengumpulan UAS.

---

## 🚀 Cara Menjalankan

### 1. Instal Dependensi Python & Node
```powershell
py -m pip install -r requirements.txt
npm install
```
*(Catatan Windows: gunakan perintah `py` bukan `python`. Untuk Layer 1 OCR lokal, Tesseract OCR sudah mendukung `eng`; opsional dapat menambahkan file `ind.traineddata` ke folder `tessdata/` untuk akurasi teks bahasa Indonesia yang lebih tinggi. Jika Tesseract belum terinstal: `winget install --id UB-Mannheim.TesseractOCR`.)*

### 2. Jalankan Pipeline Otomasi (CLI)
```powershell
py main.py --pipeline          # Scrape -> CSV -> SQLite -> Alert -> Excel -> Sheets -> Backup
py main.py --excel             # Buat ulang output/laporan.xlsx
py main.py --sheets            # Sync Google Sheets 2 arah
py main.py --ocr images/sample_01.png --mode hybrid_compare
py main.py --backup            # Backup SQLite & ZIP aman
```

### 3. Jalankan Backend API & Frontend Web
Cara cepat (development 2 server):
```powershell
.\start.ps1
```
Atau manual:
- Terminal 1 (FastAPI di `http://127.0.0.1:8000`, Swagger docs di `/docs`):
  ```powershell
  py main.py --serve
  ```
- Terminal 2 (Angular 21 di `http://localhost:4200`):
  ```powershell
  npm start
  ```

Halaman utama:
- **Portal Berita:** `http://localhost:4200`
- **Langganan Email Publik:** `http://localhost:4200/langganan`
- **Automation Studio (Admin):** `http://localhost:4200/studio`

### 4. Bagikan Sementara Gratis via Cloudflare Tunnel (1 Port, HTTPS)
FastAPI juga melayani hasil build Angular (`dist/berita/browser`) secara langsung di port `8000`:
```powershell
.\share_tunnel.ps1
```
*(Endpoint admin dan OCR/AI Gemini tetap terkunci `ADMIN_API_KEY` saat diakses publik.)*

---

## 🧪 Pengujian & *Packing* Pengumpulan

```powershell
py -m pytest -v
npm run build
npm test
```

Untuk membuat arsip ZIP pengumpulan UAS yang bersih (bebas `.env`, `credentials.json`, `node_modules/`, `dist/`, cache, dan file opsional editor):
```powershell
py scripts/pack_submission.py --dry-run   # Audit tanpa membuat ZIP
py scripts/pack_submission.py             # Buat ZIP pengumpulan siap kumpul
```

---

## 📄 Catatan Etika & Pengumpulan
- Pengambilan data menggunakan indeks publik **`detik.com`** serta RSS resmi publik (CNN Indonesia, Antara News, CNBC Indonesia) dengan `User-Agent` jelas, timeout, dan jeda antar-request — difilter khusus berita bencana alam.
- Gunakan **Samarkan PII** di `/studio` sebelum membuat ZIP akhir bila pernah menyimpan data subscriber sungguhan.
- Jangan sertakan `.env`, API key, password SMTP, atau `credentials.json` saat mengumpulkan tugas ke dosen.
- Lengkapi identitas 3 anggota di atas serta `dokumentasi/laporan_uas.pdf`, `dokumentasi/screenshot/`, dan `dokumentasi/link_video_demo.txt` sebelum pengumpulan.
