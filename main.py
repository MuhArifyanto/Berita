"""Entry point Berita Kini — Automation Engine (FastAPI + CLI).

Contoh penggunaan CLI:
  py main.py --serve                 # Menjalankan server FastAPI di http://localhost:8000
  py main.py --pipeline              # Menjalankan seluruh pipeline terintegrasi UAS
  py main.py --excel                 # Generate laporan Excel OpenPyXL
  py main.py --sheets                # Sinkronisasi Google Sheets 2 arah
  py main.py --ocr images/sample_01.png --mode hybrid_compare
  py main.py --backup                # Backup database SQLite + arsip ZIP aman
"""

from __future__ import annotations

import argparse
import hmac
import html as html_lib
import json
import logging
import re
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from apscheduler.schedulers.background import BackgroundScheduler
from fastapi import Depends, FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel, Field

from modules.config import (
    BACKUP_DIR,
    BASE_DIR,
    DATA_DIR,
    DB_BACKUP_PATH,
    DB_PATH,
    EXCEL_REPORT_PATH,
    IMAGES_DIR,
    NOTIFICATION_LOG_PATH,
    OCR_OUTPUT_PATH,
    OUTPUT_DIR,
    PROCESSED_CSV_PATH,
    RAW_CSV_PATH,
    UPLOADS_DIR,
    ZIP_BACKUP_PATH,
    ensure_directories,
    get_safe_integration_status,
    get_settings,
)
from modules.database import (
    add_comment,
    add_subscriber,
    anonymize_pii,
    create_article,
    create_backup,
    delete_alert_rule,
    delete_article,
    delete_comment,
    get_alert_rules,
    get_analytics,
    get_article_by_id,
    get_articles,
    get_comments,
    get_ocr_results,
    get_relational_join_preview,
    get_scrape_logs,
    get_subscribers,
    init_db,
    list_backup_history,
    unsubscribe_by_token,
    upsert_alert_rule,
    update_article,
    verify_backup_archive,
)
from modules.excel_report import generate_excel_report, read_excel_summary
from modules.google_sheets import get_sheets_status, sync_to_google_sheets
from modules.notification import dispatch_notification, read_notification_log_tail
from modules.ocr import (
    analyze_article_with_gemini,
    get_ocr_engine_status,
    list_sample_images,
    process_image_hybrid,
    read_ocr_output_tail,
)
from modules.pipeline import PipelineBusyError, get_pipeline_status, run_full_pipeline, start_pipeline_async
from modules.preprocessing import CATEGORY_META
from modules.security import (
    MAX_UPLOAD_BYTES,
    cleanup_old_files,
    rate_limiter,
    sanitize_ai_error,
    validate_uploaded_image_file,
)

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("berita-kini-api")

scheduler: BackgroundScheduler | None = None
ALLOWED_IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}


@asynccontextmanager
async def lifespan(_app: FastAPI):
    global scheduler
    ensure_directories()
    init_db(DB_PATH)
    cleaned = cleanup_old_files(UPLOADS_DIR, max_age_seconds=3600)
    if cleaned:
        logger.info("Membersihkan %d file upload sementara lama.", cleaned)
    settings = get_settings()
    if settings.scrape_interval_minutes > 0:
        scheduler = BackgroundScheduler()
        scheduler.add_job(
            run_full_pipeline,
            "interval",
            minutes=settings.scrape_interval_minutes,
            kwargs={"trigger_type": "scheduled"},
            id="auto_news_pipeline",
            replace_existing=True,
        )
        scheduler.start()
        logger.info("Scheduler otomatis aktif setiap %d menit.", settings.scrape_interval_minutes)
    yield
    if scheduler and scheduler.running:
        scheduler.shutdown(wait=False)


app = FastAPI(
    title="Berita Kini — Automation Systems API",
    description="Backend Python terintegrasi (Scraping, CSV, SQLite JOIN/CRUD, OpenPyXL, Google Sheets, Notifikasi, Hybrid OCR + Gemini VLM).",
    version="2.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=list(get_settings().cors_origins) + ["http://127.0.0.1:4200", "http://127.0.0.1:4000"],
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "Accept", "X-Admin-Key"],
)


@app.middleware("http")
async def security_headers_middleware(request: Request, call_next):
    """Menambahkan header keamanan HTTP, X-Request-ID observability, dan log durasi."""
    req_id = request.headers.get("X-Request-ID", "").strip()[:40] or uuid.uuid4().hex[:12]
    t0 = time.perf_counter()
    response = await call_next(request)
    elapsed_ms = (time.perf_counter() - t0) * 1000
    response.headers["X-Request-ID"] = req_id
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    path = request.url.path
    if path.startswith(("/api/downloads", "/api/subscribers", "/api/notifications", "/api/backup", "/api/ocr/history")):
        response.headers["Cache-Control"] = "no-store"
    logger.info("req_id=%s %s %s -> %d (%.1fms)", req_id, request.method, path, response.status_code, elapsed_ms)
    return response


def _enforce_rate_limit(request: Request, bucket: str, max_requests: int, window_seconds: int) -> None:
    client_ip = request.client.host if request.client else "unknown"
    allowed, retry_after = rate_limiter.check(bucket, client_ip, max_requests, window_seconds)
    if not allowed:
        raise HTTPException(
            status_code=429,
            detail=f"Terlalu banyak permintaan. Coba lagi dalam {retry_after} detik.",
            headers={"Retry-After": str(retry_after)},
        )


def require_admin(request: Request) -> None:
    """Autentikasi Admin API Key (constant-time) untuk endpoint sensitif/destruktif."""
    settings = get_settings()
    if not settings.admin_auth_configured:
        raise HTTPException(
            status_code=503,
            detail="ADMIN_API_KEY belum dikonfigurasi (minimal 16 karakter) pada file .env.",
        )
    provided = request.headers.get("X-Admin-Key", "").strip()
    if not provided or not hmac.compare_digest(provided, settings.admin_api_key):
        raise HTTPException(
            status_code=401,
            detail="Akses admin ditolak. Masukkan X-Admin-Key yang valid dari file .env.",
        )


# ---------- Pydantic Schemas ----------

class ArticleCreateRequest(BaseModel):
    title: str = Field(..., min_length=4, max_length=280)
    link: str = Field(..., min_length=8)
    contentSnippet: str = Field(default="")
    categorySlug: str = Field(default="bencana-umum")
    sourceName: str = Field(default="Input Manual")
    author: str = Field(default="Redaksi")
    imageUrl: str = Field(default="")


class ArticleUpdateRequest(BaseModel):
    title: str | None = None
    contentSnippet: str | None = None
    categorySlug: str | None = None
    isBookmarked: bool | None = None
    sentiment: str | None = None
    tags: list[str] | None = None


class CommentCreateRequest(BaseModel):
    authorName: str = Field(default="Pembaca", max_length=60)
    body: str = Field(..., min_length=1, max_length=1200)
    parentId: int | None = None


class SubscriberCreateRequest(BaseModel):
    email: str = Field(..., min_length=5, max_length=120)
    name: str = Field(default="Pembaca", max_length=60)
    categories: list[str] = Field(default_factory=list, max_length=12)
    keywords: list[str] = Field(default_factory=list, max_length=10)


class AlertRuleRequest(BaseModel):
    keyword: str = Field(..., min_length=2, max_length=60)
    channel: str = Field(default="log")


class PipelineRunRequest(BaseModel):
    limitPerSource: int = Field(default=12, ge=3, le=30)
    keywordFilter: str | None = None
    syncSheets: bool = True
    sendNotification: bool = True


class NotifyTestRequest(BaseModel):
    subject: str = Field(default="[Berita Kini] Tes Notifikasi Digest Berita")
    message: str = Field(default="")
    attachExcel: bool = False
    sendDigestTopNews: bool = True


class SampleOcrRequest(BaseModel):
    filename: str
    mode: str = Field(default="hybrid_compare")


class HelpReportRequest(BaseModel):
    section: str = Field(default="kontak")
    name: str = Field(..., min_length=2, max_length=80)
    email: str = Field(..., min_length=5, max_length=120)
    message: str = Field(..., min_length=4, max_length=2000)


# ---------- System Status & Analytics ----------

@app.get("/api/health")
def api_health() -> dict[str, Any]:
    return {
        "status": "ok",
        "service": "Berita Kini Automation Engine",
        "integrations": get_safe_integration_status(),
        "ocr_engine": get_ocr_engine_status(),
        "sheets": get_sheets_status(),
    }


@app.get("/api/categories")
def api_categories() -> list[dict[str, str]]:
    return [{"slug": k, "name": v["name"], "color": v["color"]} for k, v in CATEGORY_META.items() if k != "terbaru"]


@app.get("/api/analytics")
def api_analytics() -> dict[str, Any]:
    return {
        **get_analytics(DB_PATH),
        "join_preview": get_relational_join_preview(limit=15, db_path=DB_PATH),
        "files": {
            "raw_csv": {"exists": RAW_CSV_PATH.exists(), "size": RAW_CSV_PATH.stat().st_size if RAW_CSV_PATH.exists() else 0},
            "processed_csv": {"exists": PROCESSED_CSV_PATH.exists(), "size": PROCESSED_CSV_PATH.stat().st_size if PROCESSED_CSV_PATH.exists() else 0},
            "excel": {"exists": EXCEL_REPORT_PATH.exists(), "size": EXCEL_REPORT_PATH.stat().st_size if EXCEL_REPORT_PATH.exists() else 0},
            "ocr_txt": {"exists": OCR_OUTPUT_PATH.exists(), "size": OCR_OUTPUT_PATH.stat().st_size if OCR_OUTPUT_PATH.exists() else 0},
            "notification_log": {"exists": NOTIFICATION_LOG_PATH.exists(), "size": NOTIFICATION_LOG_PATH.stat().st_size if NOTIFICATION_LOG_PATH.exists() else 0},
            "db_backup": {"exists": DB_BACKUP_PATH.exists(), "size": DB_BACKUP_PATH.stat().st_size if DB_BACKUP_PATH.exists() else 0},
            "zip_backup": {"exists": ZIP_BACKUP_PATH.exists(), "size": ZIP_BACKUP_PATH.stat().st_size if ZIP_BACKUP_PATH.exists() else 0},
        },
        "integrations": get_safe_integration_status(),
        "ocr_engine": get_ocr_engine_status(),
    }


# ---------- Articles CRUD (SQLite JOIN) ----------

@app.get("/api/articles")
def api_list_articles(
    category: str | None = None,
    search: str | None = None,
    sentiment: str | None = None,
    bookmarked: bool = False,
    sort: str = Query("latest", pattern="^(latest|popular)$"),
    limit: int = Query(40, ge=1, le=200),
    offset: int = Query(0, ge=0),
) -> dict[str, Any]:
    items, total = get_articles(
        category=category,
        search=search,
        sentiment=sentiment,
        bookmarked_only=bookmarked,
        sort=sort,
        limit=limit,
        offset=offset,
        db_path=DB_PATH,
    )
    return {"total": total, "items": items}


@app.get("/api/articles/{article_id}")
def api_get_article(article_id: str, track_view: bool = True) -> dict[str, Any]:
    art = get_article_by_id(article_id, increment_view=track_view, db_path=DB_PATH)
    if not art:
        raise HTTPException(status_code=404, detail="Artikel tidak ditemukan di database.")
    return art


@app.post("/api/articles", status_code=201, dependencies=[Depends(require_admin)])
def api_create_article(payload: ArticleCreateRequest) -> dict[str, Any]:
    try:
        return create_article(payload.model_dump(), db_path=DB_PATH)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        if "UNIQUE constraint" in str(exc):
            raise HTTPException(status_code=409, detail="Artikel dengan URL tersebut sudah ada.") from exc
        logger.exception("Gagal membuat artikel manual")
        raise HTTPException(status_code=500, detail="Terjadi kesalahan internal saat menyimpan artikel.") from exc


@app.put("/api/articles/{article_id}", dependencies=[Depends(require_admin)])
def api_update_article(article_id: str, payload: ArticleUpdateRequest) -> dict[str, Any]:
    updated = update_article(article_id, payload.model_dump(exclude_none=True), db_path=DB_PATH)
    if not updated:
        raise HTTPException(status_code=404, detail="Artikel tidak ditemukan.")
    return updated


@app.delete("/api/articles/{article_id}", dependencies=[Depends(require_admin)])
def api_delete_article(article_id: str) -> dict[str, Any]:
    deleted = delete_article(article_id, db_path=DB_PATH)
    if not deleted:
        raise HTTPException(status_code=404, detail="Artikel tidak ditemukan.")
    return {"deleted": True, "id": article_id}


@app.post("/api/articles/{article_id}/summarize", dependencies=[Depends(require_admin)])
def api_summarize_article(article_id: str, request: Request) -> dict[str, Any]:
    _enforce_rate_limit(request, "summarize", max_requests=12, window_seconds=60)
    art = get_article_by_id(article_id, increment_view=False, db_path=DB_PATH)
    if not art:
        raise HTTPException(status_code=404, detail="Artikel tidak ditemukan.")
    try:
        ai_res = analyze_article_with_gemini(art["title"], art["contentSnippet"], art["category"])
        updated = update_article(
            article_id,
            {"aiSummary": ai_res["summary"], "sentiment": ai_res["sentiment"]},
            db_path=DB_PATH,
        )
        return {"article": updated, "ai": ai_res}
    except Exception as exc:
        logger.warning("Ringkasan AI gagal untuk %s: %s", article_id, type(exc).__name__)
        raise HTTPException(status_code=503, detail=sanitize_ai_error(exc)) from exc


# ---------- Comments CRUD ----------

@app.get("/api/articles/{article_id}/comments")
def api_get_comments(article_id: str) -> list[dict[str, Any]]:
    return get_comments(article_id, db_path=DB_PATH)


@app.post("/api/articles/{article_id}/comments", status_code=201)
def api_add_comment(article_id: str, payload: CommentCreateRequest) -> dict[str, Any]:
    try:
        return add_comment(article_id, payload.authorName, payload.body, payload.parentId, db_path=DB_PATH)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.delete("/api/comments/{comment_id}", dependencies=[Depends(require_admin)])
def api_delete_comment(comment_id: int) -> dict[str, Any]:
    if not delete_comment(comment_id, db_path=DB_PATH):
        raise HTTPException(status_code=404, detail="Komentar tidak ditemukan.")
    return {"deleted": True, "id": comment_id}


# ---------- Subscribers, Alerts & Help Form ----------

@app.get("/api/subscribers", dependencies=[Depends(require_admin)])
def api_list_subscribers() -> list[dict[str, Any]]:
    return get_subscribers(db_path=DB_PATH)


@app.post("/api/subscribers", status_code=201)
def api_add_subscriber(payload: SubscriberCreateRequest, request: Request) -> dict[str, Any]:
    _enforce_rate_limit(request, "subscribers", max_requests=8, window_seconds=60)
    try:
        sub = add_subscriber(
            payload.email,
            payload.name,
            categories=payload.categories,
            keywords=payload.keywords,
            db_path=DB_PATH,
        )
        token = sub.pop("unsubscribe_token", "")
        topics_txt = ", ".join(sub.get("category_names") or []) or "Semua Kategori"
        kw_txt = ", ".join(sub.get("keywords") or [])
        pref_info = f"Topik: {topics_txt}" + (f" | Keyword: {kw_txt}" if kw_txt else "")
        dispatch_notification(
            subject="Selamat Datang di Digest Berita Kini!",
            plain_message=(
                f"Halo {sub['name']}, email {sub['email']} berhasil terdaftar untuk menerima "
                f"ringkasan berita otomatis.\n{pref_info}"
            ),
            trigger_event="subscriber_joined",
            extra_email=sub["email"],
            extra_unsubscribe_token=token,
            db_path=DB_PATH,
        )
        return {"subscriber": sub, "message": f"Berhasil berlangganan! ({pref_info})"}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/subscribers/unsubscribe", response_class=HTMLResponse)
def api_unsubscribe_subscriber(token: str = Query(..., min_length=16, max_length=128)) -> HTMLResponse:
    res = unsubscribe_by_token(token, db_path=DB_PATH)
    if not res:
        return HTMLResponse(
            status_code=404,
            content=(
                "<!doctype html><html lang='id'><head><meta charset='utf-8'><title>Unsubscribe — Berita Kini</title></head>"
                "<body style='font-family:Inter,Arial,sans-serif;text-align:center;padding:60px 20px;color:#0f172a'>"
                "<h2 style='color:#dc2626'>Tautan Tidak Valid</h2>"
                "<p>Token berhenti berlangganan tidak ditemukan atau sudah tidak aktif.</p></body></html>"
            ),
        )
    safe_name = html_lib.escape(str(res.get("name", "Pembaca")))
    return HTMLResponse(
        status_code=200,
        content=(
            "<!doctype html><html lang='id'><head><meta charset='utf-8'><title>Berhasil Unsubscribe — Berita Kini</title></head>"
            "<body style='font-family:Inter,Arial,sans-serif;text-align:center;padding:60px 20px;color:#0f172a'>"
            "<h2 style='color:#16a34a'>Berhasil Berhenti Berlangganan</h2>"
            f"<p>Halo <strong>{safe_name}</strong>, alamat email Anda telah dinonaktifkan dari daftar digest Berita Kini.</p>"
            "</body></html>"
        ),
    )


@app.get("/api/alerts")
def api_list_alerts() -> list[dict[str, Any]]:
    return get_alert_rules(active_only=False, db_path=DB_PATH)


@app.post("/api/alerts", status_code=201, dependencies=[Depends(require_admin)])
def api_create_alert(payload: AlertRuleRequest) -> dict[str, Any]:
    try:
        return upsert_alert_rule(payload.keyword, payload.channel, source="studio", db_path=DB_PATH)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.delete("/api/alerts/{rule_id}", dependencies=[Depends(require_admin)])
def api_delete_alert(rule_id: int) -> dict[str, Any]:
    if not delete_alert_rule(rule_id, db_path=DB_PATH):
        raise HTTPException(status_code=404, detail="Aturan alert tidak ditemukan.")
    return {"deleted": True, "id": rule_id}


@app.post("/api/help/submit")
def api_help_submit(payload: HelpReportRequest, request: Request) -> dict[str, Any]:
    _enforce_rate_limit(request, "help_submit", max_requests=8, window_seconds=60)
    msg = f"Seksi: {payload.section}\nPengirim: {payload.name} <{payload.email}>\n\n{payload.message}"
    results = dispatch_notification(
        subject=f"[Bantuan Berita Kini - {payload.section.title()}] Pesan dari {payload.name}",
        plain_message=msg,
        trigger_event="help_form",
        db_path=DB_PATH,
    )
    return {"status": "received", "message": "Pesan Anda tercatat & diteruskan ke tim Berita Kini.", "notifications": results}


# ---------- Pipeline, Excel, Google Sheets, Notifications, Backup ----------

@app.post("/api/pipeline/run", dependencies=[Depends(require_admin)])
def api_run_pipeline(request: Request, payload: PipelineRunRequest | None = None) -> dict[str, Any]:
    _enforce_rate_limit(request, "pipeline", max_requests=3, window_seconds=300)
    req = payload or PipelineRunRequest()
    try:
        return run_full_pipeline(
            trigger_type="studio_ui",
            limit_per_source=req.limitPerSource,
            keyword_filter=req.keywordFilter,
            sync_sheets=req.syncSheets,
            send_summary_notification=req.sendNotification,
        )
    except PipelineBusyError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("Eksekusi pipeline gagal")
        raise HTTPException(status_code=500, detail="Pipeline gagal dijalankan. Periksa log server.") from exc


@app.post("/api/pipeline/start", status_code=202, dependencies=[Depends(require_admin)])
def api_start_pipeline(request: Request, payload: PipelineRunRequest | None = None) -> dict[str, Any]:
    """Menjalankan pipeline di background agar UI bisa memantau progress live 1/7 s.d. 7/7."""
    _enforce_rate_limit(request, "pipeline", max_requests=4, window_seconds=300)
    req = payload or PipelineRunRequest()
    try:
        return start_pipeline_async(
            trigger_type="studio_ui",
            limit_per_source=req.limitPerSource,
            keyword_filter=req.keywordFilter,
            sync_sheets=req.syncSheets,
            send_summary_notification=req.sendNotification,
        )
    except PipelineBusyError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@app.get("/api/pipeline/status")
def api_pipeline_status() -> dict[str, Any]:
    return get_pipeline_status()


@app.get("/api/pipeline/logs")
def api_pipeline_logs(limit: int = Query(20, ge=1, le=100)) -> list[dict[str, Any]]:
    return get_scrape_logs(limit=limit, db_path=DB_PATH)


@app.post("/api/excel/generate", dependencies=[Depends(require_admin)])
def api_excel_generate() -> dict[str, Any]:
    return generate_excel_report(EXCEL_REPORT_PATH, DB_PATH)


@app.get("/api/excel/read")
def api_excel_read() -> dict[str, Any]:
    return read_excel_summary(EXCEL_REPORT_PATH)


@app.get("/api/sheets/status")
def api_sheets_status() -> dict[str, Any]:
    return get_sheets_status()


@app.post("/api/sheets/sync", dependencies=[Depends(require_admin)])
def api_sheets_sync(request: Request) -> dict[str, Any]:
    _enforce_rate_limit(request, "sheets_sync", max_requests=10, window_seconds=60)
    try:
        return sync_to_google_sheets(DB_PATH)
    except Exception as exc:
        logger.exception("Sinkronisasi Google Sheets gagal")
        raise HTTPException(status_code=500, detail="Gagal sinkronisasi Google Sheets. Periksa kredensial dan log server.") from exc


@app.post("/api/notifications/test", dependencies=[Depends(require_admin)])
def api_notify_test(payload: NotifyTestRequest, request: Request) -> dict[str, Any]:
    _enforce_rate_limit(request, "notify_test", max_requests=6, window_seconds=60)
    msg = payload.message.strip()
    if payload.sendDigestTopNews or not msg:
        top, _ = get_articles(sort="latest", limit=5, db_path=DB_PATH)
        lines = [f"- {a['title']} ({a['category']})\n  {a['link']}" for a in top]
        msg = (msg + "\n\n" if msg else "") + "Top 5 Berita Terbaru:\n" + ("\n".join(lines) if lines else "(Belum ada data berita)")
    res = dispatch_notification(
        subject=payload.subject,
        plain_message=msg,
        trigger_event="manual_digest",
        attach_excel=payload.attachExcel,
        db_path=DB_PATH,
    )
    return {"results": res, "log_tail": read_notification_log_tail(40)}


@app.get("/api/notifications/logs", dependencies=[Depends(require_admin)])
def api_notification_logs() -> dict[str, Any]:
    from modules.database import get_notification_logs

    return {
        "rows": get_notification_logs(limit=50, db_path=DB_PATH),
        "log_file_tail": read_notification_log_tail(80),
    }


@app.post("/api/backup/run", dependencies=[Depends(require_admin)])
def api_backup_run(request: Request) -> dict[str, Any]:
    _enforce_rate_limit(request, "backup", max_requests=6, window_seconds=60)
    try:
        return create_backup(DB_PATH, DB_BACKUP_PATH, ZIP_BACKUP_PATH)
    except Exception as exc:
        logger.exception("Backup gagal")
        raise HTTPException(status_code=500, detail="Backup gagal dibuat. Periksa log server.") from exc


@app.get("/api/backup/history", dependencies=[Depends(require_admin)])
def api_backup_history() -> list[dict[str, Any]]:
    return list_backup_history(ZIP_BACKUP_PATH)


@app.post("/api/backup/verify", dependencies=[Depends(require_admin)])
def api_backup_verify() -> dict[str, Any]:
    return verify_backup_archive(ZIP_BACKUP_PATH)


@app.post("/api/admin/anonymize-pii", dependencies=[Depends(require_admin)])
def api_anonymize_pii() -> dict[str, Any]:
    """Menyamarkan data pribadi (subscriber & form bantuan) sebelum pengumpulan tugas UAS."""
    return anonymize_pii(DB_PATH)


@app.get("/api/admin/verify", dependencies=[Depends(require_admin)])
def api_admin_verify() -> dict[str, bool]:
    """Endpoint ringan untuk memvalidasi Admin Key di UI Studio AI."""
    return {"authenticated": True}


@app.get("/api/downloads/{artifact}", dependencies=[Depends(require_admin)])
def api_download_artifact(artifact: str):
    mapping = {
        "excel": (EXCEL_REPORT_PATH, "laporan.xlsx"),
        "raw-csv": (RAW_CSV_PATH, "raw_data.csv"),
        "processed-csv": (PROCESSED_CSV_PATH, "processed_data.csv"),
        "ocr-txt": (OCR_OUTPUT_PATH, "hasil_ocr.txt"),
        "notification-log": (NOTIFICATION_LOG_PATH, "notification_log.txt"),
        "backup-zip": (ZIP_BACKUP_PATH, "backup_data.zip"),
        "backup-db": (DB_BACKUP_PATH, "database_backup.db"),
    }
    if artifact not in mapping:
        raise HTTPException(status_code=404, detail="Artefak tidak dikenal.")
    path, dl_name = mapping[artifact]
    if not path.exists():
        raise HTTPException(status_code=404, detail=f"File {dl_name} belum dibuat. Jalankan pipeline terlebih dahulu.")
    return FileResponse(path=str(path), filename=dl_name)


# ---------- Hybrid OCR + Gemini VLM ----------

@app.get("/api/ocr/status")
def api_ocr_status() -> dict[str, Any]:
    return {
        "engine": get_ocr_engine_status(),
        "samples": list_sample_images(),
        "output_tail": read_ocr_output_tail(4000),
    }


@app.get("/api/ocr/samples/{filename}")
def api_ocr_sample_image(filename: str):
    safe_name = Path(filename).name
    target = (IMAGES_DIR / safe_name).resolve()
    if target.parent != IMAGES_DIR.resolve() or not target.exists():
        raise HTTPException(status_code=404, detail="Gambar contoh tidak ditemukan.")
    return FileResponse(str(target))


@app.get("/api/ocr/history")
def api_ocr_history(limit: int = Query(30, ge=1, le=100)) -> list[dict[str, Any]]:
    return get_ocr_results(limit=limit, db_path=DB_PATH)


@app.post("/api/ocr/sample", dependencies=[Depends(require_admin)])
def api_ocr_run_sample(payload: SampleOcrRequest, request: Request) -> dict[str, Any]:
    _enforce_rate_limit(request, "ocr", max_requests=10, window_seconds=60)
    safe_name = Path(payload.filename).name
    target = (IMAGES_DIR / safe_name).resolve()
    if target.parent != IMAGES_DIR.resolve() or not target.exists():
        raise HTTPException(status_code=404, detail="Gambar contoh tidak ditemukan.")
    return process_image_hybrid(target, mode=payload.mode, save_to_db=True, db_path=DB_PATH)


@app.post("/api/ocr/analyze", dependencies=[Depends(require_admin)])
async def api_ocr_upload_analyze(
    request: Request,
    file: UploadFile = File(...),
    mode: str = Form("hybrid_compare"),
) -> dict[str, Any]:
    _enforce_rate_limit(request, "ocr", max_requests=10, window_seconds=60)
    ensure_directories()
    orig_name = Path(file.filename or "upload.png").name
    ext = Path(orig_name).suffix.lower()
    if ext not in ALLOWED_IMAGE_EXTS:
        raise HTTPException(status_code=400, detail=f"Format file tidak didukung. Gunakan: {', '.join(sorted(ALLOWED_IMAGE_EXTS))}")

    safe_stem = re.sub(r"[^a-zA-Z0-9_-]", "_", Path(orig_name).stem)[:40] or "image"
    saved_path = UPLOADS_DIR / f"{safe_stem}_{uuid.uuid4().hex[:8]}{ext}"

    # Streaming read per chunk untuk mencegah kehabisan RAM pada file besar
    total_read = 0
    try:
        with saved_path.open("wb") as out:
            while True:
                chunk = await file.read(65536)
                if not chunk:
                    break
                total_read += len(chunk)
                if total_read > MAX_UPLOAD_BYTES:
                    raise HTTPException(status_code=413, detail="Ukuran gambar maksimal 10 MB.")
                out.write(chunk)

        if total_read == 0:
            raise HTTPException(status_code=400, detail="File gambar kosong.")

        # Validasi magic bytes & dimensi piksel (anti file palsu / decompression bomb)
        ok, info = validate_uploaded_image_file(saved_path)
        if not ok:
            raise HTTPException(status_code=400, detail=info)

        return process_image_hybrid(saved_path, mode=mode, save_to_db=True, db_path=DB_PATH)
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("Gagal memproses upload gambar OCR")
        raise HTTPException(status_code=500, detail="Gagal memproses gambar OCR. Periksa log server.") from exc
    finally:
        # Hapus file sementara setelah diproses agar uploads/ tidak menumpuk data sensitif
        saved_path.unlink(missing_ok=True)
        cleanup_old_files(UPLOADS_DIR, max_age_seconds=3600)


# ---------- Static Angular SPA Serving (Single-Port Tunnel / Deploy) ----------

ANGULAR_DIST_DIR = (BASE_DIR / "dist" / "berita" / "browser").resolve()
STATIC_ASSET_EXTS = {
    ".js", ".mjs", ".css", ".map", ".png", ".jpg", ".jpeg", ".webp",
    ".gif", ".svg", ".ico", ".woff", ".woff2", ".ttf", ".json", ".txt",
}


@app.get("/{full_path:path}", include_in_schema=False)
def serve_angular_spa(full_path: str):
    """Melayani hasil build Angular di port 8000 agar cukup 1 tunnel/port."""
    if full_path.startswith("api/") or full_path == "api":
        raise HTTPException(status_code=404, detail="Endpoint API tidak ditemukan.")
    if not ANGULAR_DIST_DIR.exists():
        raise HTTPException(
            status_code=404,
            detail="Build Angular belum ada. Jalankan 'npm run build' terlebih dahulu.",
        )

    # Cek file statis aman (cegah path traversal)
    if full_path:
        candidate = (ANGULAR_DIST_DIR / full_path).resolve()
        try:
            candidate.relative_to(ANGULAR_DIST_DIR)
            if candidate.is_file():
                # Jangan cache HTML agar browser selalu mengambil hash chunk JS terbaru setelah rebuild
                headers = {"Cache-Control": "no-cache"} if candidate.suffix.lower() == ".html" else {}
                return FileResponse(str(candidate), headers=headers)
        except ValueError:
            raise HTTPException(status_code=403, detail="Akses path ditolak.")
        # Jangan kembalikan index.csr.html (text/html) untuk aset statis / chunk JS yang sudah kedaluwarsa
        if Path(full_path).suffix.lower() in STATIC_ASSET_EXTS:
            raise HTTPException(status_code=404, detail="Aset statis tidak ditemukan. Silakan muat ulang halaman.")

    # Gunakan index.csr.html (SPA shell bersih tanpa flash halaman lain/hydration mismatch)
    csr_index = ANGULAR_DIST_DIR / "index.csr.html"
    if csr_index.exists():
        return FileResponse(str(csr_index), headers={"Cache-Control": "no-cache"})
    index_file = ANGULAR_DIST_DIR / "index.html"
    if index_file.exists():
        return FileResponse(str(index_file), headers={"Cache-Control": "no-cache"})
    raise HTTPException(status_code=404, detail="index.html tidak ditemukan.")


# ---------- CLI Runner ----------

def main() -> None:
    parser = argparse.ArgumentParser(description="Berita Kini — UAS Automation Systems Backend & CLI")
    parser.add_argument("--serve", action="store_true", help="Jalankan FastAPI server di port 8000")
    parser.add_argument("--port", type=int, default=8000, help="Port server FastAPI (default: 8000)")
    parser.add_argument("--pipeline", action="store_true", help="Jalankan pipeline lengkap end-to-end")
    parser.add_argument("--excel", action="store_true", help="Generate laporan Excel OpenPyXL")
    parser.add_argument("--sheets", action="store_true", help="Sinkronisasi Google Sheets 2 arah")
    parser.add_argument("--ocr", type=str, help="Path file gambar untuk diproses Hybrid OCR + Gemini VLM")
    parser.add_argument("--mode", type=str, default="hybrid_compare", choices=["ocr_only", "ocr_llm", "hybrid_compare"])
    parser.add_argument("--backup", action="store_true", help="Buat backup SQLite + ZIP aman")
    args = parser.parse_args()

    ensure_directories()
    init_db(DB_PATH)

    ran_action = False
    if args.pipeline:
        ran_action = True
        print(json.dumps(run_full_pipeline(trigger_type="cli"), indent=2, ensure_ascii=False))
    if args.excel:
        ran_action = True
        print(json.dumps(generate_excel_report(EXCEL_REPORT_PATH, DB_PATH), indent=2, ensure_ascii=False))
    if args.sheets:
        ran_action = True
        print(json.dumps(sync_to_google_sheets(DB_PATH), indent=2, ensure_ascii=False))
    if args.ocr:
        ran_action = True
        res = process_image_hybrid(Path(args.ocr), mode=args.mode, save_to_db=True, db_path=DB_PATH)
        print(json.dumps(res, indent=2, ensure_ascii=False))
    if args.backup:
        ran_action = True
        print(json.dumps(create_backup(DB_PATH), indent=2, ensure_ascii=False))

    if args.serve or not ran_action:
        import uvicorn

        host = get_settings().bind_host
        logger.info("Menjalankan server pada %s:%d (ubah HOST di .env bila perlu)", host, args.port)
        uvicorn.run("main:app", host=host, port=args.port, reload=False)


if __name__ == "__main__":
    main()
