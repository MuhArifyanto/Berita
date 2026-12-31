"""Pengujian otomatis (pytest) untuk seluruh modul UAS Automation Systems."""

from __future__ import annotations

import zipfile
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from modules.database import (
    add_comment,
    add_subscriber,
    create_article,
    create_backup,
    delete_article,
    delete_comment,
    get_analytics,
    get_article_by_id,
    get_articles,
    get_comments,
    get_relational_join_preview,
    init_db,
    upsert_alert_rule,
    upsert_articles,
)
from modules.excel_report import generate_excel_report, read_excel_summary
from modules.notification import check_and_notify_keyword_alerts
from modules.ocr import process_image_hybrid
from modules.preprocessing import (
    analyze_sentiment_simple,
    detect_category,
    extract_keywords,
    preprocess_articles,
)


def _sample_raw_articles() -> list[dict]:
    return [
        {
            "source_name": "CNN Indonesia",
            "source_url": "https://www.cnnindonesia.com",
            "category_hint": "nasional",
            "title": "<b>BMKG</b> Peringatan Dini Cuaca Ekstrem &amp; Banjir Jakarta",
            "link": "https://www.cnnindonesia.com/nasional/20261229-bmkg-jakarta",
            "content_snippet": "<p>BMKG meminta warga waspada hujan lebat dan banjir di Jakarta sore ini.</p>",
            "raw_date": "2026-12-29T08:00:00Z",
            "author": "CNN Indonesia",
            "image_small": "https://example.com/a.jpg",
            "image_large": "https://example.com/a.jpg",
        },
        # Duplikat URL (harus dibuang oleh deduplikasi)
        {
            "source_name": "CNN Indonesia",
            "source_url": "https://www.cnnindonesia.com",
            "category_hint": "nasional",
            "title": "BMKG Peringatan Dini Cuaca Ekstrem & Banjir Jakarta",
            "link": "https://www.cnnindonesia.com/nasional/20261229-bmkg-jakarta/",
            "content_snippet": "Duplikat",
            "raw_date": "2026-12-29T08:05:00Z",
        },
        # Tidak valid (URL bukan http)
        {
            "source_name": "Bad",
            "title": "Artikel Rusak",
            "link": "javascript:alert(1)",
            "content_snippet": "Invalid",
        },
        {
            "source_name": "detik.com",
            "source_url": "https://news.detik.com",
            "category_hint": "gempa-bumi",
            "title": "Gempa M 6,4 Guncang Trenggalek Terasa Hingga Yogyakarta",
            "link": "https://news.detik.com/berita/d-8821019/gempa-trenggalek",
            "content_snippet": "BMKG mencatat gempa bumi berkekuatan magnitudo 6,4 mengguncang wilayah Trenggalek.",
            "raw_date": "2026-12-29T07:30:00Z",
            "author": "detik.com",
            "image_small": "https://example.com/b.jpg",
            "image_large": "https://example.com/b.jpg",
        },
        # Bukan bencana alam (harus disaring keluar oleh disaster_only=True)
        {
            "source_name": "CNN Indonesia",
            "source_url": "https://www.cnnindonesia.com",
            "category_hint": "olahraga",
            "title": "Arsenal Menang Tipis 2-1 di Premier League",
            "link": "https://www.cnnindonesia.com/olahraga/20261229-arsenal-menang",
            "content_snippet": "Pertandingan sepak bola berlangsung seru di London.",
            "raw_date": "2026-12-29T06:00:00Z",
        },
    ]


def test_preprocessing_validates_deduplicates_and_classifies():
    from modules.preprocessing import is_disaster_article

    processed = preprocess_articles(_sample_raw_articles())
    assert len(processed) == 2
    assert "<b>" not in processed[0]["title"]
    assert "&amp;" not in processed[0]["title"]

    cats = {p["category_slug"] for p in processed}
    assert "banjir" in cats
    assert "gempa-bumi" in cats
    assert is_disaster_article("Arsenal Menang Tipis 2-1") is False
    assert is_disaster_article("Erupsi Gunung Semeru Muntahkan Abu Vulkanik") is True

    sent_neg, _ = analyze_sentiment_simple("Banjir dan gempa menyebabkan warga waspada bahaya")
    sent_pos, _ = analyze_sentiment_simple("Timnas menang juara sukses mencatat rekor terbaik")
    assert sent_neg == "Negatif"
    assert sent_pos == "Positif"
    assert "bmkg" in extract_keywords("BMKG BMKG cuaca ekstrem Jakarta")
    slug, name = detect_category("https://example.com/x", "Tanah Longsor Terjang Wonosobo", "evakuasi BPBD")
    assert slug == "tanah-longsor" and name == "Tanah Longsor"


def test_sqlite_crud_join_and_backup_excludes_secrets(tmp_path: Path):
    db_path = tmp_path / "test.db"
    init_db(db_path)

    processed = preprocess_articles(_sample_raw_articles())
    res = upsert_articles(processed, db_path=db_path)
    assert res["inserted_count"] == 2

    # Update duplikat tidak menambah baris
    res2 = upsert_articles(processed, db_path=db_path)
    assert res2["inserted_count"] == 0
    assert res2["updated_count"] == 2

    # CREATE manual
    created = create_article(
        {
            "title": "Uji Coba CRUD Artikel Teknologi AI",
            "link": "https://example.com/teknologi/uji-crud-ai",
            "contentSnippet": "Konten uji coba sistem otomatisasi Python dan SQLite.",
            "categorySlug": "teknologi",
        },
        db_path=db_path,
    )
    assert created["categorySlug"] == "teknologi"

    # JOIN Read + Comments CRUD
    items, total = get_articles(search="Banjir", db_path=db_path)
    assert total == 1
    bmkg_id = items[0]["id"]

    c = add_comment(bmkg_id, "Andi", "Sangat informatif!", db_path=db_path)
    assert len(get_comments(bmkg_id, db_path=db_path)) == 1
    assert delete_comment(c["id"], db_path=db_path) is True

    # View counter
    viewed = get_article_by_id(bmkg_id, increment_view=True, db_path=db_path)
    assert viewed is not None and viewed["viewCount"] == 1

    # Relational JOIN preview & analytics
    join_rows = get_relational_join_preview(limit=10, db_path=db_path)
    assert len(join_rows) == 3
    assert {"category_name", "source_name", "total_comments"}.issubset(join_rows[0].keys())

    analytics = get_analytics(db_path=db_path)
    assert analytics["totals"]["articles"] == 3
    assert analytics["totals"]["sources"] >= 2

    # Subscriber & DELETE
    sub = add_subscriber("mahasiswa@pelitabangsa.ac.id", "Kelompok UAS", db_path=db_path)
    assert sub["email"] == "mahasiswa@pelitabangsa.ac.id"
    assert delete_article(created["id"], db_path=db_path) is True

    # Backup ZIP harus ada & TIDAK BOLEH mengandung file .env / credentials
    db_bak = tmp_path / "database_backup.db"
    zip_bak = tmp_path / "backup_data.zip"
    bak = create_backup(db_path=db_path, db_backup_path=db_bak, zip_backup_path=zip_bak)
    assert db_bak.exists() and zip_bak.exists()
    assert bak["archived_count"] >= 1
    with zipfile.ZipFile(zip_bak, "r") as zf:
        names = zf.namelist()
        assert not any(".env" in n or "credentials.json" in n or "token.json" in n for n in names)


def test_excel_generate_and_read(tmp_path: Path):
    db_path = tmp_path / "excel_test.db"
    init_db(db_path)
    upsert_articles(preprocess_articles(_sample_raw_articles()), db_path=db_path)

    xlsx_path = tmp_path / "laporan.xlsx"
    gen = generate_excel_report(output_path=xlsx_path, db_path=db_path)
    assert xlsx_path.exists()
    assert gen["sheets"] == ["Ringkasan", "Data Berita", "Hasil OCR & VLM", "Log Notifikasi"]

    summary = read_excel_summary(xlsx_path)
    assert summary["exists"] is True
    assert len(summary["sample_rows"]) == 2


def test_keyword_alert_notification_dry_run(tmp_path: Path, monkeypatch):
    monkeypatch.setattr("modules.notification.NOTIFICATION_LOG_PATH", tmp_path / "notification_log.txt")
    db_path = tmp_path / "notif_test.db"
    init_db(db_path)
    upsert_alert_rule("BMKG", "log", db_path=db_path)
    processed = preprocess_articles(_sample_raw_articles())
    # Artikel 1 cocok BMKG+banjir, Artikel 2 cocok kata utuh "gempa" + "BMKG"
    res = check_and_notify_keyword_alerts(processed, db_path=db_path)
    assert res["matched_count"] == 2
    all_kws = {kw.lower() for m in res["matches"] for kw in m["keywords"]}
    assert "bmkg" in all_kws and "gempa" in all_kws

    # Pastikan kata pendek "AI" TIDAK salah cocok pada substring "kenaikan"
    false_pos = [{"title": "Kenaikan harga pangan", "link": "https://example.com/x", "content_snippet": "Berita baik hari ini", "category_name": "Ekonomi"}]
    res_fp = check_and_notify_keyword_alerts(false_pos, db_path=db_path)
    assert res_fp["matched_count"] == 0


def test_ocr_hybrid_matches_sqlite_with_mocked_vlm(tmp_path: Path, monkeypatch):
    monkeypatch.setattr("modules.ocr.OCR_OUTPUT_PATH", tmp_path / "hasil_ocr.txt")
    db_path = tmp_path / "ocr_test.db"
    init_db(db_path)
    upsert_articles(preprocess_articles(_sample_raw_articles()), db_path=db_path)

    sample_img = Path(__file__).resolve().parent.parent / "images" / "sample_01.png"
    assert sample_img.exists()

    fake_vlm = {
        "available": True,
        "model_used": "mock-gemini",
        "error": "",
        "data": {
            "vlm_text": "Peringatan dini BMKG cuaca ekstrem dan banjir Jakarta.",
            "corrected_text": "Peringatan dini BMKG cuaca ekstrem dan banjir Jakarta.",
            "headline": "Peringatan Dini BMKG",
            "summary": "BMKG mengingatkan warga waspada banjir.",
            "category": "Banjir",
            "sentiment": "Negatif",
            "entities": ["BMKG", "Jakarta"],
            "keywords": ["bmkg", "banjir", "jakarta"],
            "comparison_notes": "Mock comparison OK",
        },
    }
    with patch("modules.ocr.run_gemini_vlm", return_value=fake_vlm):
        result = process_image_hybrid(sample_img, mode="hybrid_compare", save_to_db=True, db_path=db_path)
    assert result["vlm_available"] is True
    assert result["headline"] == "Peringatan Dini BMKG"
    assert len(result["related_articles"]) >= 1


def test_fastapi_health_and_categories():
    from main import app

    client = TestClient(app)
    r = client.get("/api/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    # Pastikan API key rahasia TIDAK PERNAH bocor di response health!
    assert "GEMINI_API_KEY" not in str(body)
    assert "AQ." not in str(body)

    cats = client.get("/api/categories")
    assert cats.status_code == 200
    assert any(c["slug"] == "banjir" for c in cats.json())
    assert any(c["slug"] == "gempa-bumi" for c in cats.json())


def test_p1_security_headers_cors_and_upload_validation(monkeypatch):
    from main import app
    from modules.security import rate_limiter

    monkeypatch.setenv("ADMIN_API_KEY", "test-admin-secret-key-123456")
    rate_limiter.reset()
    client = TestClient(app)

    r = client.get("/api/health")
    assert r.headers.get("x-content-type-options") == "nosniff"
    assert r.headers.get("x-frame-options") == "DENY"
    assert r.headers.get("referrer-policy") == "strict-origin-when-cross-origin"

    sub_resp = client.get("/api/subscribers", headers={"X-Admin-Key": "test-admin-secret-key-123456"})
    assert sub_resp.status_code == 200
    assert sub_resp.headers.get("cache-control") == "no-store"

    # Tanpa Admin Key, endpoint Gemini OCR wajib ditolak 401 agar kuota API aman saat di-share!
    assert (
        client.post(
            "/api/ocr/analyze",
            files={"file": ("evil.png", b"not-a-real-png-script", "image/png")},
            data={"mode": "ocr_only"},
        ).status_code
        == 401
    )
    assert client.post("/api/ocr/sample", json={"filename": "sample_01.png", "mode": "ocr_only"}).status_code == 401
    assert client.post("/api/articles/abc123/summarize").status_code == 401

    # Spoofed image (.png berisi teks biasa bukan magic bytes PNG) harus ditolak 400!
    bad_upload = client.post(
        "/api/ocr/analyze",
        headers={"X-Admin-Key": "test-admin-secret-key-123456"},
        files={"file": ("evil.png", b"not-a-real-png-script", "image/png")},
        data={"mode": "ocr_only"},
    )
    assert bad_upload.status_code == 400
    assert "bukan gambar" in bad_upload.json()["detail"].lower()


def test_p1_url_validation_parent_comment_like_escape_and_pii_masking(tmp_path: Path):
    from modules.database import anonymize_pii, get_subscribers, list_backup_history
    from modules.security import is_forbidden_secret_file, mask_email, mask_emails_in_text

    # Secret file filter menolak ekstensi .pem/.key/client_secret*.json
    assert is_forbidden_secret_file(Path("private.key")) is True
    assert is_forbidden_secret_file(Path("server.pem")) is True
    assert is_forbidden_secret_file(Path("client_secret_123.json")) is True
    assert is_forbidden_secret_file(Path("credentials_backup.json")) is True
    assert is_forbidden_secret_file(Path("laporan.xlsx")) is False

    # PII masking
    assert mask_email("budi.santoso@gmail.com") == "b***@gmail.com"
    assert "budi.santoso@gmail.com" not in mask_emails_in_text("Kirim ke budi.santoso@gmail.com segera")

    db_path = tmp_path / "p1_db.db"
    init_db(db_path)

    # URL non-http(s) wajib ditolak
    with pytest.raises(ValueError):
        create_article(
            {"title": "Artikel Berbahaya", "link": "javascript:alert(1)", "categorySlug": "nasional"},
            db_path=db_path,
        )

    art1 = create_article(
        {"title": "Diskon 100% Berita Asli", "link": "https://example.com/a1", "categorySlug": "ekonomi"},
        db_path=db_path,
    )
    art2 = create_article(
        {"title": "Berita Kedua", "link": "https://example.com/a2", "categorySlug": "nasional"},
        db_path=db_path,
    )

    # Wildcard LIKE '%' harus di-escape (tidak boleh cocok semua baris!)
    rows_pct, total_pct = get_articles(search="100%", db_path=db_path)
    assert total_pct == 1 and rows_pct[0]["id"] == art1["id"]

    # Komentar reply lintas artikel (parent_id milik art1 dipakai di art2) wajib ditolak
    c1 = add_comment(art1["id"], "UserA", "Komentar 1", db_path=db_path)
    with pytest.raises(ValueError):
        add_comment(art2["id"], "UserB", "Reply silang", parent_id=c1["id"], db_path=db_path)

    # Backup history & rotasi retensi + anonymize_pii
    zip_bak = tmp_path / "backup_data.zip"
    db_bak = tmp_path / "database_backup.db"
    for _ in range(3):
        info = create_backup(db_path=db_path, db_backup_path=db_bak, zip_backup_path=zip_bak, keep_history=2)
        assert info["integrity_verified"] is True
    assert len(list_backup_history(zip_bak)) == 2

    add_subscriber("mhs@pelitabangsa.ac.id", "Mahasiswa", db_path=db_path)
    assert len(get_subscribers(db_path=db_path)) == 1
    scrub = anonymize_pii(db_path=db_path)
    assert scrub["subscribers_removed"] == 1
    assert len(get_subscribers(db_path=db_path)) == 0


def test_p1_rate_limiter_and_pipeline_mutex(monkeypatch):
    from modules.pipeline import PIPELINE_LOCK, PipelineBusyError, run_full_pipeline
    from modules.security import rate_limiter

    rate_limiter.reset()
    ok1, _ = rate_limiter.check("test", "1.2.3.4", max_requests=2, window_seconds=60)
    ok2, _ = rate_limiter.check("test", "1.2.3.4", max_requests=2, window_seconds=60)
    ok3, retry = rate_limiter.check("test", "1.2.3.4", max_requests=2, window_seconds=60)
    assert ok1 is True and ok2 is True and ok3 is False and retry >= 1

    # Simulasi pipeline sedang berjalan -> pemanggilan ke-2 harus lempar PipelineBusyError
    assert PIPELINE_LOCK.acquire(blocking=False)
    try:
        with pytest.raises(PipelineBusyError):
            run_full_pipeline(trigger_type="concurrent_test")
    finally:
        PIPELINE_LOCK.release()


def test_p1_google_sheets_atomic_overwrite_and_retry():
    from modules.google_sheets import _atomic_overwrite_worksheet

    calls = {"update": 0, "batch_clear": [], "cleared": False}

    class FakeWS:
        def get_all_values(self):
            return [["h1", "h2"], ["r1", "r2"], ["r3", "r4"], ["r5", "r6"]]

        def clear(self):
            calls["cleared"] = True

        def update(self, values, range_name):
            calls["update"] += 1
            if calls["update"] == 1:
                raise RuntimeError("429 RESOURCE_EXHAUSTED")
            return True

        def batch_clear(self, ranges):
            calls["batch_clear"].extend(ranges)

    ws = FakeWS()
    _atomic_overwrite_worksheet(ws, [["h1", "h2"], ["new1", "new2"]])
    assert calls["cleared"] is False  # Tidak pernah clear() duluan!
    assert calls["update"] == 2       # Retry 1x setelah 429 berhasil!
    assert calls["batch_clear"] == ["A3:B4"]  # Hanya membersihkan sisa baris lama!


def test_p0_admin_auth_and_loopback_default(monkeypatch):
    from main import app
    from modules.config import get_settings

    # Default host harus loopback 127.0.0.1
    monkeypatch.delenv("HOST", raising=False)
    assert get_settings().bind_host == "127.0.0.1"

    client = TestClient(app)

    # Jika ADMIN_API_KEY kosong -> fail-closed 503
    monkeypatch.setenv("ADMIN_API_KEY", "")
    assert client.get("/api/subscribers").status_code == 503

    # Jika ADMIN_API_KEY aktif -> tolak tanpa header / salah key (401), terima key valid (200)
    monkeypatch.setenv("ADMIN_API_KEY", "super-strong-test-key-987654")
    assert client.get("/api/subscribers").status_code == 401
    assert client.get("/api/subscribers", headers={"X-Admin-Key": "salah"}).status_code == 401
    assert client.delete("/api/articles/abc123").status_code == 401
    assert client.get("/api/downloads/backup-zip").status_code == 401
    assert client.get("/api/admin/verify", headers={"X-Admin-Key": "super-strong-test-key-987654"}).status_code == 200
    assert client.get("/api/subscribers", headers={"X-Admin-Key": "super-strong-test-key-987654"}).status_code == 200


def test_p0_email_xss_and_header_injection(tmp_path: Path):
    from unittest.mock import patch
    from modules.notification import check_and_notify_keyword_alerts
    from modules.security import sanitize_email_header

    # Header SMTP CR/LF harus dibuang
    assert "\r" not in sanitize_email_header("Halo\r\nBcc: evil@attacker.com")
    assert "\n" not in sanitize_email_header("Subjek\nX-Evil: 1")

    db_path = tmp_path / "xss_test.db"
    init_db(db_path)
    upsert_alert_rule("BMKG", "log", db_path=db_path)
    malicious_article = [
        {
            "title": "<script>alert('xss')</script> BMKG Peringatan",
            "content_snippet": "Isi aman BMKG",
            "link": "javascript:alert(1)",
            "category_name": "<b>Nasional</b>",
        }
    ]
    with patch("modules.notification.dispatch_notification") as mock_dispatch:
        check_and_notify_keyword_alerts(malicious_article, db_path=db_path)
        assert mock_dispatch.called
        html_body = mock_dispatch.call_args.kwargs["html_body"]
        assert "<script>" not in html_body
        assert "&lt;script&gt;" in html_body
        assert "javascript:alert(1)" not in html_body


def test_p0_formula_injection_and_xxe_defense(tmp_path: Path):
    from defusedxml.common import EntitiesForbidden
    from openpyxl import load_workbook
    from modules.preprocessing import save_processed_csv
    from modules.scraper import _parse_rss_xml
    from modules.security import sanitize_spreadsheet_cell

    # Formula injection dinetralkan
    assert sanitize_spreadsheet_cell("=cmd|'/C calc'!A0") == "'=cmd|'/C calc'!A0"
    assert sanitize_spreadsheet_cell("+SUM(A1:A2)") == "'+SUM(A1:A2)"
    assert sanitize_spreadsheet_cell("@1+1") == "'@1+1"

    # CSV & Excel menetralkan formula pengguna namun menjaga formula KPI server
    evil_raw = [
        {
            "source_name": "Test",
            "source_url": "https://example.com",
            "category_hint": "bencana-umum",
            "title": "=HYPERLINK(\"http://evil.example\",\"Klik\")",
            "link": "https://example.com/formula-test",
            "content_snippet": "Peringatan banjir dan cuaca ekstrem untuk uji coba formula.",
            "raw_date": "2026-12-29T08:00:00Z",
        }
    ]
    processed = preprocess_articles(evil_raw)
    csv_path = tmp_path / "safe.csv"
    save_processed_csv(processed, csv_path)
    assert "'=HYPERLINK" in csv_path.read_text(encoding="utf-8-sig")

    db_path = tmp_path / "formula.db"
    init_db(db_path)
    upsert_articles(processed, db_path=db_path)
    xlsx_path = tmp_path / "safe.xlsx"
    generate_excel_report(output_path=xlsx_path, db_path=db_path)
    wb = load_workbook(xlsx_path, data_only=False)
    assert str(wb["Data Berita"]["B2"].value).startswith("'=HYPERLINK")
    assert str(wb["Ringkasan"]["B6"].value).startswith("=COUNTA(")

    # XML Bomb / Entity expansion wajib ditolak oleh defusedxml
    xml_bomb = b"""<?xml version="1.0"?>
    <!DOCTYPE lolz [
      <!ENTITY lol "lol">
      <!ENTITY lol2 "&lol;&lol;&lol;&lol;">
    ]>
    <rss><channel><item><title>&lol2;</title></item></channel></rss>"""
    with pytest.raises(EntitiesForbidden):
        _parse_rss_xml(xml_bomb, {"source_name": "Evil", "source_url": "https://evil", "category_hint": "nasional"}, 5)


def test_p2_ocr_single_pass_and_prompt_injection_clamping():
    from modules.ocr import _reconstruct_text_from_tess_data, _validate_vlm_payload

    fake_tess = {
        "text": ["Halo", "Dunia", "", "Baris", "Kedua"],
        "conf": ["95", "88", "-1", "90", "92"],
        "block_num": [1, 1, 1, 1, 1],
        "par_num": [1, 1, 1, 1, 1],
        "line_num": [1, 1, 1, 2, 2],
    }
    text, avg_conf, wc = _reconstruct_text_from_tess_data(fake_tess)
    assert text == "Halo Dunia\nBaris Kedua"
    assert wc == 4
    assert avg_conf == 91.2

    # Simulasi output prompt-injected dari LLM (kategori/sentimen ilegal + string raksasa)
    injected = {
        "category": "HACKED_CATEGORY",
        "sentiment": "SUPER_ANGRY",
        "headline": "A" * 500,
        "summary": "S" * 1000,
        "entities": [f"e{i}" for i in range(40)],
        "keywords": [f"kw{i}" for i in range(20)],
    }
    clean = _validate_vlm_payload(injected, fallback_category="Banjir", fallback_sentiment="Netral")
    assert clean["category"] == "Banjir"
    assert clean["sentiment"] == "Netral"
    assert len(clean["headline"]) == 160
    assert len(clean["summary"]) == 600
    assert len(clean["entities"]) == 20
    assert len(clean["keywords"]) == 8


def test_p2_backup_restore_verify_and_request_id_and_pipeline_status(tmp_path: Path, monkeypatch):
    from main import app
    from modules.database import verify_backup_archive

    db_path = tmp_path / "restore.db"
    init_db(db_path)
    upsert_articles(preprocess_articles(_sample_raw_articles()), db_path=db_path)
    db_bak = tmp_path / "database_backup.db"
    zip_bak = tmp_path / "backup_data.zip"
    create_backup(db_path=db_path, db_backup_path=db_bak, zip_backup_path=zip_bak)

    report = verify_backup_archive(zip_bak)
    assert report["valid"] is True
    assert report["articles_in_backup"] == 2

    client = TestClient(app)
    r = client.get("/api/pipeline/status")
    assert r.status_code == 200
    assert r.headers.get("x-request-id")
    assert r.json()["total_steps"] == 7

    # Custom X-Request-ID diteruskan
    r2 = client.get("/api/health", headers={"X-Request-ID": "trace-uas-01"})
    assert r2.headers.get("x-request-id") == "trace-uas-01"

    # /api/pipeline/start wajib auth
    monkeypatch.setenv("ADMIN_API_KEY", "test-key-p2-1234567890")
    assert client.post("/api/pipeline/start").status_code == 401


def test_p2_scraper_transient_retry(monkeypatch):
    import requests
    from modules.scraper import _download_bounded

    attempts = {"count": 0}

    class FakeResp:
        def __init__(self, code: int, body: bytes):
            self.status_code = code
            self.headers = {"Content-Type": "application/rss+xml"}
            self._body = body

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def raise_for_status(self):
            if self.status_code >= 400:
                raise requests.HTTPError(f"HTTP {self.status_code}")

        def iter_content(self, chunk_size=16384):
            yield self._body

    class FakeSession:
        def get(self, *args, **kwargs):
            attempts["count"] += 1
            if attempts["count"] == 1:
                return FakeResp(503, b"busy")
            return FakeResp(200, b"<rss><channel></channel></rss>")

    monkeypatch.setattr("modules.scraper.time.sleep", lambda _s: None)
    data = _download_bounded(FakeSession(), "https://example.com/rss", "xml", attempts=2)
    assert attempts["count"] == 2
    assert b"<rss>" in data


def test_open_public_subscriber_topics_and_unsubscribe(tmp_path: Path, monkeypatch):
    from main import app
    from modules.database import get_subscribers, unsubscribe_by_token
    from modules.notification import _filter_articles_for_subscriber, send_personalized_subscriber_alerts
    from modules.security import rate_limiter

    monkeypatch.setattr("modules.notification.NOTIFICATION_LOG_PATH", tmp_path / "notif.txt")
    # Pastikan pytest tidak mengirim email sungguhan ke SMTP aktif di .env
    monkeypatch.setenv("SMTP_HOST", "")
    monkeypatch.setenv("SMTP_USER", "")
    monkeypatch.setenv("SMTP_PASSWORD", "")
    db_path = tmp_path / "sub_topics.db"
    init_db(db_path)

    sub = add_subscriber(
        "pembaca@example.com",
        "Andi",
        db_path=db_path,
    )
    assert sub["unsubscribe_token"] and len(sub["unsubscribe_token"]) >= 20

    # Update dengan preferensi kategori & keyword (SQLite JOIN subscriber_categories)
    sub2 = add_subscriber(
        "pembaca@example.com",
        "Andi",
        categories=["banjir", "gempa-bumi"],
        keywords=["BMKG"],
        db_path=db_path,
    )
    assert set(sub2["categories"]) == {"banjir", "gempa-bumi"}
    assert sub2["keywords"] == ["BMKG"]

    # include_tokens=False tidak boleh membocorkan unsubscribe_token
    public_view = get_subscribers(include_tokens=False, db_path=db_path)
    assert "unsubscribe_token" not in public_view[0]

    # Filter personalisasi hanya meloloskan berita banjir/gempa yang mengandung kata utuh "BMKG"
    articles = [
        {"title": "BMKG Rilis Peringatan Banjir", "content_snippet": "Cuaca ekstrem", "category_slug": "banjir", "category_name": "Banjir", "link": "https://example.com/1"},
        {"title": "Update Erupsi Gunung", "content_snippet": "Abu vulkanik", "category_slug": "erupsi-gunung-api", "category_name": "Erupsi Gunung", "link": "https://example.com/2"},
        {"title": "Banjir Lokal di Bekasi", "content_snippet": "Genangan air", "category_slug": "banjir", "category_name": "Banjir", "link": "https://example.com/3"},
    ]
    matched = _filter_articles_for_subscriber(articles, sub2)
    assert len(matched) == 1 and matched[0]["title"] == "BMKG Rilis Peringatan Banjir"

    sent = send_personalized_subscriber_alerts(articles, db_path=db_path)
    assert len(sent) == 1 and sent[0]["status"] == "dry_run"

    # Unsubscribe valid vs invalid token
    assert unsubscribe_by_token("token-palsu-1234567890", db_path=db_path) is None
    unsub = unsubscribe_by_token(sub2["unsubscribe_token"], db_path=db_path)
    assert unsub is not None and unsub["unsubscribed"] is True
    assert get_subscribers(active_only=True, db_path=db_path) == []

    # Endpoint API publik unsubscribe & POST /api/subscribers tidak bocor token
    rate_limiter.reset()
    monkeypatch.setattr("main.DB_PATH", db_path)
    monkeypatch.setenv("ADMIN_API_KEY", "test-sub-admin-key-123456")
    client = TestClient(app)

    r_create = client.post(
        "/api/subscribers",
        json={"email": "uji@example.com", "name": "Sari", "categories": ["banjir"], "keywords": ["BMKG"]},
    )
    assert r_create.status_code == 201
    assert "unsubscribe_token" not in r_create.json()["subscriber"]

    tok = get_subscribers(include_tokens=True, db_path=db_path)[0]["unsubscribe_token"]
    assert client.get(f"/api/subscribers/unsubscribe?token={'x'*20}").status_code == 404
    r_ok = client.get(f"/api/subscribers/unsubscribe?token={tok}")
    assert r_ok.status_code == 200
    assert "Berhasil Berhenti Berlangganan" in r_ok.text


def test_upgrade_detik_image_url_to_hd():
    from modules.scraper import upgrade_detik_image_url

    cnn_low = "https://akcdn.detik.net.id/visual/2026/12/31/arsenal_169.jpeg?w=360&q=90"
    assert "w=1200" in upgrade_detik_image_url(cnn_low, 1200)
    assert "w=650" in upgrade_detik_image_url(cnn_low, 650)

    cnbc_hd = "https://awsimages.detik.net.id/visual/2026/12/31/bps_169.png?w=1200&q=90"
    assert upgrade_detik_image_url(cnbc_hd, 1200) == cnbc_hd
    assert upgrade_detik_image_url(cnbc_hd, 650) == cnbc_hd  # tidak boleh turun resolusi

    antara = "https://img.antaranews.com/cache/800x533/2026/12/31/foto.jpg"
    assert upgrade_detik_image_url(antara, 1200) == antara


def test_spa_static_missing_chunk_returns_404_and_html_no_cache():
    from main import app

    client = TestClient(app)
    r_missing = client.get("/chunk-OLDHASH99.js")
    assert r_missing.status_code == 404
    r_route = client.get("/kategori/nasional")
    assert r_route.status_code == 200
    assert "no-cache" in r_route.headers.get("Cache-Control", "")


def test_ocr_noise_filter_and_disaster_vlm_schema():
    from modules.ocr import _filter_readable_ocr_text, _validate_vlm_payload

    noisy = {
        "text": ["a", "Jf}", "BMKG", "Peringatan", "Banjir", "x~"],
        "conf": ["18", "22", "92", "89", "91", "30"],
        "block_num": [1, 1, 1, 1, 1, 1],
        "par_num": [1, 1, 1, 1, 1, 1],
        "line_num": [1, 1, 2, 2, 2, 3],
    }
    clean_text, count = _filter_readable_ocr_text(noisy, min_conf=55.0)
    assert count == 3
    assert clean_text == "BMKG Peringatan Banjir"

    clean = _validate_vlm_payload(
        {
            "image_type": "foto_kejadian",
            "severity": "Tinggi",
            "category": "Banjir",
            "location_hint": "Tidak dapat dipastikan dari gambar saja",
            "impacts": ["Rumah warga terendam", "Akses jalan terputus"],
            "recommendations": ["Verifikasi BPBD setempat", "Siapkan evakuasi"],
        },
        fallback_category="Bencana Umum",
        fallback_sentiment="Negatif",
    )
    assert clean["image_type"] == "foto_kejadian"
    assert clean["severity"] == "Tinggi"
    assert clean["category"] == "Banjir"
    assert len(clean["impacts"]) == 2
    assert len(clean["recommendations"]) == 2




