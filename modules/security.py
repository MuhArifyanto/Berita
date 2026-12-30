"""Utilitas keamanan P1: masking PII, validasi file rahasia, rate limiting, dan sanitasi error."""

from __future__ import annotations

import os
import re
import threading
import time
from collections import defaultdict, deque
from pathlib import Path

from PIL import Image

# Batas ukuran piksel gambar untuk mencegah decompression bomb DoS (~25 MP)
MAX_IMAGE_PIXELS = 25_000_000
MAX_UPLOAD_BYTES = 10 * 1024 * 1024  # 10 MB

Image.MAX_IMAGE_PIXELS = MAX_IMAGE_PIXELS

FORBIDDEN_BACKUP_EXACT = {
    ".env",
    "credentials.json",
    "service_account.json",
    "token.json",
}
FORBIDDEN_BACKUP_EXTS = {
    ".pem",
    ".key",
    ".pfx",
    ".p12",
    ".crt",
    ".cer",
    ".jks",
}
FORBIDDEN_BACKUP_PREFIXES = (
    ".env",
    "client_secret",
    "credentials",
    "service_account",
    "token",
)


def is_forbidden_secret_file(file_path: Path) -> bool:
    """True bila file berpotensi menyimpan kredensial/kunci rahasia dan dilarang masuk backup."""
    name_low = file_path.name.lower()
    if name_low in FORBIDDEN_BACKUP_EXACT:
        return True
    if file_path.suffix.lower() in FORBIDDEN_BACKUP_EXTS:
        return True
    if name_low.endswith(".json") and any(name_low.startswith(p) for p in FORBIDDEN_BACKUP_PREFIXES):
        return True
    if name_low.startswith(".env"):
        return True
    return False


def mask_email(email: str) -> str:
    """Menyamarkan alamat email untuk log teks (contoh: budi.santoso@gmail.com -> b***@gmail.com)."""
    text = (email or "").strip()
    if "@" not in text:
        return text
    local, domain = text.split("@", 1)
    if not local:
        return f"***@{domain}"
    return f"{local[0]}***@{domain}"


def mask_emails_in_text(text: str) -> str:
    """Menyamarkan seluruh alamat email yang muncul di dalam string log."""
    if not text:
        return ""
    return re.sub(
        r"\b([A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,})\b",
        lambda m: mask_email(m.group(1)),
        text,
    )


def escape_like_pattern(value: str) -> str:
    """Meng-escape wildcard SQL LIKE (%, _, \\) agar pencarian bersifat literal."""
    return (
        (value or "")
        .replace("\\", "\\\\")
        .replace("%", "\\%")
        .replace("_", "\\_")
    )


def validate_uploaded_image_file(file_path: Path) -> tuple[bool, str]:
    """Memvalidasi magic bytes, format aktual, dan dimensi piksel file gambar."""
    try:
        with Image.open(file_path) as img:
            fmt = (img.format or "").upper()
            if fmt not in {"PNG", "JPEG", "WEBP", "BMP"}:
                return False, f"Format gambar aktual tidak didukung ({fmt or 'tidak dikenal'})."
            w, h = img.size
            if w <= 0 or h <= 0 or w * h > MAX_IMAGE_PIXELS:
                return False, f"Dimensi gambar melebihi batas aman ({w}x{h} piksel)."
            img.verify()
        return True, fmt
    except Image.DecompressionBombError:
        return False, "Gambar terindikasi terlalu besar / decompression bomb."
    except Exception:
        return False, "Isi file bukan gambar valid atau file rusak."


def cleanup_old_files(folder: Path, max_age_seconds: int = 3600) -> int:
    """Menghapus file sementara lama di folder uploads/."""
    if not folder.exists():
        return 0
    now = time.time()
    removed = 0
    for p in folder.iterdir():
        if not p.is_file():
            continue
        try:
            if now - p.stat().st_mtime > max_age_seconds:
                p.unlink(missing_ok=True)
                removed += 1
        except OSError:
            continue
    return removed


def atomic_replace_path(tmp_path: Path, target_path: Path) -> None:
    """Penggantian file atomik agar target tidak korup bila proses terputus."""
    os.replace(str(tmp_path), str(target_path))


def sanitize_spreadsheet_cell(value):
    """Mencegah CSV/Excel Formula Injection (CWE-1236) pada data tak terpercaya."""
    if not isinstance(value, str):
        return value
    if value and value[0] in ("=", "+", "-", "@", "\t", "\r"):
        return f"'{value}"
    return value


def sanitize_email_header(value: str, max_length: int = 180) -> str:
    """Menghapus CR/LF/NUL untuk mencegah SMTP Header Injection."""
    cleaned = re.sub(r"[\r\n\x00]+", " ", value or "").strip()
    return cleaned[:max_length]


def sanitize_ai_error(exc: Exception) -> str:
    """Mengubah exception SDK AI menjadi pesan aman tanpa membocorkan detail internal/key."""
    msg = str(exc)
    if "429" in msg or "RESOURCE_EXHAUSTED" in msg:
        return "Kuota API Gemini sedang penuh (429). Coba lagi beberapa saat."
    if "503" in msg or "UNAVAILABLE" in msg:
        return "Layanan Gemini sementara sibuk (503). Sistem fallback ke OCR lokal."
    if "504" in msg or "DEADLINE_EXCEEDED" in msg or "timeout" in msg.lower():
        return "Permintaan ke Gemini melewati batas waktu. Sistem fallback ke OCR lokal."
    if "401" in msg or "403" in msg or "API_KEY" in msg:
        return "Autentikasi API Gemini ditolak. Periksa GEMINI_API_KEY di file .env."
    if "404" in msg or "NOT_FOUND" in msg:
        return "Model Gemini tidak ditemukan. Periksa GEMINI_MODEL di file .env."
    return "Layanan Gemini tidak dapat dijangkau saat ini. Sistem fallback ke OCR lokal."


class SlidingWindowRateLimiter:
    """Rate limiter in-memory thread-safe per (bucket, client_ip)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._hits: dict[tuple[str, str], deque[float]] = defaultdict(deque)

    def check(self, bucket: str, client_key: str, max_requests: int, window_seconds: int) -> tuple[bool, int]:
        """Mengembalikan (allowed, retry_after_seconds)."""
        now = time.monotonic()
        cutoff = now - window_seconds
        key = (bucket, client_key or "unknown")
        with self._lock:
            dq = self._hits[key]
            while dq and dq[0] <= cutoff:
                dq.popleft()
            if len(dq) >= max_requests:
                retry_after = max(1, int(window_seconds - (now - dq[0])) + 1)
                return False, retry_after
            dq.append(now)
            return True, 0

    def reset(self) -> None:
        """Mengosongkan counter (berguna untuk pengujian pytest)."""
        with self._lock:
            self._hits.clear()


rate_limiter = SlidingWindowRateLimiter()
