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

import requests
from bs4 import BeautifulSoup
from defusedxml import ElementTree as SafeET

from modules.config import RAW_CSV_PATH
from modules.preprocessing import save_raw_csv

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
                "image_small": image_url,
                "image_large": image_url,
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
                        "image_small": small or large,
                        "image_large": large or small,
                    }
                )
        except Exception as exc:
            logger.warning("Fallback API %s gagal: %s", ep["url"], exc)
    return collected


def scrape_news(
    categories: list[str] | None = None,
    limit_per_source: int = 12,
    save_csv: bool = True,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Menjalankan scraping multi-sumber berita dan menyimpan data/raw_data.csv."""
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
    if len(raw_items) < 10:
        logger.info("RSS menghasilkan sedikit data (%d), mencoba fallback API.", len(raw_items))
        fallback_items = _fetch_fallback_api(limit_per_endpoint=max(limit_per_source, 15))
        if fallback_items:
            raw_items.extend(fallback_items)
            used_fallback = True

    if save_csv and raw_items:
        save_raw_csv(raw_items, RAW_CSV_PATH)

    summary = {
        "raw_count": len(raw_items),
        "sources_ok": sources_ok,
        "sources_failed": sources_failed,
        "used_fallback_api": used_fallback,
        "raw_csv_path": str(RAW_CSV_PATH),
    }
    return raw_items, summary
