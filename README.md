# Berita Kini — Pemantauan Bencana Alam Indonesia

**News Article Scraper & Organizer — Berita Bencana Alam** adalah aplikasi web & engine otomasi Python terintegrasi yang merupakan pengembangan langsung dari **project UTS (`detik.com` Berita Bencana Alam)** menuju **UAS Automation Systems — Universitas Pelita Bangsa (Semester Ganjil TA 2026/2027, Dosen: Anggi Muhammad Rifa’i, M.Kom)**.

Aplikasi menggabungkan **frontend Angular 21** (*Berita Kini*) dengan **backend FastAPI (Python)** untuk mengumpulkan, menyaring, mengelompokkan, menyimpan ke database relasional, melaporkan ke Excel & Google Sheets, mengirim notifikasi email otomatis, mengekstrak teks gambar/infografis (Hybrid Tesseract OCR + Gemini VLM), serta membuat backup aman secara otomatis.

---

## Tampilan Aplikasi (Screenshot)

### 1. Beranda Portal & Animated Breaking News Ticker
Ticker berita bencana berjalan di bagian atas, navbar 2-tingkat dengan 10 kategori bencana alam, pencarian global (`Ctrl + K`), serta Hero Carousel beresolusi HD (`w=1200`).

![Beranda Berita Kini Bencana Alam](dokumentasi/screenshot/01_beranda_bencana.png)

### 2. Halaman Kategori Bencana (Contoh: Gempa Bumi)
Filter instan per jenis bencana, pencarian lokal dalam kategori, penanda *featured*, dan paginasi responsif.

![Halaman Kategori Gempa Bumi](dokumentasi/screenshot/02_kategori_gempa.png)

### 3. Halaman Detail Berita, Komentar & Ringkasan AI
Foto artikel HD, metadata sumber & sentimen otomatis, tombol bookmark/share, kotak ringkasan Gemini AI (terkunci admin), serta sidebar Berita Terkait.

![Halaman Detail Berita Bencana](dokumentasi/screenshot/03_detail_berita.png)

### 4. Halaman Langganan Publik (`/langganan`)
Pengunjung umum dapat mendaftar email digest dengan memilih topik bencana dan kata kunci pantauan tertentu, dilengkapi tautan *unsubscribe* sekali klik.

![Halaman Langganan Digest Publik](dokumentasi/screenshot/04_langganan_publik.png)

### 5. Automation Studio & Monitoring (`/studio`)
Dashboard operasional minimalis untuk memantau KPI database, distribusi jenis bencana, analisis sentimen, volume per media, status layanan live (Backend, Tesseract OCR, Gemini VLM, Google Sheets, SMTP Mail), kontrol pipeline 7 langkah, ekspor Excel/Backup, SQLite CRUD & JOIN Explorer, serta Lab Hybrid OCR vs Gemini VLM.

![Dashboard Automation Studio](dokumentasi/screenshot/05_studio_ai.png)

### Contoh Infografis Uji OCR & Gemini VLM (`images/`)
| Sample 01 — Cuaca Ekstrem BMKG | Sample 02 — Gempa Trenggalek | Sample 03 — Erupsi Semeru |
|---|---|---|
| ![Sample 01](images/sample_01.png) | ![Sample 02](images/sample_02.png) | ![Sample 03](images/sample_03.png) |

*(Dua sampel tambahan tersedia di `images/sample_04.png` — Tanah Longsor dan `images/sample_05.png` — Mitigasi Karhutla & BNPB.)*

---

## Anggota Kelompok

| No | Nama | NIM | Kelas | Peran Utama |
|---|---|---|---|---|
| 1 | *[Isi Nama Anggota 1]* | *[Isi NIM]* | *[Isi Kelas]* | *[Contoh: Backend, Scraper & Pipeline]* |
| 2 | *[Isi Nama Anggota 2]* | *[Isi NIM]* | *[Isi Kelas]* | *[Contoh: SQLite, Excel & Google Sheets]* |
| 3 | *[Isi Nama Anggota 3]* | *[Isi NIM]* | *[Isi Kelas]* | *[Contoh: Frontend Angular, OCR/VLM & Dokumentasi]* |

---

## Arsitektur Sistem & Alur Pipeline Terintegrasi

```mermaid
flowchart LR
  S["Sumber Data: detik.com + 13 RSS Resmi"] --> P["Preprocessing: Filter Bencana, Dedup, Sentimen, Gambar HD"]
  P --> C["CSV & Arsip UTS (raw_data.txt, hasil_scraping.csv, laporan.txt)"]
  P --> D[("SQLite project.db (10 Tabel, CRUD & JOIN)")]
  O["5 Infografis Bencana (images/)"] --> H["Hybrid OCR: Tesseract + Gemini VLM"]
  H --> D
  D --> N["Notifikasi Otomatis: SMTP/Mailtrap & Digest /langganan"]
  D --> X["Excel OpenPyXL (4 Sheet + Rumus + Grafik)"]
  D --> G["Google Sheets 2 Arah (gspread)"]
  D --> B["Backup Aman: database_backup.db + backup_data.zip"]
  D --> W["Web Angular 21 (Beranda, Kategori, Detail, /langganan, /studio)"]
```

---

## Cakupan Fitur UTS & Integrasi Wajib UAS

| Tahap / Chapter | Implementasi Lengkap | Modul & Bukti Output |
|---|---|---|
| **UTS — Scraping & Preprocessing** | Pengembangan langsung scraper **`detik.com/indeks`** (HTML BeautifulSoup) ditambah **13 RSS resmi** (CNN Indonesia, Antara News, CNBC Indonesia) dengan `defusedxml` (anti-XXE) dan retry/backoff. Menyaring **khusus berita bencana alam** memakai seluruh 15 keyword UTS (`banjir`, `longsor`, `gempa`, `tsunami`, `erupsi`, `letusan`, `puting beliung`, `kekeringan`, `karhutla`, `kebakaran hutan`, `likuefaksi`, `abrasi`, `bencana`, `bnpb`, `bpbd`) + `bmkg`, `banjir bandang`, `angin kencang`, `gunung meletus`, `lahar`, `cuaca ekstrem`. Otomatis menaikkan thumbnail CDN `detik.net.id` ke **HD (`w=650` / `w=1200`)**. | [scraper.py](modules/scraper.py), [preprocessing.py](modules/preprocessing.py), `data/raw_data.txt`, `data/raw_data.csv`, `data/processed_data.csv`, `data/organized/`, `output/hasil_scraping.csv`, `output/laporan.txt` |
| **UTS — Backup Otomatis** | Hot-backup SQLite (`sqlite3.backup`) & arsip ZIP aman yang otomatis mengecualikan `.env`, `credentials.json`, dan token. Dilengkapi verifikasi integritas (`PRAGMA integrity_check` & `testzip()`) serta rotasi riwayat backup. | [database.py](modules/database.py), `backup/database_backup.db`, `backup/backup_data.zip` |
| **Ch. 14 — Excel (`OpenPyXL`)** | Menghasilkan `output/laporan.xlsx` berisi 4 sheet: **`Ringkasan`** (KPI + rumus `COUNTA`/`COUNTIF`/`AVERAGE` + BarChart & PieChart), **`Data Berita`**, **`Hasil OCR & VLM`**, dan **`Log Notifikasi`**, lengkap dengan sanitasi *formula injection* & fungsi pembacaan ulang. | [excel_report.py](modules/excel_report.py), `output/laporan.xlsx` |
| **Ch. 15 — Google Sheets (`gspread`)** | Sinkronisasi 2 arah atomik (*overwrite-then-trim* + retry): mendorong data berita, ringkasan, dan hasil OCR ke spreadsheet online serta menarik keyword alert dari tab `AlertKeywords` ke SQLite (otomatis *dry-run* jika belum ada kredensial). | [google_sheets.py](modules/google_sheets.py) |
| **Ch. 16 — SQLite (CRUD & JOIN)** | Skema relasional **10 tabel** (`sources`, `categories`, `articles`, `comments`, `ocr_results`, `subscribers`, `subscriber_categories`, `alert_rules`, `scrape_logs`, `notification_logs`) dengan foreign key, WAL mode, full CRUD, dan query multi-table `JOIN`. | [database.py](modules/database.py), `database/project.db` |
| **Ch. 20 — Notifikasi Otomatis** | Alert otomatis berbasis word-boundary regex saat berita baru cocok dengan keyword pantauan, digest email HTML via SMTP (Mailtrap Sandbox / Gmail) + lampiran `laporan.xlsx`, **langganan publik terfilter per topik/keyword (`/langganan`)** + *unsubscribe* satu klik, dukungan opsional Telegram Bot API, dan log persisten `output/notification_log.txt` (email tersamarkan). | [notification.py](modules/notification.py), [subscribe.ts](src/app/subscribe/subscribe.ts), `output/notification_log.txt` |
| **Ch. 22 — Hybrid OCR + Gemini VLM** | **Layer 1 (OCR Lokal):** OpenCV preprocessing + `pytesseract` (single-pass) → `output/hasil_ocr.txt`. **Layer 2 (Cloud VLM):** Google Gemini Vision (`gemini-3.5-flash-lite` dengan auto-fallback) untuk koreksi teks, ringkasan JSON terstruktur, perbandingan OCR vs VLM, serta pencocokan otomatis dengan artikel bencana di SQLite. | [ocr.py](modules/ocr.py), `images/sample_01.png`–`sample_05.png`, `output/hasil_ocr.txt` |
| **Keamanan & Observabilitas** | Autentikasi `ADMIN_API_KEY` (`X-Admin-Key`, *fail-closed*) dengan `hmac.compare_digest` pada endpoint admin & Gemini OCR/AI, sliding-window rate limiter, validasi magic-byte upload gambar, sanitasi XSS/header email/formula Excel/XXE, prompt-delimiter VLM, CORS ketat, `Cache-Control: no-cache` pada HTML, `X-Request-ID`, serta `anonymize_pii()`. | [security.py](modules/security.py), [main.py](main.py) |

---

## Ringkasan Dataset & Integrasi Saat Ini

- **Total artikel bencana alam di SQLite:** **57 artikel unik** (seluruhnya **`57/57`** memiliki gambar HD dari `og:image` / RSS).
- **Sumber media aktif (4 sumber):** `detik.com` (`32`), CNN Indonesia (`17`), Antara News (`5`), CNBC Indonesia (`3`).
- **Kategori jenis bencana (9 kategori + `Terbaru`):** `Banjir`, `Gempa Bumi`, `Tanah Longsor`, `Tsunami`, `Erupsi Gunung`, `Puting Beliung`, `Karhutla`, `Kekeringan`, dan `Bencana Umum`.
- **Hasil OCR + Gemini VLM:** **5/5 infografis bencana** berhasil diproses (`88,6%–90,9%` akurasi Tesseract + VLM aktif + masing-masing cocok 5 berita terkait di SQLite).
- **Aturan alert default:** `BMKG`, `BNPB`, `gempa`, `tsunami`, `banjir`, `longsor`, `erupsi`, `karhutla`, `puting beliung`.

---

## Endpoint REST API Utama (`http://127.0.0.1:8000`)

Dokumentasi interaktif Swagger tersedia di `/docs`.

| Akses | Method & Path | Fungsi |
|---|---|---|
| Publik | `GET /api/health` | Status kesehatan backend & status konfigurasi aman (tanpa secret) |
| Publik | `GET /api/categories` | Daftar 9 kategori bencana alam |
| Publik | `GET /api/articles` | Daftar artikel (filter `category`, `search`, `sentiment`, `sort`, paginasi) |
| Publik | `GET /api/articles/{id}` | Detail artikel & counter `view_count` |
| Publik | `GET/POST /api/articles/{id}/comments` | Baca & tambah komentar (mendukung balasan berulir) |
| Publik | `POST /api/subscribers` | Pendaftaran langganan digest email publik per topik/keyword |
| Publik | `GET /api/subscribers/unsubscribe?token=...` | Berhenti berlangganan satu klik dengan token unik |
| Publik | `POST /api/help/submit` | Form bantuan/kontak redaksi |
| Admin (`X-Admin-Key`) | `POST /api/pipeline/start` · `GET /api/pipeline/status` | Jalankan pipeline 7 langkah secara asinkron + progress real-time |
| Admin (`X-Admin-Key`) | `POST/PUT/DELETE /api/articles` | CRUD artikel & toggle bookmark |
| Admin (`X-Admin-Key`) | `POST /api/articles/{id}/summarize` | Ringkasan otomatis artikel via Gemini AI |
| Admin (`X-Admin-Key`) | `POST /api/ocr/sample` · `POST /api/ocr/analyze` | Jalankan Hybrid Tesseract OCR + Gemini VLM |
| Admin (`X-Admin-Key`) | `POST /api/excel/generate` · `GET /api/downloads/*` | Buat & unduh `laporan.xlsx`, CSV, atau `backup_data.zip` |
| Admin (`X-Admin-Key`) | `POST /api/sheets/sync` | Sinkronisasi 2 arah Google Sheets |
| Admin (`X-Admin-Key`) | `POST /api/backup` · `POST /api/backup/verify` | Buat & verifikasi integritas backup ZIP |
| Admin (`X-Admin-Key`) | `GET /api/subscribers` · `POST /api/admin/anonymize-pii` | Kelola daftar subscriber & samarkan PII sebelum pengumpulan |

---

## Struktur Folder Project

```text
berita/
├── main.py                    # FastAPI server (API + Angular SPA) & CLI runner
├── requirements.txt           # Dependensi Python
├── pyproject.toml             # Konfigurasi pytest & Pyrefly
├── .env.example               # Template konfigurasi (tanpa rahasia)
├── .gitignore                 # Blokir .env, credentials.json, token.json, node_modules, dll.
├── start.ps1                  # Launcher development (FastAPI + Angular dev server)
├── share_tunnel.ps1           # Share publik gratis HTTPS 1 port (Cloudflare Tunnel)
├── modules/
│   ├── config.py              # Path proyek & pembacaan .env aman
│   ├── security.py            # Rate limiter, sanitasi XSS/formula/header, validasi upload
│   ├── scraper.py             # Scraper detik.com (UTS) + 13 RSS resmi + HD image upgrade
│   ├── preprocessing.py       # Filter bencana, deduplikasi, tanggal, sentimen, output UTS
│   ├── database.py            # SQLite 10 tabel, CRUD, JOIN, backup & verifikasi ZIP
│   ├── excel_report.py        # Generator laporan Excel OpenPyXL (4 sheet + rumus + grafik)
│   ├── google_sheets.py       # Sinkronisasi 2 arah Google Sheets (gspread)
│   ├── notification.py        # SMTP/Mailtrap, Telegram, alert keyword, digest subscriber
│   ├── ocr.py                 # Hybrid Tesseract OCR + Google Gemini VLM
│   └── pipeline.py            # Orkestrator pipeline 7 langkah (mutex + async status)
├── scripts/
│   ├── generate_samples.py    # Generator 5 gambar infografis bencana alam
│   └── pack_submission.py     # Generator ZIP pengumpulan bersih + audit rahasia otomatis
├── src/                       # Frontend Angular 21 (Beranda, Kategori, Detail, /langganan, /studio)
├── data/                      # raw_data.txt, raw_data.csv, processed_data.csv, organized/
├── database/                  # project.db (data berita publik & akun demo @example.com)
├── images/                    # sample_01.png .. sample_05.png (infografis bencana alam)
├── output/                    # hasil_scraping.csv, laporan.txt, laporan.xlsx, hasil_ocr.txt, notification_log.txt
├── backup/                    # backup_data.zip, database_backup.db
├── tests/                     # Pengujian otomatis pytest (19 test)
└── dokumentasi/               # screenshot/, link_video_demo.txt, laporan_uas.pdf
```

---

## Keamanan Repo GitHub (File yang TIDAK Pernah Di-Push)

File sensitif dan folder lokal berikut **otomatis diblokir oleh `.gitignore`** dan **tidak pernah di-push ke GitHub** maupun dimasukkan ke `backup_data.zip` / ZIP pengumpulan:
- `.env` dan `.env.*` (kecuali `.env.example`) — menyimpan `GEMINI_API_KEY`, `SMTP_PASSWORD`, `ADMIN_API_KEY`, dll.
- `credentials.json`, `service_account.json`, `token.json`, `client_secret*.json`
- Kunci sertifikat: `*.pem`, `*.key`
- Folder berat/cache/runtime: `node_modules/`, `dist/`, `.angular/`, `__pycache__/`, `.pytest_cache/`, `uploads/`, `backup/history/`

---

## Cara Menjalankan di Komputer Lokal

### 1. Instal Dependensi
```powershell
py -m pip install -r requirements.txt
npm install
```
*(Di Windows gunakan perintah `py`, bukan `python`. Untuk Layer 1 OCR lokal, instal Tesseract OCR dengan `winget install --id UB-Mannheim.TesseractOCR` bila belum terpasang; opsional tambahkan `ind.traineddata` ke folder `tessdata/`.)*

### 2. Konfigurasi `.env`
Salin `.env.example` menjadi `.env`, lalu isi kredensial lokal Anda:
```powershell
Copy-Item .env.example .env
```
Variabel utama:
- `ADMIN_API_KEY` (wajib minimal 16 karakter untuk membuka fitur admin & OCR/AI di `/studio`)
- `GEMINI_API_KEY` & `GEMINI_MODEL` (default `gemini-3.5-flash-lite`)
- `GOOGLE_SHEETS_CREDENTIALS_FILE` & `GOOGLE_SHEET_ID`
- `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `EMAIL_FROM` (contoh: Mailtrap Sandbox)
- `PUBLIC_API_BASE_URL` (base URL untuk tautan *unsubscribe* email)

### 3. Jalankan Pipeline Otomasi (CLI)
```powershell
py main.py --pipeline          # Scrape -> Filter Bencana -> CSV/UTS -> SQLite -> Alert -> Excel -> Sheets -> Backup
py main.py --excel             # Buat ulang output/laporan.xlsx
py main.py --sheets            # Sinkronisasi Google Sheets 2 arah
py main.py --ocr images/sample_01.png --mode hybrid_compare
py main.py --backup            # Backup SQLite & ZIP aman
```

### 4. Jalankan Web Application (2 Mode)
- **Mode Development (2 server):**
  ```powershell
  .\start.ps1
  ```
  - Portal Berita: `http://localhost:4200`
  - Langganan Publik: `http://localhost:4200/langganan`
  - Automation Studio: `http://localhost:4200/studio`
  - Backend API & Swagger: `http://127.0.0.1:8000/docs`

- **Mode Single-Port + Share Publik Gratis HTTPS (Cloudflare Tunnel):**
  ```powershell
  .\share_tunnel.ps1
  ```
  *(FastAPI melayani build Angular `dist/berita/browser` langsung di port `8000`; seluruh endpoint admin & Gemini tetap terkunci `ADMIN_API_KEY`.)*

---

## Pengujian & *Packing* Pengumpulan UAS

```powershell
py -m pytest -v                        # 19 tes backend (keamanan, scraper, DB, Excel, Sheets, OCR, SPA)
npm run build                          # Build Angular production
npm test                               # 8 tes frontend Vitest (termasuk navigasi kategori navbar)
py scripts/pack_submission.py --dry-run  # Audit rahasia & kelengkapan berkas
py scripts/pack_submission.py            # Buat ZIP pengumpulan UAS bersih
```

---

## Etika Data & Kredit
- Pengambilan data memanfaatkan indeks berita publik **`detik.com`** serta feed RSS resmi publik (CNN Indonesia, Antara News, CNBC Indonesia) dengan `User-Agent` jelas, timeout, dan jeda antar-request — difokuskan pada berita bencana alam.
- Sebelum membuat ZIP pengumpulan akhir, jalankan **Samarkan PII** di `/studio` bila pernah menguji dengan email pribadi sungguhan, lalu lengkapi `dokumentasi/laporan_uas.pdf`, `dokumentasi/link_video_demo.txt`, dan tabel 3 anggota kelompok di atas.
- **Ikon & Tipografi:** SVG kustom dan font [Inter](https://fonts.google.com/specimen/Inter).
