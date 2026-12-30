"""Konfigurasi terpusat aplikasi Berita Kini Automation Engine.

Membaca variabel rahasia (API key, SMTP, Telegram, Google Sheets) dari file .env
lokal yang diabaikan oleh Git. Nilai rahasia tidak pernah dicetak ke log atau
dikembalikan lewat API publik.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

DATA_DIR = BASE_DIR / "data"
ORGANIZED_DIR = DATA_DIR / "organized"
DATABASE_DIR = BASE_DIR / "database"
IMAGES_DIR = BASE_DIR / "images"
UPLOADS_DIR = BASE_DIR / "uploads"
OUTPUT_DIR = BASE_DIR / "output"
BACKUP_DIR = BASE_DIR / "backup"
DOCS_DIR = BASE_DIR / "dokumentasi"

RAW_CSV_PATH = DATA_DIR / "raw_data.csv"
PROCESSED_CSV_PATH = DATA_DIR / "processed_data.csv"
DB_PATH = DATABASE_DIR / "project.db"
EXCEL_REPORT_PATH = OUTPUT_DIR / "laporan.xlsx"
OCR_OUTPUT_PATH = OUTPUT_DIR / "hasil_ocr.txt"
NOTIFICATION_LOG_PATH = OUTPUT_DIR / "notification_log.txt"
DB_BACKUP_PATH = BACKUP_DIR / "database_backup.db"
ZIP_BACKUP_PATH = BACKUP_DIR / "backup_data.zip"


def ensure_directories() -> None:
    """Memastikan seluruh folder proyek UAS tersedia."""
    for directory in (
        DATA_DIR,
        ORGANIZED_DIR,
        DATABASE_DIR,
        IMAGES_DIR,
        UPLOADS_DIR,
        OUTPUT_DIR,
        BACKUP_DIR,
        DOCS_DIR,
        DOCS_DIR / "screenshot",
    ):
        directory.mkdir(parents=True, exist_ok=True)


@dataclass(frozen=True)
class Settings:
    """Snapshot konfigurasi runtime dari environment variables."""

    gemini_api_key: str
    gemini_model: str
    tesseract_cmd: str
    tesseract_lang: str
    google_credentials_file: str
    google_sheet_id: str
    google_sheet_name: str
    smtp_host: str
    smtp_port: int
    smtp_user: str
    smtp_password: str
    email_from: str
    email_to: str
    telegram_bot_token: str
    telegram_chat_id: str
    scrape_interval_minutes: int
    cors_origins: tuple[str, ...]
    bind_host: str
    admin_api_key: str
    public_api_base_url: str

    @property
    def admin_auth_configured(self) -> bool:
        return bool(self.admin_api_key and len(self.admin_api_key) >= 16 and not self.admin_api_key.startswith("your_"))

    @property
    def gemini_configured(self) -> bool:
        return bool(self.gemini_api_key and not self.gemini_api_key.startswith("your_"))

    @property
    def sheets_configured(self) -> bool:
        if not self.google_sheet_id:
            return False
        cred_path = Path(self.google_credentials_file)
        if not cred_path.is_absolute():
            cred_path = BASE_DIR / cred_path
        return cred_path.exists()

    @property
    def smtp_configured(self) -> bool:
        return bool(self.smtp_host and self.smtp_user and self.smtp_password)

    @property
    def telegram_configured(self) -> bool:
        return bool(self.telegram_bot_token and self.telegram_chat_id)


def get_settings() -> Settings:
    """Mengambil konfigurasi terbaru dari environment."""
    # Reload .env agar perubahan lokal langsung terbaca tanpa merusak env proses
    load_dotenv(BASE_DIR / ".env", override=False)

    def _int_env(name: str, default: int) -> int:
        raw = os.getenv(name, "").strip()
        try:
            return int(raw) if raw else default
        except ValueError:
            return default

    origins_raw = os.getenv(
        "CORS_ORIGINS", "http://localhost:4200,http://localhost:4000"
    )
    origins = tuple(o.strip() for o in origins_raw.split(",") if o.strip())

    return Settings(
        gemini_api_key=os.getenv("GEMINI_API_KEY", "").strip(),
        gemini_model=os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite").strip() or "gemini-3.5-flash-lite",
        tesseract_cmd=os.getenv("TESSERACT_CMD", "").strip(),
        tesseract_lang=os.getenv("TESSERACT_LANG", "ind+eng").strip() or "ind+eng",
        google_credentials_file=os.getenv("GOOGLE_SHEETS_CREDENTIALS_FILE", "credentials.json").strip(),
        google_sheet_id=os.getenv("GOOGLE_SHEET_ID", "").strip(),
        google_sheet_name=os.getenv("GOOGLE_SHEET_NAME", "Berita Kini UAS").strip() or "Berita Kini UAS",
        smtp_host=os.getenv("SMTP_HOST", "smtp.gmail.com").strip(),
        smtp_port=_int_env("SMTP_PORT", 587),
        smtp_user=os.getenv("SMTP_USER", "").strip(),
        smtp_password=os.getenv("SMTP_PASSWORD", "").strip(),
        email_from=os.getenv("EMAIL_FROM", "").strip(),
        email_to=os.getenv("EMAIL_TO", "").strip(),
        telegram_bot_token=os.getenv("TELEGRAM_BOT_TOKEN", "").strip(),
        telegram_chat_id=os.getenv("TELEGRAM_CHAT_ID", "").strip(),
        scrape_interval_minutes=_int_env("SCRAPE_INTERVAL_MINUTES", 0),
        cors_origins=origins,
        bind_host=os.getenv("HOST", "127.0.0.1").strip() or "127.0.0.1",
        admin_api_key=os.getenv("ADMIN_API_KEY", "").strip(),
        public_api_base_url=(os.getenv("PUBLIC_API_BASE_URL", "http://127.0.0.1:8000").strip() or "http://127.0.0.1:8000").rstrip("/"),
    )


def get_safe_integration_status() -> dict:
    """Status integrasi yang aman untuk ditampilkan di UI tanpa membocorkan secret."""
    s = get_settings()
    return {
        "gemini_configured": s.gemini_configured,
        "gemini_model": s.gemini_model,
        "sheets_configured": s.sheets_configured,
        "google_sheet_name": s.google_sheet_name,
        "smtp_configured": s.smtp_configured,
        "telegram_configured": s.telegram_configured,
        "scrape_interval_minutes": s.scrape_interval_minutes,
        "admin_auth_configured": s.admin_auth_configured,
    }
