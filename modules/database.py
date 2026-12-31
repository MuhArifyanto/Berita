"""Modul database relasional SQLite (Chapter 16: CRUD & JOIN) dan Backup Otomatis.

Mengelola tabel sources, categories, articles, comments, ocr_results, subscribers,
alert_rules, scrape_logs, dan notification_logs dengan relasi foreign key serta
query JOIN untuk menyajikan data berita, analitik, dan pencocokan hasil OCR.
"""

from __future__ import annotations

import json
import re
import secrets
import shutil
import sqlite3
import zipfile
from collections import Counter
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from modules.config import (
    BACKUP_DIR,
    DATA_DIR,
    DB_BACKUP_PATH,
    DB_PATH,
    OUTPUT_DIR,
    ZIP_BACKUP_PATH,
    ensure_directories,
)
from modules.preprocessing import (
    CATEGORY_META,
    analyze_sentiment_simple,
    estimate_read_time,
    extract_keywords,
    is_valid_http_url,
    make_article_id,
    normalize_iso_date,
    slugify,
)
from modules.security import (
    atomic_replace_path,
    escape_like_pattern,
    is_forbidden_secret_file,
)

DEFAULT_ALERT_KEYWORDS = [
    ("BMKG", "log"),
    ("BNPB", "log"),
    ("gempa", "log"),
    ("tsunami", "log"),
    ("banjir", "log"),
    ("longsor", "log"),
    ("erupsi", "log"),
    ("karhutla", "log"),
    ("puting beliung", "log"),
]

BACKUP_RETENTION_COUNT = 5


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


@contextmanager
def get_connection(db_path: Path = DB_PATH) -> Iterator[sqlite3.Connection]:
    """Context manager koneksi SQLite dengan WAL mode, busy timeout, dan foreign keys."""
    ensure_directories()
    conn = sqlite3.connect(str(db_path), timeout=20.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA busy_timeout = 10000;")
    try:
        conn.execute("PRAGMA journal_mode = WAL;")
        conn.execute("PRAGMA synchronous = NORMAL;")
    except sqlite3.OperationalError:
        pass
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db(db_path: Path = DB_PATH) -> None:
    """Membuat skema tabel relasional dan mengisi data master awal (seed)."""
    with get_connection(db_path) as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS sources (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE,
                base_url TEXT DEFAULT '',
                feed_type TEXT DEFAULT 'RSS',
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS categories (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                slug TEXT NOT NULL UNIQUE,
                name TEXT NOT NULL,
                color TEXT NOT NULL DEFAULT '#1e88e5',
                description TEXT DEFAULT ''
            );

            CREATE TABLE IF NOT EXISTS articles (
                id TEXT PRIMARY KEY,
                source_id INTEGER NOT NULL,
                category_id INTEGER NOT NULL,
                title TEXT NOT NULL,
                link TEXT NOT NULL UNIQUE,
                content_snippet TEXT NOT NULL,
                iso_date TEXT NOT NULL,
                display_date TEXT NOT NULL,
                author TEXT NOT NULL,
                image_small TEXT DEFAULT '',
                image_large TEXT DEFAULT '',
                read_time INTEGER NOT NULL DEFAULT 2,
                sentiment TEXT NOT NULL DEFAULT 'Netral',
                sentiment_score REAL NOT NULL DEFAULT 0.0,
                keywords_json TEXT NOT NULL DEFAULT '[]',
                tags_json TEXT NOT NULL DEFAULT '[]',
                view_count INTEGER NOT NULL DEFAULT 0,
                is_bookmarked INTEGER NOT NULL DEFAULT 0,
                ai_summary TEXT DEFAULT '',
                scraped_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY (source_id) REFERENCES sources(id),
                FOREIGN KEY (category_id) REFERENCES categories(id)
            );

            CREATE TABLE IF NOT EXISTS comments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                article_id TEXT NOT NULL,
                parent_id INTEGER,
                author_name TEXT NOT NULL,
                body TEXT NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY (article_id) REFERENCES articles(id) ON DELETE CASCADE,
                FOREIGN KEY (parent_id) REFERENCES comments(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS ocr_results (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                filename TEXT NOT NULL,
                image_path TEXT DEFAULT '',
                mode TEXT NOT NULL,
                ocr_text TEXT DEFAULT '',
                ocr_confidence REAL DEFAULT 0.0,
                ocr_word_count INTEGER DEFAULT 0,
                vlm_text TEXT DEFAULT '',
                corrected_text TEXT DEFAULT '',
                headline TEXT DEFAULT '',
                summary TEXT DEFAULT '',
                category TEXT DEFAULT '',
                sentiment TEXT DEFAULT '',
                entities_json TEXT DEFAULT '[]',
                keywords_json TEXT DEFAULT '[]',
                comparison_notes TEXT DEFAULT '',
                model_used TEXT DEFAULT '',
                matched_article_ids_json TEXT DEFAULT '[]',
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS subscribers (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                email TEXT NOT NULL UNIQUE,
                name TEXT DEFAULT 'Pembaca',
                is_active INTEGER NOT NULL DEFAULT 1,
                keywords_json TEXT NOT NULL DEFAULT '[]',
                unsubscribe_token TEXT DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT DEFAULT ''
            );

            CREATE TABLE IF NOT EXISTS subscriber_categories (
                subscriber_id INTEGER NOT NULL,
                category_id INTEGER NOT NULL,
                PRIMARY KEY (subscriber_id, category_id),
                FOREIGN KEY (subscriber_id) REFERENCES subscribers(id) ON DELETE CASCADE,
                FOREIGN KEY (category_id) REFERENCES categories(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS alert_rules (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                keyword TEXT NOT NULL UNIQUE,
                channel TEXT NOT NULL DEFAULT 'log',
                is_active INTEGER NOT NULL DEFAULT 1,
                source TEXT NOT NULL DEFAULT 'local',
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS scrape_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                trigger_type TEXT NOT NULL,
                raw_count INTEGER DEFAULT 0,
                processed_count INTEGER DEFAULT 0,
                new_inserted INTEGER DEFAULT 0,
                alerts_triggered INTEGER DEFAULT 0,
                excel_path TEXT DEFAULT '',
                sheets_synced INTEGER DEFAULT 0,
                backup_path TEXT DEFAULT '',
                status TEXT NOT NULL,
                message TEXT DEFAULT '',
                duration_sec REAL DEFAULT 0.0,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS notification_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                channel TEXT NOT NULL,
                recipient TEXT NOT NULL,
                subject TEXT NOT NULL,
                message TEXT NOT NULL,
                status TEXT NOT NULL,
                trigger_event TEXT DEFAULT 'system',
                created_at TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_articles_date ON articles(iso_date DESC);
            CREATE INDEX IF NOT EXISTS idx_articles_cat ON articles(category_id);
            CREATE INDEX IF NOT EXISTS idx_articles_views ON articles(view_count DESC);
            """
        )

        # Seed kategori default
        for slug, meta in CATEGORY_META.items():
            conn.execute(
                """
                INSERT OR IGNORE INTO categories (slug, name, color, description)
                VALUES (?, ?, ?, ?)
                """,
                (slug, meta["name"], meta["color"], f"Berita kategori {meta['name']}"),
            )

        # Migrasi aman kolom baru pada tabel subscribers untuk DB yang sudah ada
        existing_sub_cols = {r["name"] for r in conn.execute("PRAGMA table_info(subscribers)").fetchall()}
        if "keywords_json" not in existing_sub_cols:
            conn.execute("ALTER TABLE subscribers ADD COLUMN keywords_json TEXT NOT NULL DEFAULT '[]'")
        if "unsubscribe_token" not in existing_sub_cols:
            conn.execute("ALTER TABLE subscribers ADD COLUMN unsubscribe_token TEXT DEFAULT ''")
        if "updated_at" not in existing_sub_cols:
            conn.execute("ALTER TABLE subscribers ADD COLUMN updated_at TEXT DEFAULT ''")

        # Migrasi aman kolom analisis bencana terstruktur pada ocr_results
        existing_ocr_cols = {r["name"] for r in conn.execute("PRAGMA table_info(ocr_results)").fetchall()}
        if "analysis_json" not in existing_ocr_cols:
            conn.execute("ALTER TABLE ocr_results ADD COLUMN analysis_json TEXT DEFAULT '{}'")

        # Seed aturan keyword alert awal
        now = _now_iso()
        for kw, channel in DEFAULT_ALERT_KEYWORDS:
            conn.execute(
                """
                INSERT OR IGNORE INTO alert_rules (keyword, channel, is_active, source, created_at)
                VALUES (?, ?, 1, 'seed', ?)
                """,
                (kw, channel, now),
            )


def _get_or_create_source(conn: sqlite3.Connection, name: str, base_url: str = "") -> int:
    clean_name = (name or "CNN Indonesia").strip()
    row = conn.execute("SELECT id FROM sources WHERE name = ?", (clean_name,)).fetchone()
    if row:
        return int(row["id"])
    cur = conn.execute(
        "INSERT INTO sources (name, base_url, feed_type, created_at) VALUES (?, ?, 'RSS', ?)",
        (clean_name, base_url, _now_iso()),
    )
    return int(cur.lastrowid)


def _get_or_create_category(conn: sqlite3.Connection, slug: str, name: str = "") -> int:
    clean_slug = slugify(slug)
    row = conn.execute("SELECT id FROM categories WHERE slug = ?", (clean_slug,)).fetchone()
    if row:
        return int(row["id"])
    meta = CATEGORY_META.get(clean_slug, {"name": name or clean_slug.title(), "color": "#1e88e5"})
    cur = conn.execute(
        "INSERT INTO categories (slug, name, color, description) VALUES (?, ?, ?, ?)",
        (clean_slug, meta["name"], meta["color"], f"Berita kategori {meta['name']}"),
    )
    return int(cur.lastrowid)


def _row_to_article(row: sqlite3.Row) -> dict[str, Any]:
    keywords = json.loads(row["keywords_json"] or "[]")
    tags = json.loads(row["tags_json"] or "[]")
    return {
        "id": row["id"],
        "title": row["title"],
        "link": row["link"],
        "contentSnippet": row["content_snippet"],
        "excerpt": row["content_snippet"],
        "isoDate": row["iso_date"],
        "date": row["display_date"],
        "category": row["category_name"],
        "categorySlug": row["category_slug"],
        "categoryColor": row["category_color"],
        "author": row["author"],
        "sourceName": row["source_name"],
        "sourceUrl": row["source_url"],
        "image": {
            "small": row["image_small"],
            "large": row["image_large"],
        },
        "readTime": row["read_time"],
        "sentiment": row["sentiment"],
        "sentimentScore": row["sentiment_score"],
        "keywords": keywords,
        "tags": tags,
        "viewCount": row["view_count"],
        "isBookmarked": bool(row["is_bookmarked"]),
        "aiSummary": row["ai_summary"] or "",
        "commentCount": row["comment_count"] if "comment_count" in row.keys() else 0,
        "scrapedAt": row["scraped_at"],
    }


def upsert_articles(items: list[dict[str, Any]], db_path: Path = DB_PATH) -> dict[str, Any]:
    """Menyimpan atau memperbarui batch artikel hasil preprocessing ke SQLite."""
    init_db(db_path)
    inserted_articles: list[dict[str, Any]] = []
    updated_count = 0
    now = _now_iso()

    with get_connection(db_path) as conn:
        for item in items:
            source_id = _get_or_create_source(conn, item.get("source_name", "CNN Indonesia"), item.get("source_url", ""))
            category_id = _get_or_create_category(conn, item.get("category_slug", "nasional"), item.get("category_name", ""))
            existing = conn.execute("SELECT id FROM articles WHERE id = ? OR link = ?", (item["id"], item["link"])).fetchone()

            if existing:
                conn.execute(
                    """
                    UPDATE articles
                    SET source_id = ?, category_id = ?, title = ?, content_snippet = ?,
                        iso_date = ?, display_date = ?, author = ?,
                        image_small = COALESCE(NULLIF(?, ''), image_small),
                        image_large = COALESCE(NULLIF(?, ''), image_large),
                        read_time = ?, sentiment = ?, sentiment_score = ?,
                        keywords_json = ?, tags_json = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (
                        source_id,
                        category_id,
                        item["title"],
                        item["content_snippet"],
                        item["iso_date"],
                        item["display_date"],
                        item.get("author", item.get("source_name", "Redaksi")),
                        item.get("image_small", ""),
                        item.get("image_large", ""),
                        int(item.get("read_time", 2)),
                        item.get("sentiment", "Netral"),
                        float(item.get("sentiment_score", 0.0)),
                        json.dumps(item.get("keywords", []), ensure_ascii=False),
                        json.dumps(item.get("tags", []), ensure_ascii=False),
                        now,
                        existing["id"],
                    ),
                )
                updated_count += 1
            else:
                conn.execute(
                    """
                    INSERT INTO articles (
                        id, source_id, category_id, title, link, content_snippet,
                        iso_date, display_date, author, image_small, image_large,
                        read_time, sentiment, sentiment_score, keywords_json, tags_json,
                        view_count, is_bookmarked, ai_summary, scraped_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 0, '', ?, ?)
                    """,
                    (
                        item["id"],
                        source_id,
                        category_id,
                        item["title"],
                        item["link"],
                        item["content_snippet"],
                        item["iso_date"],
                        item["display_date"],
                        item.get("author", item.get("source_name", "Redaksi")),
                        item.get("image_small", ""),
                        item.get("image_large", ""),
                        int(item.get("read_time", 2)),
                        item.get("sentiment", "Netral"),
                        float(item.get("sentiment_score", 0.0)),
                        json.dumps(item.get("keywords", []), ensure_ascii=False),
                        json.dumps(item.get("tags", []), ensure_ascii=False),
                        now,
                        now,
                    ),
                )
                inserted_articles.append(item)

    return {
        "inserted_count": len(inserted_articles),
        "updated_count": updated_count,
        "inserted_articles": inserted_articles,
    }


def create_article(payload: dict[str, Any], db_path: Path = DB_PATH) -> dict[str, Any]:
    """CRUD Create: menambah artikel manual dari Automation Studio."""
    init_db(db_path)
    title = (payload.get("title") or "").strip()
    link = (payload.get("link") or "").strip()
    snippet = (payload.get("contentSnippet") or payload.get("content_snippet") or title).strip()
    if not title or not link:
        raise ValueError("Judul dan URL artikel wajib diisi.")
    if not is_valid_http_url(link):
        raise ValueError("URL artikel harus menggunakan protokol http:// atau https://.")
    image_url_raw = (payload.get("imageUrl") or "").strip()
    if image_url_raw and not is_valid_http_url(image_url_raw):
        raise ValueError("URL gambar harus menggunakan protokol http:// atau https://.")

    iso_date, display_date = normalize_iso_date(payload.get("isoDate") or payload.get("iso_date"))
    cat_slug = slugify(payload.get("categorySlug") or payload.get("category") or "nasional")
    source_name = (payload.get("sourceName") or "Input Manual").strip()
    sentiment, sentiment_score = analyze_sentiment_simple(f"{title} {snippet}")
    keywords = extract_keywords(f"{title} {snippet}", limit=6)
    art_id = make_article_id(link)
    now = _now_iso()

    with get_connection(db_path) as conn:
        source_id = _get_or_create_source(conn, source_name, "")
        cat_id = _get_or_create_category(conn, cat_slug, payload.get("category", ""))
        image_url = image_url_raw
        conn.execute(
            """
            INSERT INTO articles (
                id, source_id, category_id, title, link, content_snippet,
                iso_date, display_date, author, image_small, image_large,
                read_time, sentiment, sentiment_score, keywords_json, tags_json,
                view_count, is_bookmarked, ai_summary, scraped_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 0, '', ?, ?)
            """,
            (
                art_id,
                source_id,
                cat_id,
                title,
                link,
                snippet,
                iso_date,
                display_date,
                (payload.get("author") or source_name).strip(),
                image_url,
                image_url,
                estimate_read_time(snippet),
                sentiment,
                sentiment_score,
                json.dumps(keywords, ensure_ascii=False),
                json.dumps([source_name, CATEGORY_META.get(cat_slug, {}).get("name", cat_slug.title())], ensure_ascii=False),
                now,
                now,
            ),
        )
    return get_article_by_id(art_id, increment_view=False, db_path=db_path) or {}


def get_articles(
    category: str | None = None,
    search: str | None = None,
    sentiment: str | None = None,
    bookmarked_only: bool = False,
    sort: str = "latest",
    limit: int = 50,
    offset: int = 0,
    db_path: Path = DB_PATH,
) -> tuple[list[dict[str, Any]], int]:
    """CRUD Read + multi-table JOIN (articles JOIN categories JOIN sources LEFT JOIN comments)."""
    init_db(db_path)
    conditions: list[str] = []
    params: list[Any] = []

    if category and category.lower() not in ("all", "semua", "terbaru"):
        conditions.append("c.slug = ?")
        params.append(slugify(category))

    if search and search.strip():
        escaped = escape_like_pattern(search.strip())
        like = f"%{escaped}%"
        conditions.append(
            "(a.title LIKE ? ESCAPE '\\' OR a.content_snippet LIKE ? ESCAPE '\\' "
            "OR a.keywords_json LIKE ? ESCAPE '\\' OR c.name LIKE ? ESCAPE '\\')"
        )
        params.extend([like, like, like, like])

    if sentiment and sentiment.lower() not in ("all", "semua"):
        conditions.append("LOWER(a.sentiment) = ?")
        params.append(sentiment.lower().strip())

    if bookmarked_only:
        conditions.append("a.is_bookmarked = 1")

    where_sql = f"WHERE {' AND '.join(conditions)}" if conditions else ""
    order_sql = "ORDER BY a.view_count DESC, a.iso_date DESC" if sort == "popular" else "ORDER BY a.iso_date DESC"

    base_from = """
        FROM articles a
        INNER JOIN categories c ON a.category_id = c.id
        INNER JOIN sources s ON a.source_id = s.id
    """

    with get_connection(db_path) as conn:
        total = int(conn.execute(f"SELECT COUNT(*) {base_from} {where_sql}", params).fetchone()[0])
        rows = conn.execute(
            f"""
            SELECT
                a.*,
                c.slug AS category_slug,
                c.name AS category_name,
                c.color AS category_color,
                s.name AS source_name,
                s.base_url AS source_url,
                (SELECT COUNT(*) FROM comments cm WHERE cm.article_id = a.id) AS comment_count
            {base_from}
            {where_sql}
            {order_sql}
            LIMIT ? OFFSET ?
            """,
            [*params, limit, offset],
        ).fetchall()

    return [_row_to_article(r) for r in rows], total


def get_article_by_id(
    article_id: str,
    increment_view: bool = False,
    db_path: Path = DB_PATH,
) -> dict[str, Any] | None:
    """Mengambil 1 artikel JOIN kategori/sumber dan opsional menambah view_count."""
    init_db(db_path)
    with get_connection(db_path) as conn:
        if increment_view:
            conn.execute("UPDATE articles SET view_count = view_count + 1 WHERE id = ?", (article_id,))
        row = conn.execute(
            """
            SELECT
                a.*,
                c.slug AS category_slug,
                c.name AS category_name,
                c.color AS category_color,
                s.name AS source_name,
                s.base_url AS source_url,
                (SELECT COUNT(*) FROM comments cm WHERE cm.article_id = a.id) AS comment_count
            FROM articles a
            INNER JOIN categories c ON a.category_id = c.id
            INNER JOIN sources s ON a.source_id = s.id
            WHERE a.id = ?
            """,
            (article_id,),
        ).fetchone()
    return _row_to_article(row) if row else None


def update_article(article_id: str, payload: dict[str, Any], db_path: Path = DB_PATH) -> dict[str, Any] | None:
    """CRUD Update: memperbarui judul, kategori, bookmark, ringkasan AI, atau tag."""
    init_db(db_path)
    with get_connection(db_path) as conn:
        existing = conn.execute("SELECT id FROM articles WHERE id = ?", (article_id,)).fetchone()
        if not existing:
            return None

        updates: list[str] = ["updated_at = ?"]
        params: list[Any] = [_now_iso()]

        if "title" in payload and payload["title"]:
            updates.append("title = ?")
            params.append(str(payload["title"]).strip())
        if "contentSnippet" in payload and payload["contentSnippet"] is not None:
            updates.append("content_snippet = ?")
            params.append(str(payload["contentSnippet"]).strip())
        if "categorySlug" in payload and payload["categorySlug"]:
            cat_id = _get_or_create_category(conn, str(payload["categorySlug"]))
            updates.append("category_id = ?")
            params.append(cat_id)
        if "isBookmarked" in payload:
            updates.append("is_bookmarked = ?")
            params.append(1 if payload["isBookmarked"] else 0)
        if "aiSummary" in payload:
            updates.append("ai_summary = ?")
            params.append(str(payload["aiSummary"]))
        if "sentiment" in payload and payload["sentiment"] in ("Positif", "Netral", "Negatif"):
            updates.append("sentiment = ?")
            params.append(payload["sentiment"])
        if "tags" in payload and isinstance(payload["tags"], list):
            updates.append("tags_json = ?")
            params.append(json.dumps([str(t).strip() for t in payload["tags"] if str(t).strip()], ensure_ascii=False))

        params.append(article_id)
        conn.execute(f"UPDATE articles SET {', '.join(updates)} WHERE id = ?", params)

    return get_article_by_id(article_id, increment_view=False, db_path=db_path)


def delete_article(article_id: str, db_path: Path = DB_PATH) -> bool:
    """CRUD Delete: menghapus artikel dari SQLite (beserta komentar via CASCADE)."""
    init_db(db_path)
    with get_connection(db_path) as conn:
        cur = conn.execute("DELETE FROM articles WHERE id = ?", (article_id,))
        return cur.rowcount > 0


# ---------- Comments CRUD ----------

def get_comments(article_id: str, db_path: Path = DB_PATH) -> list[dict[str, Any]]:
    init_db(db_path)
    with get_connection(db_path) as conn:
        rows = conn.execute(
            """
            SELECT id, article_id, parent_id, author_name, body, created_at
            FROM comments
            WHERE article_id = ?
            ORDER BY created_at DESC, id DESC
            """,
            (article_id,),
        ).fetchall()
    return [dict(r) for r in rows]


def add_comment(
    article_id: str,
    author_name: str,
    body: str,
    parent_id: int | None = None,
    db_path: Path = DB_PATH,
) -> dict[str, Any]:
    init_db(db_path)
    clean_body = (body or "").strip()
    clean_author = (author_name or "Pembaca").strip()[:60] or "Pembaca"
    if not clean_body:
        raise ValueError("Isi komentar tidak boleh kosong.")
    now = _now_iso()
    with get_connection(db_path) as conn:
        if not conn.execute("SELECT 1 FROM articles WHERE id = ?", (article_id,)).fetchone():
            raise LookupError("Artikel tidak ditemukan di database.")
        if parent_id is not None:
            parent_row = conn.execute(
                "SELECT article_id FROM comments WHERE id = ?", (parent_id,)
            ).fetchone()
            if not parent_row or parent_row["article_id"] != article_id:
                raise ValueError("Komentar induk tidak valid untuk artikel ini.")
        cur = conn.execute(
            "INSERT INTO comments (article_id, parent_id, author_name, body, created_at) VALUES (?, ?, ?, ?, ?)",
            (article_id, parent_id, clean_author, clean_body, now),
        )
        new_id = int(cur.lastrowid)
    return {
        "id": new_id,
        "article_id": article_id,
        "parent_id": parent_id,
        "author_name": clean_author,
        "body": clean_body,
        "created_at": now,
    }


def delete_comment(comment_id: int, db_path: Path = DB_PATH) -> bool:
    init_db(db_path)
    with get_connection(db_path) as conn:
        cur = conn.execute("DELETE FROM comments WHERE id = ?", (comment_id,))
        return cur.rowcount > 0


# ---------- OCR Results ----------

def find_related_articles_by_keywords(
    keywords: list[str],
    limit: int = 5,
    category_slug: str = "",
    db_path: Path = DB_PATH,
) -> list[dict[str, Any]]:
    """Mencocokkan hasil OCR/VLM dengan artikel SQLite (prioritas kategori bencana yang sama)."""
    clean_kws = [k.strip().lower() for k in keywords if k and len(k.strip()) >= 3][:8]
    if not clean_kws and not category_slug:
        return []
    init_db(db_path)
    clauses_parts = []
    params: list[Any] = []
    for kw in clean_kws:
        clauses_parts.append(
            "LOWER(a.title) LIKE ? ESCAPE '\\' OR LOWER(a.content_snippet) LIKE ? ESCAPE '\\' "
            "OR LOWER(a.keywords_json) LIKE ? ESCAPE '\\'"
        )
        like = f"%{escape_like_pattern(kw)}%"
        params.extend([like, like, like])
    if category_slug and category_slug != "bencana-umum":
        clauses_parts.append("c.slug = ?")
        params.append(category_slug)
    where_sql = " OR ".join(clauses_parts) if clauses_parts else "1=1"
    order_prefix = "CASE WHEN c.slug = ? THEN 0 ELSE 1 END, " if category_slug else ""
    order_params = [category_slug] if category_slug else []
    with get_connection(db_path) as conn:
        rows = conn.execute(
            f"""
            SELECT
                a.*,
                c.slug AS category_slug,
                c.name AS category_name,
                c.color AS category_color,
                s.name AS source_name,
                s.base_url AS source_url,
                (SELECT COUNT(*) FROM comments cm WHERE cm.article_id = a.id) AS comment_count
            FROM articles a
            INNER JOIN categories c ON a.category_id = c.id
            INNER JOIN sources s ON a.source_id = s.id
            WHERE {where_sql}
            ORDER BY {order_prefix}a.iso_date DESC
            LIMIT ?
            """,
            [*params, *order_params, limit],
        ).fetchall()
    return [_row_to_article(r) for r in rows]


def save_ocr_result(record: dict[str, Any], db_path: Path = DB_PATH) -> int:
    init_db(db_path)
    analysis_payload = record.get("analysis") if isinstance(record.get("analysis"), dict) else {}
    with get_connection(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO ocr_results (
                filename, image_path, mode, ocr_text, ocr_confidence, ocr_word_count,
                vlm_text, corrected_text, headline, summary, category, sentiment,
                entities_json, keywords_json, comparison_notes, model_used,
                matched_article_ids_json, analysis_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                record.get("filename", ""),
                record.get("image_path", ""),
                record.get("mode", "hybrid_compare"),
                record.get("ocr_text", ""),
                float(record.get("ocr_confidence", 0.0)),
                int(record.get("ocr_word_count", 0)),
                record.get("vlm_text", ""),
                record.get("corrected_text", ""),
                record.get("headline", ""),
                record.get("summary", ""),
                record.get("category", ""),
                record.get("sentiment", ""),
                json.dumps(record.get("entities", []), ensure_ascii=False),
                json.dumps(record.get("keywords", []), ensure_ascii=False),
                record.get("comparison_notes", ""),
                record.get("model_used", ""),
                json.dumps(record.get("matched_article_ids", []), ensure_ascii=False),
                json.dumps(analysis_payload, ensure_ascii=False),
                _now_iso(),
            ),
        )
        return int(cur.lastrowid)


def get_ocr_results(limit: int = 30, db_path: Path = DB_PATH) -> list[dict[str, Any]]:
    init_db(db_path)
    with get_connection(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM ocr_results ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
    results = []
    for r in rows:
        item = dict(r)
        item["entities"] = json.loads(item.pop("entities_json", "[]") or "[]")
        item["keywords"] = json.loads(item.pop("keywords_json", "[]") or "[]")
        item["matched_article_ids"] = json.loads(item.pop("matched_article_ids_json", "[]") or "[]")
        try:
            analysis = json.loads(item.pop("analysis_json", "{}") or "{}")
            if not isinstance(analysis, dict):
                analysis = {}
        except json.JSONDecodeError:
            analysis = {}
        item["analysis"] = analysis
        item["image_type"] = analysis.get("image_type", "")
        item["severity"] = analysis.get("severity", "")
        item["location_hint"] = analysis.get("location_hint", "")
        item["impacts"] = analysis.get("impacts", [])
        item["recommendations"] = analysis.get("recommendations", [])
        item["ocr_clean_text"] = analysis.get("ocr_clean_text", "")
        item["ocr_readable_count"] = analysis.get("ocr_readable_count", 0)
        results.append(item)
    return results


# ---------- Subscribers & Alert Rules ----------

_EMAIL_RE = re.compile(r"^[^@\s\r\n]+@[^@\s\r\n]+\.[^@\s\r\n]+$")


def add_subscriber(
    email: str,
    name: str = "Pembaca",
    categories: list[str] | None = None,
    keywords: list[str] | None = None,
    db_path: Path = DB_PATH,
) -> dict[str, Any]:
    """Menyimpan/memperbarui subscriber beserta preferensi kategori (JOIN) & keyword."""
    init_db(db_path)
    clean_email = (email or "").strip().lower()
    if len(clean_email) > 120 or not _EMAIL_RE.match(clean_email):
        raise ValueError("Format alamat email tidak valid.")

    clean_name = re.sub(r"[\r\n\x00]+", " ", (name or "Pembaca").strip())[:60] or "Pembaca"
    clean_cats = list(dict.fromkeys(slugify(c) for c in (categories or []) if c and str(c).strip()))
    clean_kws = list(
        dict.fromkeys(
            re.sub(r"[\r\n\x00]+", " ", str(k).strip())[:40]
            for k in (keywords or [])
            if str(k).strip()
        )
    )[:10]

    now = _now_iso()
    with get_connection(db_path) as conn:
        existing = conn.execute(
            "SELECT id, unsubscribe_token FROM subscribers WHERE email = ?", (clean_email,)
        ).fetchone()
        token = (
            existing["unsubscribe_token"]
            if (existing and existing["unsubscribe_token"])
            else secrets.token_urlsafe(24)
        )

        if existing:
            sub_id = int(existing["id"])
            conn.execute(
                """
                UPDATE subscribers
                SET name = ?, is_active = 1, keywords_json = ?, unsubscribe_token = ?, updated_at = ?
                WHERE id = ?
                """,
                (clean_name, json.dumps(clean_kws, ensure_ascii=False), token, now, sub_id),
            )
        else:
            cur = conn.execute(
                """
                INSERT INTO subscribers (email, name, is_active, keywords_json, unsubscribe_token, created_at, updated_at)
                VALUES (?, ?, 1, ?, ?, ?, ?)
                """,
                (clean_email, clean_name, json.dumps(clean_kws, ensure_ascii=False), token, now, now),
            )
            sub_id = int(cur.lastrowid)

        # Perbarui relasi tabel subscriber_categories (SQLite JOIN)
        conn.execute("DELETE FROM subscriber_categories WHERE subscriber_id = ?", (sub_id,))
        for slug in clean_cats:
            if slug == "terbaru":
                continue
            cat_row = conn.execute("SELECT id FROM categories WHERE slug = ?", (slug,)).fetchone()
            if cat_row:
                conn.execute(
                    "INSERT OR IGNORE INTO subscriber_categories (subscriber_id, category_id) VALUES (?, ?)",
                    (sub_id, int(cat_row["id"])),
                )

    items = get_subscribers(active_only=False, include_tokens=True, db_path=db_path)
    return next((s for s in items if s["id"] == sub_id), {"id": sub_id, "email": clean_email, "name": clean_name, "is_active": 1, "categories": [], "category_names": [], "keywords": clean_kws, "unsubscribe_token": token, "created_at": now})


def get_subscribers(
    active_only: bool = False,
    include_tokens: bool = False,
    db_path: Path = DB_PATH,
) -> list[dict[str, Any]]:
    """Membaca subscriber beserta kategori pilihan menggunakan SQLite LEFT JOIN."""
    init_db(db_path)
    where_sql = "WHERE s.is_active = 1" if active_only else ""
    with get_connection(db_path) as conn:
        rows = conn.execute(
            f"""
            SELECT
                s.id,
                s.email,
                s.name,
                s.is_active,
                s.keywords_json,
                s.unsubscribe_token,
                s.created_at,
                s.updated_at,
                GROUP_CONCAT(c.slug, ',') AS cat_slugs,
                GROUP_CONCAT(c.name, ',') AS cat_names
            FROM subscribers s
            LEFT JOIN subscriber_categories sc ON sc.subscriber_id = s.id
            LEFT JOIN categories c ON c.id = sc.category_id
            {where_sql}
            GROUP BY s.id
            ORDER BY s.id DESC
            """
        ).fetchall()

    results: list[dict[str, Any]] = []
    for r in rows:
        item: dict[str, Any] = {
            "id": r["id"],
            "email": r["email"],
            "name": r["name"],
            "is_active": r["is_active"],
            "categories": [x for x in (r["cat_slugs"] or "").split(",") if x],
            "category_names": [x for x in (r["cat_names"] or "").split(",") if x],
            "keywords": json.loads(r["keywords_json"] or "[]"),
            "created_at": r["created_at"],
            "updated_at": r["updated_at"] or "",
        }
        if include_tokens:
            item["unsubscribe_token"] = r["unsubscribe_token"] or ""
        results.append(item)
    return results


def unsubscribe_by_token(token: str, db_path: Path = DB_PATH) -> dict[str, Any] | None:
    """Menonaktifkan langganan berdasarkan unsubscribe_token acak yang valid."""
    clean_tok = (token or "").strip()
    if len(clean_tok) < 16:
        return None
    init_db(db_path)
    with get_connection(db_path) as conn:
        row = conn.execute(
            "SELECT id, email, name, unsubscribe_token FROM subscribers WHERE unsubscribe_token = ?",
            (clean_tok,),
        ).fetchone()
        if not row or not secrets.compare_digest(row["unsubscribe_token"], clean_tok):
            return None
        conn.execute(
            "UPDATE subscribers SET is_active = 0, updated_at = ? WHERE id = ?",
            (_now_iso(), row["id"]),
        )
        return {"id": int(row["id"]), "name": row["name"], "unsubscribed": True}


def get_alert_rules(active_only: bool = False, db_path: Path = DB_PATH) -> list[dict[str, Any]]:
    init_db(db_path)
    sql = "SELECT * FROM alert_rules WHERE is_active = 1 ORDER BY id DESC" if active_only else "SELECT * FROM alert_rules ORDER BY id DESC"
    with get_connection(db_path) as conn:
        rows = conn.execute(sql).fetchall()
    return [dict(r) for r in rows]


def upsert_alert_rule(keyword: str, channel: str = "log", source: str = "local", db_path: Path = DB_PATH) -> dict[str, Any]:
    init_db(db_path)
    clean_kw = (keyword or "").strip()
    if not clean_kw:
        raise ValueError("Keyword alert tidak boleh kosong.")
    now = _now_iso()
    with get_connection(db_path) as conn:
        conn.execute(
            """
            INSERT INTO alert_rules (keyword, channel, is_active, source, created_at)
            VALUES (?, ?, 1, ?, ?)
            ON CONFLICT(keyword) DO UPDATE SET channel = excluded.channel, is_active = 1, source = excluded.source
            """,
            (clean_kw, channel or "log", source, now),
        )
        row = conn.execute("SELECT * FROM alert_rules WHERE keyword = ?", (clean_kw,)).fetchone()
    return dict(row)


def delete_alert_rule(rule_id: int, db_path: Path = DB_PATH) -> bool:
    init_db(db_path)
    with get_connection(db_path) as conn:
        cur = conn.execute("DELETE FROM alert_rules WHERE id = ?", (rule_id,))
        return cur.rowcount > 0


# ---------- Logs ----------

def log_scrape(entry: dict[str, Any], db_path: Path = DB_PATH) -> int:
    init_db(db_path)
    with get_connection(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO scrape_logs (
                trigger_type, raw_count, processed_count, new_inserted, alerts_triggered,
                excel_path, sheets_synced, backup_path, status, message, duration_sec, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                entry.get("trigger_type", "manual"),
                int(entry.get("raw_count", 0)),
                int(entry.get("processed_count", 0)),
                int(entry.get("new_inserted", 0)),
                int(entry.get("alerts_triggered", 0)),
                entry.get("excel_path", ""),
                1 if entry.get("sheets_synced") else 0,
                entry.get("backup_path", ""),
                entry.get("status", "success"),
                entry.get("message", ""),
                round(float(entry.get("duration_sec", 0.0)), 2),
                _now_iso(),
            ),
        )
        return int(cur.lastrowid)


def get_scrape_logs(limit: int = 20, db_path: Path = DB_PATH) -> list[dict[str, Any]]:
    init_db(db_path)
    with get_connection(db_path) as conn:
        rows = conn.execute("SELECT * FROM scrape_logs ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [dict(r) for r in rows]


def log_notification_db(
    channel: str,
    recipient: str,
    subject: str,
    message: str,
    status: str,
    trigger_event: str = "system",
    db_path: Path = DB_PATH,
) -> int:
    init_db(db_path)
    with get_connection(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO notification_logs (channel, recipient, subject, message, status, trigger_event, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (channel, recipient, subject, message, status, trigger_event, _now_iso()),
        )
        return int(cur.lastrowid)


def get_notification_logs(limit: int = 50, db_path: Path = DB_PATH) -> list[dict[str, Any]]:
    init_db(db_path)
    with get_connection(db_path) as conn:
        rows = conn.execute("SELECT * FROM notification_logs ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [dict(r) for r in rows]


# ---------- Analytics (SQLite JOIN & Aggregation) ----------

def get_analytics(db_path: Path = DB_PATH) -> dict[str, Any]:
    """Statistik agregasi relasional untuk Dashboard Angular & Laporan Excel."""
    init_db(db_path)
    with get_connection(db_path) as conn:
        totals = {
            "articles": int(conn.execute("SELECT COUNT(*) FROM articles").fetchone()[0]),
            "sources": int(conn.execute("SELECT COUNT(*) FROM sources").fetchone()[0]),
            "categories": int(conn.execute("SELECT COUNT(DISTINCT category_id) FROM articles").fetchone()[0]),
            "comments": int(conn.execute("SELECT COUNT(*) FROM comments").fetchone()[0]),
            "ocr_results": int(conn.execute("SELECT COUNT(*) FROM ocr_results").fetchone()[0]),
            "subscribers": int(conn.execute("SELECT COUNT(*) FROM subscribers WHERE is_active = 1").fetchone()[0]),
            "alert_rules": int(conn.execute("SELECT COUNT(*) FROM alert_rules WHERE is_active = 1").fetchone()[0]),
            "notifications": int(conn.execute("SELECT COUNT(*) FROM notification_logs").fetchone()[0]),
            "bookmarked": int(conn.execute("SELECT COUNT(*) FROM articles WHERE is_bookmarked = 1").fetchone()[0]),
            "total_views": int(conn.execute("SELECT COALESCE(SUM(view_count), 0) FROM articles").fetchone()[0]),
        }

        by_category = [
            dict(r)
            for r in conn.execute(
                """
                SELECT c.slug, c.name, c.color, COUNT(a.id) AS count
                FROM categories c
                INNER JOIN articles a ON a.category_id = c.id
                GROUP BY c.id
                ORDER BY count DESC, c.name ASC
                """
            ).fetchall()
        ]

        by_source = [
            dict(r)
            for r in conn.execute(
                """
                SELECT s.name, COUNT(a.id) AS count
                FROM sources s
                INNER JOIN articles a ON a.source_id = s.id
                GROUP BY s.id
                ORDER BY count DESC
                """
            ).fetchall()
        ]

        by_sentiment = [
            dict(r)
            for r in conn.execute(
                """
                SELECT sentiment AS label, COUNT(*) AS count
                FROM articles
                GROUP BY sentiment
                ORDER BY count DESC
                """
            ).fetchall()
        ]

        by_date = [
            dict(r)
            for r in conn.execute(
                """
                SELECT SUBSTR(iso_date, 1, 10) AS date, COUNT(*) AS count
                FROM articles
                GROUP BY SUBSTR(iso_date, 1, 10)
                ORDER BY date DESC
                LIMIT 10
                """
            ).fetchall()
        ]
        by_date.reverse()

        kw_rows = conn.execute("SELECT keywords_json FROM articles").fetchall()
        kw_counter: Counter[str] = Counter()
        for r in kw_rows:
            for kw in json.loads(r["keywords_json"] or "[]"):
                kw_counter[kw] += 1
        top_keywords = [{"keyword": k, "count": v} for k, v in kw_counter.most_common(12)]

    return {
        "totals": totals,
        "by_category": by_category,
        "by_source": by_source,
        "by_sentiment": by_sentiment,
        "by_date": by_date,
        "top_keywords": top_keywords,
    }


def get_relational_join_preview(limit: int = 15, db_path: Path = DB_PATH) -> list[dict[str, Any]]:
    """Contoh hasil query JOIN 4 tabel (articles, categories, sources, comments) untuk demo dosen."""
    init_db(db_path)
    with get_connection(db_path) as conn:
        rows = conn.execute(
            """
            SELECT
                a.id,
                a.title,
                c.name AS category_name,
                s.name AS source_name,
                a.sentiment,
                a.view_count,
                a.is_bookmarked,
                COUNT(cm.id) AS total_comments,
                a.display_date
            FROM articles a
            INNER JOIN categories c ON a.category_id = c.id
            INNER JOIN sources s ON a.source_id = s.id
            LEFT JOIN comments cm ON cm.article_id = a.id
            GROUP BY a.id
            ORDER BY a.iso_date DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
    return [dict(r) for r in rows]


# ---------- Online Backup (UTS + Ketentuan #8) ----------

def _check_sqlite_integrity(db_file: Path) -> bool:
    conn = sqlite3.connect(str(db_file))
    try:
        row = conn.execute("PRAGMA integrity_check;").fetchone()
        return bool(row and str(row[0]).lower() == "ok")
    finally:
        conn.close()


def create_backup(
    db_path: Path = DB_PATH,
    db_backup_path: Path = DB_BACKUP_PATH,
    zip_backup_path: Path = ZIP_BACKUP_PATH,
    keep_history: int = BACKUP_RETENTION_COUNT,
) -> dict[str, Any]:
    """Membuat backup atomik SQLite + ZIP ber-rotasi dengan verifikasi integritas & filter secret."""
    ensure_directories()
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    history_dir = zip_backup_path.parent / "history"
    history_dir.mkdir(parents=True, exist_ok=True)
    init_db(db_path)

    # 1. Online hot-backup SQLite ke file temp -> cek integritas -> ganti atomik
    tmp_db = db_backup_path.with_suffix(".db.tmp")
    src_conn = sqlite3.connect(str(db_path))
    dst_conn = sqlite3.connect(str(tmp_db))
    try:
        src_conn.backup(dst_conn)
    finally:
        dst_conn.close()
        src_conn.close()

    if not _check_sqlite_integrity(tmp_db):
        tmp_db.unlink(missing_ok=True)
        raise RuntimeError("Verifikasi integritas backup SQLite gagal.")
    atomic_replace_path(tmp_db, db_backup_path)

    # 2. Buat arsip ZIP di file temp (blokir semua file/ekstensi rahasia!)
    tmp_zip = zip_backup_path.with_suffix(".zip.tmp")
    archived_files: list[str] = []
    with zipfile.ZipFile(tmp_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        if db_backup_path.exists():
            arcname = f"backup/{db_backup_path.name}"
            zf.write(db_backup_path, arcname=arcname)
            archived_files.append(arcname)

        for folder, prefix in ((DATA_DIR, "data"), (OUTPUT_DIR, "output")):
            if not folder.exists():
                continue
            for file_path in folder.rglob("*"):
                if not file_path.is_file():
                    continue
                if is_forbidden_secret_file(file_path):
                    continue
                arcname = f"{prefix}/{file_path.relative_to(folder).as_posix()}"
                zf.write(file_path, arcname=arcname)
                archived_files.append(arcname)

    # 3. Verifikasi integritas ZIP lalu ganti secara atomik
    with zipfile.ZipFile(tmp_zip, "r") as zf:
        corrupt = zf.testzip()
        if corrupt is not None:
            tmp_zip.unlink(missing_ok=True)
            raise RuntimeError(f"Verifikasi integritas ZIP gagal pada file: {corrupt}")
    atomic_replace_path(tmp_zip, zip_backup_path)

    # 4. Simpan salinan ber-timestamp & jalankan rotasi retensi
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    versioned_zip = history_dir / f"backup_{stamp}.zip"
    shutil.copy2(zip_backup_path, versioned_zip)
    existing_history = sorted(history_dir.glob("backup_*.zip"), key=lambda p: p.stat().st_mtime, reverse=True)
    for old in existing_history[max(1, keep_history):]:
        old.unlink(missing_ok=True)

    return {
        "database_backup_path": str(db_backup_path),
        "database_backup_size": db_backup_path.stat().st_size if db_backup_path.exists() else 0,
        "zip_backup_path": str(zip_backup_path),
        "zip_backup_size": zip_backup_path.stat().st_size if zip_backup_path.exists() else 0,
        "versioned_backup_path": str(versioned_zip),
        "integrity_verified": True,
        "archived_count": len(archived_files),
        "archived_files": archived_files,
        "created_at": _now_iso(),
    }


def list_backup_history(zip_backup_path: Path = ZIP_BACKUP_PATH) -> list[dict[str, Any]]:
    """Daftar riwayat backup ZIP ber-timestamp yang tersimpan."""
    history_dir = zip_backup_path.parent / "history"
    if not history_dir.exists():
        return []
    items = []
    for p in sorted(history_dir.glob("backup_*.zip"), key=lambda x: x.stat().st_mtime, reverse=True):
        st = p.stat()
        items.append({
            "filename": p.name,
            "size": st.st_size,
            "created_at": datetime.fromtimestamp(st.st_mtime, tz=timezone.utc).isoformat(),
        })
    return items


def verify_backup_archive(zip_path: Path = ZIP_BACKUP_PATH) -> dict[str, Any]:
    """Menguji ekstraksi & integritas SQLite dari arsip backup ZIP di folder sementara."""
    import tempfile

    if not zip_path.exists():
        return {"valid": False, "error": "File backup ZIP tidak ditemukan."}
    with tempfile.TemporaryDirectory() as tmp_dir:
        tmp_root = Path(tmp_dir)
        with zipfile.ZipFile(zip_path, "r") as zf:
            corrupt = zf.testzip()
            if corrupt is not None:
                return {"valid": False, "error": f"CRC korup pada {corrupt}"}
            names = zf.namelist()
            if "backup/database_backup.db" not in names:
                return {"valid": False, "error": "database_backup.db tidak ditemukan di dalam ZIP."}
            extracted_db = tmp_root / "database_backup.db"
            extracted_db.write_bytes(zf.read("backup/database_backup.db"))
        ok = _check_sqlite_integrity(extracted_db)
        if not ok:
            return {"valid": False, "error": "PRAGMA integrity_check gagal pada database backup."}
        conn = sqlite3.connect(str(extracted_db))
        try:
            article_count = int(conn.execute("SELECT COUNT(*) FROM articles").fetchone()[0])
        finally:
            conn.close()
        return {"valid": True, "files_in_zip": len(names), "articles_in_backup": article_count}


def anonymize_pii(db_path: Path = DB_PATH) -> dict[str, int]:
    """Menghapus/menyamarkan data pribadi (PII) sebelum berkas project dikumpulkan."""
    init_db(db_path)
    with get_connection(db_path) as conn:
        conn.execute("DELETE FROM subscriber_categories")
        sub_count = conn.execute("DELETE FROM subscribers").rowcount
        notif_count = conn.execute(
            """
            UPDATE notification_logs
            SET recipient = 'redacted@example.local',
                message = '[PII disamarkan sebelum pengumpulan]'
            WHERE trigger_event IN ('subscriber_joined', 'help_form')
            """
        ).rowcount
    return {"subscribers_removed": int(sub_count), "notification_rows_redacted": int(notif_count)}
