"""Modul preprocessing, validasi, klasifikasi, dan pengorganisasian data berita.

Mengolah data mentah hasil scraping menjadi data bersih terstruktur, menghapus
duplikat, menormalisasi tanggal & kategori, mengekstrak kata kunci, menghitung
sentimen sederhana berbahasa Indonesia, serta menyimpan CSV raw/processed dan
arsip terorganisasi per tanggal & kategori.
"""

from __future__ import annotations

import csv
import hashlib
import html
import re
from collections import Counter
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from bs4 import BeautifulSoup

from modules.config import ORGANIZED_DIR, PROCESSED_CSV_PATH, RAW_CSV_PATH, ensure_directories

MONTH_NAMES_ID = {
    1: "Januari",
    2: "Februari",
    3: "Maret",
    4: "April",
    5: "Mei",
    6: "Juni",
    7: "Juli",
    8: "Agustus",
    9: "September",
    10: "Oktober",
    11: "November",
    12: "Desember",
}

CATEGORY_META: dict[str, dict[str, str]] = {
    "nasional": {"name": "Nasional", "color": "#2563eb"},
    "internasional": {"name": "Internasional", "color": "#7c3aed"},
    "ekonomi": {"name": "Ekonomi", "color": "#065f46"},
    "olahraga": {"name": "Olahraga", "color": "#16a34a"},
    "hiburan": {"name": "Hiburan", "color": "#ea580c"},
    "teknologi": {"name": "Teknologi", "color": "#0f766e"},
    "gaya-hidup": {"name": "Gaya Hidup", "color": "#db2777"},
    "otomotif": {"name": "Otomotif", "color": "#d97706"},
    "politik": {"name": "Politik", "color": "#dc2626"},
    "kesehatan": {"name": "Kesehatan", "color": "#0891b2"},
    "terbaru": {"name": "Terbaru", "color": "#1e88e5"},
}

URL_CATEGORY_MAP: dict[str, str] = {
    "nasional": "nasional",
    "internasional": "internasional",
    "ekonomi": "ekonomi",
    "bisnis": "ekonomi",
    "market": "ekonomi",
    "keuangan": "ekonomi",
    "olahraga": "olahraga",
    "bola": "olahraga",
    "sport": "olahraga",
    "hiburan": "hiburan",
    "showbiz": "hiburan",
    "teknologi": "teknologi",
    "tekno": "teknologi",
    "gaya-hidup": "gaya-hidup",
    "lifestyle": "gaya-hidup",
    "otomotif": "otomotif",
    "politik": "politik",
    "kesehatan": "kesehatan",
    "health": "kesehatan",
    "dunia": "internasional",
    "humaniora": "nasional",
    "hukum": "nasional",
}

CATEGORY_KEYWORDS: dict[str, tuple[str, ...]] = {
    "politik": ("pemilu", "pilkada", "kpu", "dpr", "mpr", "menteri", "presiden", "partai", "kabinet", "koalisi", "legislatif", "gubernur", "bupati"),
    "kesehatan": ("kesehatan", "dokter", "rumah sakit", "rsud", "vaksin", "virus", "dbd", "penyakit", "pasien", "obat", "bpjs", "kemenkes", "gizi"),
    "otomotif": ("mobil", "motor", "ev", "kendaraan", "toyota", "honda", "hyundai", "yamaha", "byd", "listrik", "otomotif", "jalan tol", "tilang"),
    "teknologi": ("teknologi", "ai", "kecerdasan buatan", "google", "apple", "meta", "microsoft", "aplikasi", "startup", "siber", "hacker", "chip", "robot", "internet", "smartphone", "android", "iphone"),
    "ekonomi": ("ekonomi", "inflasi", "ihsg", "saham", "rupiah", "bank", "bi ", "ojk", "pajak", "umkm", "ekspor", "impor", "harga", "investasi", "bumn", "keuangan"),
    "olahraga": ("timnas", "pssi", "liga", "sepak bola", "gol", "badminton", "bulu tangkis", "motogp", "f1", "atlet", "pelatih", "turnamen", "juara", "pertandingan", "piala"),
    "hiburan": ("film", "musik", "konser", "artis", "aktor", "aktris", "netflix", "drama", "lagu", "album", "bioskop", "selebritas", "k-pop"),
    "gaya-hidup": ("wisata", "kuliner", "travel", "fashion", "resep", "kopi", "liburan", "tren", "lifestyle", "kecantikan", "parenting"),
    "internasional": ("amerika", "china", "jepang", "eropa", "ukraine", "rusia", "gaza", "palestina", "israel", "pbb", "asean", "trump", "luar negeri", "dunia", "korea"),
    "nasional": ("indonesia", "jakarta", "jawa", "bmkg", "polri", "tni", "bpbd", "banjir", "gempa", "cuaca", "kecelakaan", "pemprov", "kementerian", "korupsi", "kpk"),
}

STOPWORDS_ID = {
    "yang", "dan", "di", "ke", "dari", "untuk", "pada", "dengan", "ini", "itu",
    "dalam", "adalah", "akan", "tidak", "juga", "atau", "karena", "oleh", "bisa",
    "lebih", "saat", "sudah", "telah", "ada", "jadi", "sebagai", "seperti",
    "mereka", "kita", "kami", "saya", "anda", "nya", "tersebut", "masih",
    "hanya", "hingga", "antara", "serta", "atas", "baru", "tahun", "hari",
    "kata", "ujar", "soal", "ungkap", "bahwa", "cara", "buat", "tapi", "namun",
    "lalu", "bila", "agar", "tanpa", "bagi", "sejumlah", "berita", "cnn",
    "indonesia", "antara", "cnbc", "jakarta", "the", "and", "for", "with", "from",
    "that", "this", "are", "was", "have", "will", "not", "but", "about", "after",
    "lebih", "satu", "dua", "tiga", "empat", "lima", "lagi", "apa", "siapa",
    "mana", "semua", "setiap", "sejak", "selama", "sebelum", "sesudah", "dapat",
    "harus", "mulai", "hingga", "sampai", "lewat", "terkait", "usai", "tak",
}

POSITIVE_WORDS = {
    "naik", "tumbuh", "juara", "menang", "berhasil", "sukses", "positif", "menguat",
    "rekor", "inovasi", "unggul", "aman", "pulih", "bantu", "dukung", "terbaik",
    "apresiasi", "resmi", "melaju", "prestasi", "solusi", "hemat", "cerah",
    "meningkat", "hebat", "bangga", "efektif", "lancar", "stabil", "untung",
}

NEGATIVE_WORDS = {
    "turun", "anjlok", "korupsi", "kecelakaan", "meninggal", "tewas", "korban",
    "banjir", "gempa", "kebakaran", "bencana", "krisis", "gagal", "rug", "rugi",
    "ditangkap", "tersangka", "kasus", "peringatan", "waspada", "darurat",
    "ancam", "konflik", "perang", "serangan", "phk", "lemah", "melemah",
    "mahal", "macet", "bahaya", "hilang", "rusak", "kalah", "ricuh", "protes",
}

RAW_CSV_FIELDS = [
    "source_name",
    "source_url",
    "category_hint",
    "title",
    "link",
    "content_snippet",
    "raw_date",
    "author",
    "image_small",
    "image_large",
]

PROCESSED_CSV_FIELDS = [
    "id",
    "source_name",
    "category_slug",
    "category_name",
    "title",
    "link",
    "content_snippet",
    "iso_date",
    "display_date",
    "author",
    "image_small",
    "image_large",
    "read_time",
    "sentiment",
    "sentiment_score",
    "keywords",
    "tags",
]


def strip_html(text: str) -> str:
    """Menghapus tag HTML dan meng-unescape entitas HTML."""
    if not text:
        return ""
    soup = BeautifulSoup(str(text), "html.parser")
    cleaned = soup.get_text(" ", strip=True)
    return normalize_whitespace(html.unescape(cleaned))


def normalize_whitespace(text: str) -> str:
    """Merapikan spasi berlebih dan karakter baris baru."""
    return re.sub(r"\s+", " ", (text or "")).strip()


def normalize_iso_date(raw_date: str | None) -> tuple[str, str]:
    """Mengubah berbagai format tanggal (RSS/ISO) menjadi (iso_utc, label_id)."""
    dt: datetime | None = None
    if raw_date:
        text = raw_date.strip()
        try:
            iso_candidate = text.replace("Z", "+00:00")
            dt = datetime.fromisoformat(iso_candidate)
        except ValueError:
            try:
                dt = parsedate_to_datetime(text)
            except (TypeError, ValueError, IndexError):
                dt = None
    if dt is None:
        dt = datetime.now(timezone.utc)
    elif dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    dt_utc = dt.astimezone(timezone.utc)
    display = f"{dt_utc.day} {MONTH_NAMES_ID[dt_utc.month]} {dt_utc.year}"
    return dt_utc.isoformat(), display


def make_article_id(link: str) -> str:
    """Menghasilkan ID artikel deterministik & aman untuk URL dari tautan berita."""
    normalized = (link or "").strip().lower().rstrip("/")
    return hashlib.sha1(normalized.encode("utf-8")).hexdigest()[:12]


def is_valid_http_url(url: str) -> bool:
    """Memvalidasi URL harus ber-skema http/https dan memiliki hostname."""
    if not url:
        return False
    try:
        parsed = urlparse(url.strip())
        return parsed.scheme in ("http", "https") and bool(parsed.netloc)
    except ValueError:
        return False


def slugify(text: str) -> str:
    """Mengubah label kategori menjadi slug ramah URL/filename."""
    slug = re.sub(r"[^a-z0-9]+", "-", (text or "").lower().strip()).strip("-")
    return slug or "terbaru"


def detect_category(link: str, title: str, snippet: str, hint: str = "") -> tuple[str, str]:
    """Mendeteksi kategori dari URL, hint feed, dan skor kata kunci Bahasa Indonesia."""
    hint_slug = slugify(hint)
    # 1. Cek segmen path URL (paling akurat untuk CNN/Antara/CNBC)
    if link:
        try:
            segments = [s.lower() for s in urlparse(link).path.split("/") if s]
            for seg in segments:
                if seg in URL_CATEGORY_MAP:
                    slug = URL_CATEGORY_MAP[seg]
                    # Cek override kata kunci spesifik untuk politik/kesehatan/otomotif
                    if slug in ("nasional", "gaya-hidup", "ekonomi"):
                        kw_slug = _score_category_keywords(f"{title} {snippet}")
                        if kw_slug in ("politik", "kesehatan", "otomotif"):
                            return kw_slug, CATEGORY_META[kw_slug]["name"]
                    return slug, CATEGORY_META[slug]["name"]
        except ValueError:
            pass

    # 2. Skor kata kunci dari judul + ringkasan
    kw_slug = _score_category_keywords(f"{title} {snippet}")
    if kw_slug:
        return kw_slug, CATEGORY_META[kw_slug]["name"]

    # 3. Fallback ke hint feed
    if hint_slug in CATEGORY_META:
        return hint_slug, CATEGORY_META[hint_slug]["name"]
    if hint_slug in URL_CATEGORY_MAP:
        slug = URL_CATEGORY_MAP[hint_slug]
        return slug, CATEGORY_META[slug]["name"]

    return "nasional", CATEGORY_META["nasional"]["name"]


def _score_category_keywords(text: str) -> str | None:
    lowered = (text or "").lower()
    best_slug: str | None = None
    best_score = 0
    for slug, keywords in CATEGORY_KEYWORDS.items():
        # Word-boundary regex agar kata pendek seperti "ev" tidak cocok dengan "developer"
        score = sum(
            1
            for kw in keywords
            if re.search(rf"\b{re.escape(kw.strip())}\b", lowered)
        )
        if score > best_score:
            best_score = score
            best_slug = slug
    return best_slug if best_score > 0 else None


def extract_keywords(text: str, limit: int = 6) -> list[str]:
    """Mengekstrak kata kunci utama dari teks berbahasa Indonesia."""
    tokens = re.findall(r"[a-zA-Z0-9]{3,}", (text or "").lower())
    filtered = [t for t in tokens if t not in STOPWORDS_ID and not t.isdigit()]
    counts = Counter(filtered)
    return [word for word, _ in counts.most_common(limit)]


def analyze_sentiment_simple(text: str) -> tuple[str, float]:
    """Analisis sentimen rule-based sederhana Bahasa Indonesia (-1.0 s.d. +1.0)."""
    tokens = re.findall(r"[a-zA-Z]+", (text or "").lower())
    if not tokens:
        return "Netral", 0.0
    pos = sum(1 for t in tokens if t in POSITIVE_WORDS)
    neg = sum(1 for t in tokens if t in NEGATIVE_WORDS)
    total = pos + neg
    if total == 0:
        return "Netral", 0.0
    score = round((pos - neg) / total, 2)
    if score >= 0.2:
        return "Positif", score
    if score <= -0.2:
        return "Negatif", score
    return "Netral", score


def estimate_read_time(snippet: str) -> int:
    """Estimasi waktu baca artikel (menit)."""
    words = len((snippet or "").split())
    return max(1, min(15, round(words / 45) + 1))


def preprocess_articles(
    raw_items: list[dict[str, Any]],
    keyword_filter: str | None = None,
) -> list[dict[str, Any]]:
    """Membersihkan, memvalidasi, dan menghapus duplikat dari data mentah berita."""
    seen_urls: set[str] = set()
    seen_titles: set[str] = set()
    processed: list[dict[str, Any]] = []
    kw = (keyword_filter or "").strip().lower()

    for item in raw_items:
        title = strip_html(item.get("title", ""))
        link = normalize_whitespace(item.get("link", ""))
        if not title or len(title) < 6 or not is_valid_http_url(link):
            continue

        norm_link = link.lower().rstrip("/")
        norm_title = re.sub(r"[^a-z0-9]", "", title.lower())
        if norm_link in seen_urls or (norm_title and norm_title in seen_titles):
            continue

        snippet = strip_html(item.get("content_snippet", ""))
        if not snippet:
            snippet = title

        if kw and kw not in title.lower() and kw not in snippet.lower():
            continue

        seen_urls.add(norm_link)
        if norm_title:
            seen_titles.add(norm_title)

        source_name = normalize_whitespace(item.get("source_name", "CNN Indonesia")) or "CNN Indonesia"
        iso_date, display_date = normalize_iso_date(item.get("raw_date"))
        cat_slug, cat_name = detect_category(link, title, snippet, item.get("category_hint", ""))
        sentiment, sentiment_score = analyze_sentiment_simple(f"{title} {snippet}")
        keywords = extract_keywords(f"{title} {title} {snippet}", limit=6)
        tags = list(dict.fromkeys([source_name.split()[0], cat_name, *keywords[:2]]))

        img_small = normalize_whitespace(item.get("image_small", ""))
        img_large = normalize_whitespace(item.get("image_large", "")) or img_small
        if img_small and not is_valid_http_url(img_small):
            img_small = ""
        if img_large and not is_valid_http_url(img_large):
            img_large = ""

        processed.append(
            {
                "id": make_article_id(link),
                "source_name": source_name,
                "source_url": normalize_whitespace(item.get("source_url", "")),
                "category_slug": cat_slug,
                "category_name": cat_name,
                "title": title,
                "link": link,
                "content_snippet": snippet,
                "iso_date": iso_date,
                "display_date": display_date,
                "author": normalize_whitespace(item.get("author", "")) or source_name,
                "image_small": img_small or img_large,
                "image_large": img_large or img_small,
                "read_time": estimate_read_time(snippet),
                "sentiment": sentiment,
                "sentiment_score": sentiment_score,
                "keywords": keywords,
                "tags": tags,
            }
        )

    processed.sort(key=lambda a: a["iso_date"], reverse=True)
    return processed


def save_raw_csv(items: list[dict[str, Any]], path: Path = RAW_CSV_PATH) -> Path:
    """Menyimpan data mentah hasil scraping ke data/raw_data.csv (aman dari CSV Formula Injection)."""
    from modules.security import sanitize_spreadsheet_cell

    ensure_directories()
    with path.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=RAW_CSV_FIELDS, extrasaction="ignore")
        writer.writeheader()
        for item in items:
            safe_row = {k: sanitize_spreadsheet_cell(v) for k, v in item.items()}
            writer.writerow(safe_row)
    return path


def save_processed_csv(items: list[dict[str, Any]], path: Path = PROCESSED_CSV_PATH) -> Path:
    """Menyimpan data bersih hasil preprocessing ke data/processed_data.csv (aman dari CSV Formula Injection)."""
    from modules.security import sanitize_spreadsheet_cell

    ensure_directories()
    with path.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=PROCESSED_CSV_FIELDS, extrasaction="ignore")
        writer.writeheader()
        for item in items:
            row = dict(item)
            row["keywords"] = ", ".join(item.get("keywords", []))
            row["tags"] = ", ".join(item.get("tags", []))
            safe_row = {k: sanitize_spreadsheet_cell(v) for k, v in row.items()}
            writer.writerow(safe_row)
    return path


def organize_articles_by_category(items: list[dict[str, Any]]) -> list[Path]:
    """Mengorganisasi file berita otomatis ke folder data/organized/<tanggal>/<kategori>.csv."""
    ensure_directories()
    today_folder = ORGANIZED_DIR / datetime.now().strftime("%Y-%m-%d")
    today_folder.mkdir(parents=True, exist_ok=True)

    grouped: dict[str, list[dict[str, Any]]] = {}
    for item in items:
        grouped.setdefault(item["category_slug"], []).append(item)

    written: list[Path] = []
    for cat_slug, rows in grouped.items():
        out_path = today_folder / f"{cat_slug}.csv"
        save_processed_csv(rows, out_path)
        written.append(out_path)
    return written
