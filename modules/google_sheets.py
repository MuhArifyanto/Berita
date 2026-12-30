"""Modul integrasi Google Sheets dua arah (Chapter 15) menggunakan gspread.

Mendukung:
- Push data artikel, ringkasan kategori, dan hasil OCR ke Google Sheets online.
- Pull daftar kata kunci alert dari tab 'AlertKeywords' di Google Sheets ke SQLite.
- Mode status / dry-run aman jika credentials.json atau GOOGLE_SHEET_ID belum diisi.
"""

from __future__ import annotations

import logging
import re
import time
from pathlib import Path
from typing import Any

from modules.config import BASE_DIR, DB_PATH, get_settings
from modules.database import (
    get_alert_rules,
    get_analytics,
    get_articles,
    get_ocr_results,
    upsert_alert_rule,
)
from modules.security import sanitize_spreadsheet_cell

logger = logging.getLogger(__name__)

SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive",
]


def _retry_sheets_call(fn, attempts: int = 3, base_delay: float = 1.0):
    """Retry dengan exponential backoff untuk gangguan transient Google Sheets API (429/500/503)."""
    last_exc: Exception | None = None
    for idx in range(attempts):
        try:
            return fn()
        except Exception as exc:
            last_exc = exc
            msg = str(exc)
            transient = any(code in msg for code in ("429", "500", "502", "503", "504", "timeout"))
            if not transient or idx == attempts - 1:
                raise
            wait = base_delay * (2 ** idx)
            logger.warning("Google Sheets transient error, retry dalam %.1fs...", wait)
            time.sleep(wait)
    raise RuntimeError(str(last_exc))


def _atomic_overwrite_worksheet(ws, rows: list[list[Any]]) -> None:
    """Menimpa range mulai A1 terlebih dahulu, lalu membersihkan sisa baris lama bila lebih sedikit.

    Mencegah spreadsheet kosong total bila koneksi putus di tengah sinkronisasi.
    """
    existing_row_count = len(_retry_sheets_call(lambda: ws.get_all_values()))
    _retry_sheets_call(lambda: ws.update(values=rows, range_name="A1"))
    new_row_count = len(rows)
    if existing_row_count > new_row_count:
        max_cols = max((len(r) for r in rows), default=1)
        end_col = chr(ord("A") + min(25, max(0, max_cols - 1)))
        clear_range = f"A{new_row_count + 1}:{end_col}{existing_row_count}"
        _retry_sheets_call(lambda: ws.batch_clear([clear_range]))


def _resolve_credentials_path(cred_file: str) -> Path:
    path = Path(cred_file)
    return path if path.is_absolute() else BASE_DIR / path


def _open_spreadsheet():
    import gspread
    from google.oauth2.service_account import Credentials

    settings = get_settings()
    cred_path = _resolve_credentials_path(settings.google_credentials_file)
    if not cred_path.exists():
        raise FileNotFoundError(
            f"File credential Google Sheets tidak ditemukan di '{cred_path.name}'. "
            "Letakkan Service Account JSON di root project (sudah di-ignore Git)."
        )
    if not settings.google_sheet_id:
        raise ValueError("GOOGLE_SHEET_ID belum diisi pada file .env.")

    sheet_id = settings.google_sheet_id
    # Toleransi jika pengguna tidak sengaja menempel URL penuh Spreadsheet
    match = re.search(r"/spreadsheets/d/([a-zA-Z0-9_-]+)", sheet_id)
    if match:
        sheet_id = match.group(1)

    creds = Credentials.from_service_account_file(str(cred_path), scopes=SCOPES)
    client = gspread.authorize(creds)
    return client.open_by_key(sheet_id)


def _get_or_create_worksheet(spreadsheet, title: str, rows: int = 200, cols: int = 12):
    import gspread

    try:
        return spreadsheet.worksheet(title)
    except gspread.WorksheetNotFound:
        return spreadsheet.add_worksheet(title=title, rows=rows, cols=cols)


def get_sheets_status() -> dict[str, Any]:
    """Memeriksa kesiapan integrasi Google Sheets tanpa membocorkan credential."""
    s = get_settings()
    cred_path = _resolve_credentials_path(s.google_credentials_file)
    return {
        "configured": s.sheets_configured,
        "credentials_file_present": cred_path.exists(),
        "sheet_id_configured": bool(s.google_sheet_id),
        "sheet_name": s.google_sheet_name,
        "setup_steps": [
            "1. Buat Service Account di Google Cloud Console & aktifkan Google Sheets API.",
            "2. Unduh JSON key lalu simpan sebagai credentials.json di folder project (otomatis di-ignore Git).",
            "3. Share Google Spreadsheet ke email service account (Editor).",
            "4. Isi GOOGLE_SHEET_ID di file .env lokal.",
        ],
    }


def sync_to_google_sheets(db_path: Path = DB_PATH) -> dict[str, Any]:
    """Mendorong data artikel, ringkasan, OCR, dan membaca keyword alert dari Google Sheets."""
    status = get_sheets_status()
    articles, total = get_articles(limit=200, db_path=db_path)
    analytics = get_analytics(db_path=db_path)
    ocr_rows = get_ocr_results(limit=50, db_path=db_path)
    local_alerts = get_alert_rules(active_only=True, db_path=db_path)

    if not status["configured"]:
        return {
            "synced": False,
            "mode": "dry_run",
            "message": (
                "Google Sheets belum dikonfigurasi (credentials.json / GOOGLE_SHEET_ID belum ada). "
                "Payload sinkronisasi sudah disiapkan dalam mode simulasi/dry-run."
            ),
            "preview_counts": {
                "articles_ready": total,
                "categories_ready": len(analytics["by_category"]),
                "ocr_ready": len(ocr_rows),
                "alert_rules_local": len(local_alerts),
            },
            "setup_steps": status["setup_steps"],
        }

    ss = _open_spreadsheet()

    # Tab 1: Berita (overwrite atomik, tanpa clear() lebih dulu!)
    ws_news = _get_or_create_worksheet(ss, "Berita", rows=max(250, len(articles) + 10), cols=10)
    news_rows = [["ID", "Judul", "Kategori", "Sumber", "Tanggal", "Sentimen", "Views", "Bookmark", "Keywords", "URL"]]
    for a in articles:
        news_rows.append([
            sanitize_spreadsheet_cell(a["id"]),
            sanitize_spreadsheet_cell(a["title"]),
            sanitize_spreadsheet_cell(a["category"]),
            sanitize_spreadsheet_cell(a["sourceName"]),
            sanitize_spreadsheet_cell(a["date"]),
            sanitize_spreadsheet_cell(a["sentiment"]),
            a["viewCount"],
            "Ya" if a["isBookmarked"] else "Tidak",
            sanitize_spreadsheet_cell(", ".join(a.get("keywords", []))),
            sanitize_spreadsheet_cell(a["link"]),
        ])
    _atomic_overwrite_worksheet(ws_news, news_rows)

    # Tab 2: Ringkasan
    ws_sum = _get_or_create_worksheet(ss, "Ringkasan", rows=50, cols=4)
    sum_rows = [["Kategori", "Jumlah Artikel"]]
    for c in analytics["by_category"]:
        sum_rows.append([c["name"], c["count"]])
    sum_rows.append([])
    sum_rows.append(["Sentimen", "Jumlah Artikel"])
    for s_row in analytics["by_sentiment"]:
        sum_rows.append([s_row["label"], s_row["count"]])
    _atomic_overwrite_worksheet(ws_sum, sum_rows)

    # Tab 3: OCR
    ws_ocr = _get_or_create_worksheet(ss, "OCR_Results", rows=max(100, len(ocr_rows) + 10), cols=8)
    ocr_sheet_rows = [["ID", "Filename", "Mode", "Confidence (%)", "Headline", "Kategori", "Sentimen", "Ringkasan"]]
    for o in ocr_rows:
        ocr_sheet_rows.append([
            o.get("id"),
            sanitize_spreadsheet_cell(o.get("filename")),
            sanitize_spreadsheet_cell(o.get("mode")),
            round(float(o.get("ocr_confidence", 0.0)), 1),
            sanitize_spreadsheet_cell(o.get("headline", "")),
            sanitize_spreadsheet_cell(o.get("category", "")),
            sanitize_spreadsheet_cell(o.get("sentiment", "")),
            sanitize_spreadsheet_cell((o.get("summary") or "")[:300]),
        ])
    _atomic_overwrite_worksheet(ws_ocr, ocr_sheet_rows)

    # Tab 4: Baca dua arah AlertKeywords (Google Sheets -> SQLite)
    ws_alerts = _get_or_create_worksheet(ss, "AlertKeywords", rows=50, cols=2)
    existing_values = _retry_sheets_call(lambda: ws_alerts.get_all_values())
    pulled_keywords: list[str] = []
    if not existing_values:
        seed_rows = [["Keyword", "Channel"]]
        for r in local_alerts:
            seed_rows.append([r["keyword"], r["channel"]])
        _retry_sheets_call(lambda: ws_alerts.update(values=seed_rows, range_name="A1"))
    else:
        for row in existing_values[1:]:
            if row and row[0].strip():
                kw = row[0].strip()
                ch = row[1].strip() if len(row) > 1 and row[1].strip() else "log"
                upsert_alert_rule(kw, channel=ch, source="google_sheets", db_path=db_path)
                pulled_keywords.append(kw)

    return {
        "synced": True,
        "mode": "live",
        "message": f"Berhasil sinkronisasi {len(articles)} berita, {len(ocr_rows)} OCR, dan menarik {len(pulled_keywords)} keyword alert dari Google Sheets.",
        "pulled_keywords": pulled_keywords,
        "pushed_articles": len(articles),
        "pushed_ocr": len(ocr_rows),
        "spreadsheet_title": ss.title,
    }
