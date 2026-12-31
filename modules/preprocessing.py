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
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from bs4 import BeautifulSoup

from modules.config import ORGANIZED_DIR, OUTPUT_DIR, PROCESSED_CSV_PATH, RAW_CSV_PATH, ensure_directories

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

MONTH_ABBR_ID = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "mei": 5, "jun": 6,
    "jul": 7, "agu": 8, "ags": 8, "sep": 9, "okt": 10, "nov": 11, "des": 12,
}

# Kategori Bencana Alam — pengembangan langsung dari JENIS di project UTS (detik.com)
CATEGORY_META: dict[str, dict[str, str]] = {
    "banjir": {"name": "Banjir", "color": "#2563eb"},
    "gempa-bumi": {"name": "Gempa Bumi", "color": "#dc2626"},
    "tanah-longsor": {"name": "Tanah Longsor", "color": "#b45309"},
    "tsunami": {"name": "Tsunami", "color": "#0369a1"},
    "erupsi-gunung-api": {"name": "Erupsi Gunung", "color": "#ea580c"},
    "puting-beliung": {"name": "Puting Beliung", "color": "#4f46e5"},
    "kebakaran-hutan": {"name": "Karhutla", "color": "#b91c1c"},
    "kekeringan": {"name": "Kekeringan", "color": "#ca8a04"},
    "bencana-umum": {"name": "Bencana Umum", "color": "#0f766e"},
    "terbaru": {"name": "Terbaru", "color": "#1e88e5"},
}

# Urutan prioritas pencocokan jenis bencana (selaras dengan UTS main.py)
DISASTER_CLASSIFICATION_RULES: list[tuple[str, str]] = [
    ("tsunami", "tsunami"),
    ("likuefaksi", "bencana-umum"),
    ("banjir bandang", "banjir"),
    ("banjir rob", "banjir"),
    ("banjir", "banjir"),
    ("rob", "banjir"),
    ("tanah longsor", "tanah-longsor"),
    ("longsor", "tanah-longsor"),
    ("gempa bumi", "gempa-bumi"),
    ("gempa", "gempa-bumi"),
    ("erupsi", "erupsi-gunung-api"),
    ("letusan", "erupsi-gunung-api"),
    ("gunung meletus", "erupsi-gunung-api"),
    ("lahar", "erupsi-gunung-api"),
    ("puting beliung", "puting-beliung"),
    ("angin kencang", "puting-beliung"),
    ("kebakaran hutan", "kebakaran-hutan"),
    ("karhutla", "kebakaran-hutan"),
    ("kekeringan", "kekeringan"),
    ("abrasi", "bencana-umum"),
    ("cuaca ekstrem", "bencana-umum"),
    ("bnpb", "bencana-umum"),
    ("bpbd", "bencana-umum"),
    ("bmkg", "bencana-umum"),
    ("bencana", "bencana-umum"),
]

# Seluruh kata kunci UTS + pendukung cuaca ekstrem
DISASTER_KEYWORDS: tuple[str, ...] = (
    "banjir", "longsor", "gempa", "tsunami", "erupsi", "letusan",
    "puting beliung", "kekeringan", "karhutla", "kebakaran hutan",
    "likuefaksi", "abrasi", "bencana", "bnpb", "bpbd",
    "bmkg", "banjir bandang", "angin kencang", "gunung meletus", "lahar", "cuaca ekstrem",
)

DISASTER_PATTERN = re.compile(
    r"\b(" + "|".join(re.escape(k) for k in sorted(DISASTER_KEYWORDS, key=len, reverse=True)) + r")\b",
    re.IGNORECASE,
)

# Peta alias URL / kategori lama ke slug bencana
URL_CATEGORY_MAP: dict[str, str] = {
    "banjir": "banjir",
    "gempa": "gempa-bumi",
    "gempa-bumi": "gempa-bumi",
    "longsor": "tanah-longsor",
    "tanah-longsor": "tanah-longsor",
    "tsunami": "tsunami",
    "erupsi": "erupsi-gunung-api",
    "erupsi-gunung-api": "erupsi-gunung-api",
    "puting-beliung": "puting-beliung",
    "karhutla": "kebakaran-hutan",
    "kebakaran-hutan": "kebakaran-hutan",
    "kekeringan": "kekeringan",
    "bencana": "bencana-umum",
    "bencana-umum": "bencana-umum",
}

CATEGORY_KEYWORDS: dict[str, tuple[str, ...]] = {
    "banjir": ("banjir", "banjir bandang", "banjir rob", "terendam", "tanggul jebol"),
    "gempa-bumi": ("gempa", "gempa bumi", "magnitudo", "sesar", "epikentrum"),
    "tanah-longsor": ("longsor", "tanah longsor", "tebing runtuh", "pergerakan tanah"),
    "tsunami": ("tsunami", "gelombang pasang"),
    "erupsi-gunung-api": ("erupsi", "letusan", "gunung meletus", "abu vulkanik", "lahar", "semeru", "merapi", "krakatau"),
    "puting-beliung": ("puting beliung", "angin kencang", "angin ribut", "badai"),
    "kebakaran-hutan": ("karhutla", "kebakaran hutan", "lahan terbakar", "asap kebakaran"),
    "kekeringan": ("kekeringan", "krisis air", "kemarau panjang"),
    "bencana-umum": ("bencana", "bnpb", "bpbd", "bmkg", "likuefaksi", "abrasi", "cuaca ekstrem", "mitigasi", "evakuasi"),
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


def is_disaster_article(title: str, snippet: str = "") -> bool:
    """Memastikan artikel berkaitan dengan bencana alam / cuaca ekstrem / BNPB / BPBD / BMKG."""
    text = f"{title or ''} {snippet or ''}"
    return bool(DISASTER_PATTERN.search(text))


def detect_category(link: str, title: str, snippet: str, category_hint: str = "") -> tuple[str, str]:
    """Menentukan jenis bencana alam berdasarkan judul & ringkasan (selaras dengan UTS main.py)."""
    combined = f"{title or ''} {snippet or ''}".lower()

    # 1. Prioritas aturan klasifikasi UTS pada judul terlebih dahulu
    title_low = (title or "").lower()
    for kunci, slug in DISASTER_CLASSIFICATION_RULES:
        if re.search(rf"\b{re.escape(kunci)}\b", title_low):
            return slug, CATEGORY_META[slug]["name"]

    # 2. Cek pada judul + ringkasan
    for kunci, slug in DISASTER_CLASSIFICATION_RULES:
        if re.search(rf"\b{re.escape(kunci)}\b", combined):
            return slug, CATEGORY_META[slug]["name"]

    # 3. Fallback ke skor keyword atau hint
    kw_slug = _score_category_keywords(combined)
    if kw_slug and kw_slug in CATEGORY_META:
        return kw_slug, CATEGORY_META[kw_slug]["name"]

    hint_slug = slugify(category_hint)
    if hint_slug in CATEGORY_META and hint_slug != "terbaru":
        return hint_slug, CATEGORY_META[hint_slug]["name"]
    if hint_slug in URL_CATEGORY_MAP:
        slug = URL_CATEGORY_MAP[hint_slug]
        return slug, CATEGORY_META[slug]["name"]

    return "bencana-umum", CATEGORY_META["bencana-umum"]["name"]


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
    disaster_only: bool = True,
) -> list[dict[str, Any]]:
    """Membersihkan, memvalidasi, menyaring berita bencana alam, dan menghapus duplikat."""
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

        # Filter utama: hanya loloskan berita bencana alam (pengembangan langsung dari UTS)
        if disaster_only and not is_disaster_article(title, snippet):
            continue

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


def save_uts_compatible_outputs(items: list[dict[str, Any]], raw_count: int = 0) -> tuple[Path, Path]:
    """Menyimpan output/hasil_scraping.csv & output/laporan.txt sesuai format project UTS."""
    from collections import defaultdict
    from modules.security import sanitize_spreadsheet_cell

    ensure_directories()
    csv_path = OUTPUT_DIR / "hasil_scraping.csv"
    with csv_path.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=["id", "judul", "tanggal", "kategori", "subkanal", "jenis_bencana", "url"],
        )
        writer.writeheader()
        for a in items:
            row = {
                "id": a.get("id", ""),
                "judul": sanitize_spreadsheet_cell(a.get("title", "")),
                "tanggal": a.get("iso_date", "")[:16].replace("T", " "),
                "kategori": a.get("source_name", "news"),
                "subkanal": a.get("category_slug", "bencana-umum"),
                "jenis_bencana": a.get("category_name", "Bencana Umum").lower(),
                "url": sanitize_spreadsheet_cell(a.get("link", "")),
            }
            writer.writerow(row)

    per_jenis: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for a in items:
        per_jenis[a.get("category_name", "Bencana Umum").lower()].append(a)

    laporan_path = OUTPUT_DIR / "laporan.txt"
    with laporan_path.open("w", encoding="utf-8") as f:
        f.write("LAPORAN BERITA BENCANA ALAM - Multi-Sumber (detik.com, CNN, Antara, CNBC)\n")
        f.write(f"Dibuat       : {datetime.now().strftime('%Y-%m-%d %H:%M')} WIB\n")
        f.write(f"Dipindai     : {raw_count or len(items)} artikel\n")
        f.write(f"Berita bencana: {len(items)} artikel\n\n")
        for jenis, rows in sorted(per_jenis.items(), key=lambda x: -len(x[1])):
            f.write(f"== {jenis} ({len(rows)}) ==\n")
            for r in rows:
                tgl = r.get("iso_date", "")[:16].replace("T", " ")
                f.write(f"- [{tgl}] {r.get('title', '')}\n  {r.get('link', '')}\n")
            f.write("\n")

    return csv_path, laporan_path
