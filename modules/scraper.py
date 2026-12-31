"""Modul web scraping multi-sumber berita Indonesia yang legal & sopan.

Mengambil berita dari feed RSS resmi (CNN Indonesia, Antara News, CNBC Indonesia)
dengan fallback ke API publik berita-indo-api bila RSS tidak dapat dijangkau.
Mematuhi prinsip akses wajar: User-Agent jelas, timeout, dan jeda antar-request.
"""

from __future__ import annotations

import logging
import re
import time
from typing import Any
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit, urlunsplit

import requests
from bs4 import BeautifulSoup
from defusedxml import ElementTree as SafeET

from modules.config import DATA_DIR, RAW_CSV_PATH
from modules.preprocessing import is_disaster_article, save_raw_csv

logger = logging.getLogger(__name__)

HEADERS = {
    "User-Agent": "BeritaKiniUASBot/1.0 (Academic Project - Universitas Pelita Bangsa; RSS Reader)",
    "Accept": "application/rss+xml, application/xml, text/xml, application/json;q=0.9, */*;q=0.8",
}

REQUEST_TIMEOUT = 12
SOURCE_DELAY_SEC = 0.25
MAX_FEED_BYTES = 5 * 1024 * 1024  # 5 MB batas aman per feed RSS/API


def _download_bounded(session: requests.Session, url: str, expected_kind: str, attempts: int = 2) -> bytes:
    """Mengunduh respons HTTP secara streaming (batas 5 MB, cek Content-Type, retry transient)."""
    last_exc: Exception | None = None
    for idx in range(attempts):
        try:
            with session.get(url, timeout=REQUEST_TIMEOUT, stream=True) as resp:
                if resp.status_code in (429, 500, 502, 503, 504) and idx < attempts - 1:
                    time.sleep(0.6 * (2 ** idx))
                    continue
                resp.raise_for_status()
                ctype = (resp.headers.get("Content-Type") or "").lower()
                if expected_kind == "xml" and ctype and not any(t in ctype for t in ("xml", "rss", "atom", "text/plain")):
                    raise ValueError(f"Content-Type tidak sesuai untuk RSS ({ctype}).")
                if expected_kind == "json" and ctype and "json" not in ctype:
                    raise ValueError(f"Content-Type tidak sesuai untuk JSON ({ctype}).")
                chunks: list[bytes] = []
                total = 0
                for chunk in resp.iter_content(chunk_size=16384):
                    if not chunk:
                        continue
                    total += len(chunk)
                    if total > MAX_FEED_BYTES:
                        raise ValueError("Ukuran feed melebihi batas aman 5 MB.")
                    chunks.append(chunk)
                return b"".join(chunks)
        except (requests.Timeout, requests.ConnectionError) as exc:
            last_exc = exc
            if idx < attempts - 1:
                time.sleep(0.6 * (2 ** idx))
                continue
            raise
    raise RuntimeError(f"Gagal mengunduh feed: {last_exc}")

# Daftar sumber RSS publik resmi per media & kategori
RSS_SOURCES: list[dict[str, str]] = [
    {"source_name": "CNN Indonesia", "source_url": "https://www.cnnindonesia.com", "category_hint": "nasional", "feed_url": "https://www.cnnindonesia.com/nasional/rss"},
    {"source_name": "CNN Indonesia", "source_url": "https://www.cnnindonesia.com", "category_hint": "internasional", "feed_url": "https://www.cnnindonesia.com/internasional/rss"},
    {"source_name": "CNN Indonesia", "source_url": "https://www.cnnindonesia.com", "category_hint": "ekonomi", "feed_url": "https://www.cnnindonesia.com/ekonomi/rss"},
    {"source_name": "CNN Indonesia", "source_url": "https://www.cnnindonesia.com", "category_hint": "olahraga", "feed_url": "https://www.cnnindonesia.com/olahraga/rss"},
    {"source_name": "CNN Indonesia", "source_url": "https://www.cnnindonesia.com", "category_hint": "teknologi", "feed_url": "https://www.cnnindonesia.com/teknologi/rss"},
    {"source_name": "CNN Indonesia", "source_url": "https://www.cnnindonesia.com", "category_hint": "hiburan", "feed_url": "https://www.cnnindonesia.com/hiburan/rss"},
    {"source_name": "CNN Indonesia", "source_url": "https://www.cnnindonesia.com", "category_hint": "gaya-hidup", "feed_url": "https://www.cnnindonesia.com/gaya-hidup/rss"},
    {"source_name": "Antara News", "source_url": "https://www.antaranews.com", "category_hint": "nasional", "feed_url": "https://www.antaranews.com/rss/terkini.xml"},
    {"source_name": "Antara News", "source_url": "https://www.antaranews.com", "category_hint": "ekonomi", "feed_url": "https://www.antaranews.com/rss/ekonomi.xml"},
    {"source_name": "Antara News", "source_url": "https://www.antaranews.com", "category_hint": "olahraga", "feed_url": "https://www.antaranews.com/rss/olahraga.xml"},
    {"source_name": "Antara News", "source_url": "https://www.antaranews.com", "category_hint": "teknologi", "feed_url": "https://www.antaranews.com/rss/tekno.xml"},
    {"source_name": "CNBC Indonesia", "source_url": "https://www.cnbcindonesia.com", "category_hint": "ekonomi", "feed_url": "https://www.cnbcindonesia.com/market/rss"},
    {"source_name": "CNBC Indonesia", "source_url": "https://www.cnbcindonesia.com", "category_hint": "teknologi", "feed_url": "https://www.cnbcindonesia.com/tech/rss"},
]

FALLBACK_API_ENDPOINTS: list[dict[str, str]] = [
    {"source_name": "CNN Indonesia", "source_url": "https://www.cnnindonesia.com", "category_hint": "terbaru", "url": "https://berita-indo-api-next.vercel.app/api/cnn-news"},
    {"source_name": "CNN Indonesia", "source_url": "https://www.cnnindonesia.com", "category_hint": "teknologi", "url": "https://berita-indo-api-next.vercel.app/api/cnn-news/teknologi"},
    {"source_name": "CNN Indonesia", "source_url": "https://www.cnnindonesia.com", "category_hint": "ekonomi", "url": "https://berita-indo-api-next.vercel.app/api/cnn-news/ekonomi"},
    {"source_name": "CNN Indonesia", "source_url": "https://www.cnnindonesia.com", "category_hint": "olahraga", "url": "https://berita-indo-api-next.vercel.app/api/cnn-news/olahraga"},
]


def _extract_image_from_rss_item(item: Any, description_raw: str) -> str:
    """Mencari URL gambar dari enclosure, media:content, atau tag <img> di description."""
    enclosure = item.find("enclosure")
    if enclosure is not None and enclosure.attrib.get("url"):
        return enclosure.attrib["url"].strip()

    for child in item:
        tag_lower = child.tag.lower()
        if ("content" in tag_lower or "thumbnail" in tag_lower) and child.attrib.get("url"):
            url = child.attrib["url"].strip()
            if re.search(r"\.(jpe?g|png|webp)", url, re.IGNORECASE) or "media" in tag_lower:
                return url

    if description_raw and "<img" in description_raw.lower():
        soup = BeautifulSoup(description_raw, "html.parser")
        img = soup.find("img")
        if img and img.get("src"):
            return str(img["src"]).strip()

    return ""


def upgrade_detik_image_url(url: str, min_width: int = 1200) -> str:
    """Menaikkan resolusi thumbnail CDN detik.net.id (CNN/CNBC) agar gambar tetap tajam HD."""
    if not url or "detik.net.id" not in url.lower():
        return url
    parts = urlsplit(url.strip())
    query = dict(parse_qsl(parts.query, keep_blank_values=True))
    w_raw = query.get("w")
    if w_raw and w_raw.isdigit() and int(w_raw) < min_width:
        query["w"] = str(min_width)
        query.setdefault("q", "90")
        return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), parts.fragment))
    return url


def _parse_rss_xml(xml_bytes: bytes, source: dict[str, str], limit: int) -> list[dict[str, Any]]:
    """Mem-parsing dokumen XML RSS 2.0 secara aman (defusedxml, anti XXE/XML Bomb)."""
    results: list[dict[str, Any]] = []
    root = SafeET.fromstring(xml_bytes)
    items = root.findall(".//item")
    for item in items[:limit]:
        title = (item.findtext("title") or "").strip()
        link = (item.findtext("link") or "").strip()
        description = (item.findtext("description") or "").strip()
        pub_date = (item.findtext("pubDate") or "").strip()
        author = (item.findtext("author") or source["source_name"]).strip()
        image_url = _extract_image_from_rss_item(item, description)

        results.append(
            {
                "source_name": source["source_name"],
                "source_url": source["source_url"],
                "category_hint": source["category_hint"],
                "title": title,
                "link": link,
                "content_snippet": description,
                "raw_date": pub_date,
                "author": author,
                "image_small": upgrade_detik_image_url(image_url, min_width=650),
                "image_large": upgrade_detik_image_url(image_url, min_width=1200),
            }
        )
    return results


def _fetch_fallback_api(limit_per_endpoint: int = 20) -> list[dict[str, Any]]:
    """Fallback mengambil data dari berita-indo-api-next bila RSS gagal."""
    collected: list[dict[str, Any]] = []
    session = requests.Session()
    session.headers.update(HEADERS)

    for ep in FALLBACK_API_ENDPOINTS:
        try:
            raw_json = _download_bounded(session, ep["url"], expected_kind="json")
            import json as _json

            payload = _json.loads(raw_json.decode("utf-8", errors="replace"))
            for item in (payload.get("data") or [])[:limit_per_endpoint]:
                img = item.get("image") or {}
                small = img.get("small", "") if isinstance(img, dict) else ""
                large = img.get("large", "") if isinstance(img, dict) else ""
                collected.append(
                    {
                        "source_name": ep["source_name"],
                        "source_url": ep["source_url"],
                        "category_hint": ep["category_hint"],
                        "title": item.get("title", ""),
                        "link": item.get("link", ""),
                        "content_snippet": item.get("contentSnippet", ""),
                        "raw_date": item.get("isoDate", ""),
                        "author": ep["source_name"],
                        "image_small": upgrade_detik_image_url(small or large, min_width=650),
                        "image_large": upgrade_detik_image_url(large or small, min_width=1200),
                    }
                )
        except Exception as exc:
            logger.warning("Fallback API %s gagal: %s", ep["url"], exc)
    return collected


DETIK_ARTICLE_URL_RE = re.compile(
    r"https?://(?P<host>[a-z0-9\-]+)\.detik\.com/(?P<path>(?:[a-z0-9\-]+/)*?)d-(?P<id>\d+)"
)
DETIK_REL_DATE_RE = re.compile(r"(\d+)\s*(detik|menit|jam|hari)\s+yang\s+lalu", re.IGNORECASE)
DETIK_ABS_DATE_RE = re.compile(
    r"(\d{1,2})\s+(Jan|Feb|Mar|Apr|Mei|Jun|Jul|Agu|Ags|Sep|Okt|Nov|Des)[a-z]*\s+(\d{4})"
    r"(?:\s+(\d{1,2}):(\d{2}))?",
    re.IGNORECASE,
)
DETIK_MONTH_MAP = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "mei": 5, "jun": 6,
    "jul": 7, "agu": 8, "ags": 8, "sep": 9, "okt": 10, "nov": 11, "des": 12,
}
DETIK_INDEX_URLS = [
    "https://news.detik.com/indeks",
]


def _parse_detik_date_to_iso(raw_text: str) -> str:
    """Mengubah tanggal Indonesia / waktu relatif detik.com menjadi string ISO-8601 UTC."""
    from datetime import datetime, timedelta, timezone

    now = datetime.now(timezone(timedelta(hours=7)))  # WIB
    m = DETIK_ABS_DATE_RE.search(raw_text or "")
    if m:
        day, mon, year, hh, mm = m.groups()
        month = DETIK_MONTH_MAP.get(mon.lower()[:3], 1)
        dt = datetime(int(year), month, int(day), int(hh or 0), int(mm or 0), tzinfo=timezone(timedelta(hours=7)))
        return dt.astimezone(timezone.utc).isoformat()
    m_rel = DETIK_REL_DATE_RE.search(raw_text or "")
    if m_rel:
        n = int(m_rel.group(1))
        unit = m_rel.group(2).lower()
        delta = {
            "detik": timedelta(seconds=n),
            "menit": timedelta(minutes=n),
            "jam": timedelta(hours=n),
            "hari": timedelta(days=n),
        }[unit]
        return (now - delta).astimezone(timezone.utc).isoformat()
    return now.astimezone(timezone.utc).isoformat()


def scrape_detik_disaster_index(
    session: requests.Session,
    max_pages: int = 8,
    target_disaster: int = 25,
    delay: float = 0.6,
) -> tuple[list[dict[str, Any]], int]:
    """Pengembangan langsung scraper UTS detik.com/indeks (HTML BeautifulSoup + gambar HD)."""
    collected: list[dict[str, Any]] = []
    seen_urls: set[str] = set()
    matched = 0
    raw_txt_lines: list[str] = []

    for base_url in DETIK_INDEX_URLS:
        for page in range(1, max_pages + 1):
            if matched >= target_disaster:
                break
            url = base_url if page == 1 else f"{base_url}?page={page}"
            try:
                resp = session.get(url, timeout=REQUEST_TIMEOUT)
                resp.raise_for_status()
                html = resp.text
            except Exception as exc:
                logger.warning("detik.com indeks halaman %d gagal: %s", page, exc)
                break

            soup = BeautifulSoup(html, "html.parser")
            headings = soup.find_all(["h2", "h3"])
            if not headings:
                break
            for h in headings:
                a = h.find("a", href=True)
                if not a:
                    continue
                link = urljoin(url, a["href"]).strip()
                if not DETIK_ARTICLE_URL_RE.search(link) or link in seen_urls:
                    continue
                title = re.sub(r"\s+", " ", a.get_text(" ", strip=True) or a.get("title", "")).strip()
                if not title:
                    continue
                seen_urls.add(link)

                # Cari container kartu artikel terdekat untuk waktu & thumbnail
                container = h
                for parent in h.parents:
                    if parent.name in ("body", "html", "[document]") or len(parent.find_all(["h2", "h3"])) > 1:
                        break
                    container = parent
                meta_text = container.get_text(" ", strip=True).replace(title, " ")
                for el in container.find_all(["span", "time", "div"], title=True):
                    meta_text += " " + str(el.get("title", ""))
                m_date = DETIK_ABS_DATE_RE.search(meta_text) or DETIK_REL_DATE_RE.search(meta_text)
                raw_date_str = m_date.group(0) if m_date else ""
                raw_txt_lines.append(f"{title.replace('||', '|')} || {link} || {raw_date_str}")

                img_tag = container.find("img")
                img_url = ""
                if img_tag:
                    img_url = str(img_tag.get("src") or img_tag.get("data-src") or "").strip()

                item = {
                    "source_name": "detik.com",
                    "source_url": "https://news.detik.com",
                    "category_hint": "bencana-umum",
                    "title": title,
                    "link": link,
                    "content_snippet": title,
                    "raw_date": _parse_detik_date_to_iso(raw_date_str),
                    "author": "detik.com",
                    "image_small": upgrade_detik_image_url(img_url, min_width=650),
                    "image_large": upgrade_detik_image_url(img_url, min_width=1200),
                }
                collected.append(item)
                if is_disaster_article(title):
                    matched += 1
            if page < max_pages and matched < target_disaster:
                time.sleep(delay)

    if raw_txt_lines:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        (DATA_DIR / "raw_data.txt").write_text("\n".join(raw_txt_lines) + "\n", encoding="utf-8")

    return collected, matched


def scrape_news(
    categories: list[str] | None = None,
    limit_per_source: int = 20,
    save_csv: bool = True,
    include_detik: bool = True,
    detik_pages: int = 8,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Menjalankan scraping multi-sumber berita bencana alam (detik.com UTS + RSS resmi)."""
    selected = RSS_SOURCES
    if categories:
        wanted = {c.lower().strip() for c in categories if c.strip()}
        filtered = [s for s in RSS_SOURCES if s["category_hint"] in wanted]
        if filtered:
            selected = filtered

    raw_items: list[dict[str, Any]] = []
    sources_ok: list[str] = []
    sources_failed: list[str] = []

    session = requests.Session()
    session.headers.update(HEADERS)

    # 1. Sumber utama UTS: detik.com/indeks (dipindai untuk berita bencana alam)
    detik_matched = 0
    if include_detik:
        try:
            detik_items, detik_matched = scrape_detik_disaster_index(
                session,
                max_pages=detik_pages,
                target_disaster=max(20, limit_per_source),
            )
            raw_items.extend(detik_items)
            sources_ok.append(f"detik.com indeks ({detik_matched} cocok bencana)")
        except Exception as exc:
            logger.warning("detik.com indeks gagal: %s", exc)
            sources_failed.append(f"detik.com indeks: {exc}")

    # 2. Sumber pengembangan UAS: RSS resmi CNN Indonesia, Antara News, CNBC Indonesia
    for idx, src in enumerate(selected):
        label = f"{src['source_name']} ({src['category_hint']})"
        try:
            xml_bytes = _download_bounded(session, src["feed_url"], expected_kind="xml")
            parsed = _parse_rss_xml(xml_bytes, src, limit=limit_per_source)
            raw_items.extend(parsed)
            sources_ok.append(label)
        except Exception as exc:
            logger.warning("RSS %s gagal: %s", label, exc)
            sources_failed.append(f"{label}: {exc}")
        if idx < len(selected) - 1:
            time.sleep(SOURCE_DELAY_SEC)

    used_fallback = False
    disaster_candidates = sum(
        1 for it in raw_items if is_disaster_article(it.get("title", ""), it.get("content_snippet", ""))
    )
    if disaster_candidates < 5:
        logger.info("Kandidat bencana masih sedikit (%d), mencoba fallback API.", disaster_candidates)
        fallback_items = _fetch_fallback_api(limit_per_endpoint=max(limit_per_source, 20))
        if fallback_items:
            raw_items.extend(fallback_items)
            used_fallback = True

    if save_csv and raw_items:
        save_raw_csv(raw_items, RAW_CSV_PATH)

    summary = {
        "raw_count": len(raw_items),
        "disaster_candidates": disaster_candidates,
        "detik_matched": detik_matched,
        "sources_ok": sources_ok,
        "sources_failed": sources_failed,
        "used_fallback_api": used_fallback,
        "raw_csv_path": str(RAW_CSV_PATH),
    }
    return raw_items, summary
