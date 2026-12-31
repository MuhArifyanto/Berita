"""Orchestrator pipeline terintegrasi end-to-end Berita Kini UAS.

Mendukung eksekusi sinkron (CLI/test) maupun asinkron (background thread + live
step progress 1/7 s.d. 7/7 untuk Automation Studio).
"""

from __future__ import annotations

import logging
import threading
import time
import uuid
from datetime import datetime, timezone
from typing import Any

from modules.config import DB_PATH, PROCESSED_CSV_PATH, ensure_directories
from modules.database import create_backup, log_scrape, upsert_articles
from modules.excel_report import generate_excel_report
from modules.google_sheets import sync_to_google_sheets
from modules.notification import check_and_notify_keyword_alerts, dispatch_notification
from modules.preprocessing import (
    organize_articles_by_category,
    preprocess_articles,
    save_processed_csv,
    save_uts_compatible_outputs,
)
from modules.scraper import scrape_news

logger = logging.getLogger(__name__)

# Mutex mencegah 2 eksekusi pipeline bertabrakan menulis SQLite/Excel/ZIP bersamaan
PIPELINE_LOCK = threading.Lock()
_STATE_LOCK = threading.Lock()
_PIPELINE_STATE: dict[str, Any] = {
    "running": False,
    "job_id": "",
    "step_index": 0,
    "total_steps": 7,
    "step_label": "Idle",
    "progress_pct": 0,
    "started_at": "",
    "finished_at": "",
    "last_status": "idle",
    "last_error": "",
    "last_result": None,
}


class PipelineBusyError(RuntimeError):
    """Dilempar bila pipeline lain masih sedang berjalan."""


def _set_progress(step_index: int, label: str, **extra: Any) -> None:
    with _STATE_LOCK:
        _PIPELINE_STATE["step_index"] = step_index
        _PIPELINE_STATE["step_label"] = label
        _PIPELINE_STATE["progress_pct"] = int(round((step_index / 7) * 100))
        _PIPELINE_STATE.update(extra)


def get_pipeline_status() -> dict[str, Any]:
    """Snapshot status progress pipeline yang thread-safe."""
    with _STATE_LOCK:
        return dict(_PIPELINE_STATE)


def _execute_pipeline_locked(
    job_id: str,
    trigger_type: str,
    limit_per_source: int,
    keyword_filter: str | None,
    sync_sheets: bool,
    send_summary_notification: bool,
) -> dict[str, Any]:
    ensure_directories()
    started = time.perf_counter()
    now_iso = datetime.now(timezone.utc).isoformat()
    _set_progress(0, "Memulai pipeline...", running=True, job_id=job_id, started_at=now_iso, finished_at="", last_status="running", last_error="")

    try:
        # 1. Web Scraping Multi-Sumber (detik.com UTS + RSS resmi)
        _set_progress(1, "Mengambil berita dari detik.com & feed RSS resmi...")
        raw_items, scrape_summary = scrape_news(limit_per_source=max(limit_per_source, 20), save_csv=True)

        # 2. Preprocessing, Filter Bencana Alam, Validasi & Pengorganisasian File (UTS)
        _set_progress(2, "Menyaring berita bencana alam & mengorganisasi CSV...")
        processed = preprocess_articles(raw_items, keyword_filter=keyword_filter, disaster_only=True)
        save_processed_csv(processed, PROCESSED_CSV_PATH)
        organized_files = organize_articles_by_category(processed)
        save_uts_compatible_outputs(processed, raw_count=len(raw_items))

        # 3. Simpan ke Database Relasional SQLite (Chapter 16)
        _set_progress(3, "Menyimpan artikel ke SQLite (database/project.db)...")
        db_res = upsert_articles(processed, db_path=DB_PATH)
        new_articles = db_res["inserted_articles"]

        # 4. Deteksi Keyword Alert & Notifikasi Otomatis (Chapter 20)
        _set_progress(4, "Memeriksa aturan keyword alert & notifikasi...")
        alert_res = check_and_notify_keyword_alerts(new_articles, db_path=DB_PATH)

        # 5. Generate Laporan Excel OpenPyXL + Rumus + Grafik (Chapter 14)
        _set_progress(5, "Menghasilkan laporan Excel OpenPyXL...")
        excel_res = generate_excel_report(db_path=DB_PATH)

        # 6. Sinkronisasi Google Sheets 2 arah (Chapter 15)
        _set_progress(6, "Menyinkronkan ke Google Sheets...")
        sheets_res = (
            sync_to_google_sheets(db_path=DB_PATH)
            if sync_sheets
            else {"synced": False, "mode": "skipped", "message": "Dilewati oleh pengguna."}
        )

        # 7. Backup Aman SQLite + ZIP ber-rotasi (UTS)
        _set_progress(7, "Membuat & memverifikasi backup SQLite + ZIP...")
        backup_res = create_backup(db_path=DB_PATH)

        duration = round(time.perf_counter() - started, 2)
        summary_msg = (
            f"Scrape {len(raw_items)} raw -> {len(processed)} bersih | "
            f"{db_res['inserted_count']} artikel baru, {db_res['updated_count']} diperbarui | "
            f"{alert_res['matched_count']} alert | Excel OK | "
            f"Sheets: {sheets_res.get('mode', 'off')} | Backup ZIP OK ({duration}s)."
        )

        if send_summary_notification:
            dispatch_notification(
                subject="[Berita Kini Bencana Alam] Sinkronisasi Selesai",
                plain_message=summary_msg,
                trigger_event="pipeline_complete",
                attach_excel=False,
                db_path=DB_PATH,
            )

        log_id = log_scrape(
            {
                "trigger_type": trigger_type,
                "raw_count": len(raw_items),
                "processed_count": len(processed),
                "new_inserted": db_res["inserted_count"],
                "alerts_triggered": alert_res["matched_count"],
                "excel_path": excel_res["output_path"],
                "sheets_synced": sheets_res.get("synced", False),
                "backup_path": backup_res["zip_backup_path"],
                "status": "success",
                "message": summary_msg,
                "duration_sec": duration,
            },
            db_path=DB_PATH,
        )

        result = {
            "log_id": log_id,
            "job_id": job_id,
            "status": "success",
            "duration_sec": duration,
            "message": summary_msg,
            "scrape": scrape_summary,
            "organized_files_count": len(organized_files),
            "database": {
                "inserted_count": db_res["inserted_count"],
                "updated_count": db_res["updated_count"],
            },
            "alerts": alert_res,
            "excel": excel_res,
            "google_sheets": sheets_res,
            "backup": backup_res,
        }
        _set_progress(
            7,
            "Selesai!",
            running=False,
            finished_at=datetime.now(timezone.utc).isoformat(),
            last_status="success",
            last_error="",
            last_result=result,
        )
        return result

    except Exception as exc:
        duration = round(time.perf_counter() - started, 2)
        err_msg = f"Pipeline gagal: {exc}"
        logger.exception(err_msg)
        dispatch_notification(
            subject="[Berita Kini Pipeline] ERROR",
            plain_message="Pipeline mengalami kendala. Periksa log server.",
            trigger_event="pipeline_error",
            db_path=DB_PATH,
        )
        log_scrape(
            {
                "trigger_type": trigger_type,
                "status": "error",
                "message": err_msg[:400],
                "duration_sec": duration,
            },
            db_path=DB_PATH,
        )
        _set_progress(
            _PIPELINE_STATE.get("step_index", 0),
            "Gagal — periksa log server",
            running=False,
            finished_at=datetime.now(timezone.utc).isoformat(),
            last_status="error",
            last_error="Pipeline gagal dijalankan. Periksa log server.",
        )
        raise


def run_full_pipeline(
    trigger_type: str = "manual",
    limit_per_source: int = 12,
    keyword_filter: str | None = None,
    sync_sheets: bool = True,
    send_summary_notification: bool = True,
) -> dict[str, Any]:
    """Menjalankan pipeline secara sinkron & thread-safe (CLI / test)."""
    if not PIPELINE_LOCK.acquire(blocking=False):
        raise PipelineBusyError("Pipeline lain masih sedang berjalan. Tunggu hingga selesai.")
    try:
        return _execute_pipeline_locked(
            job_id=uuid.uuid4().hex[:10],
            trigger_type=trigger_type,
            limit_per_source=limit_per_source,
            keyword_filter=keyword_filter,
            sync_sheets=sync_sheets,
            send_summary_notification=send_summary_notification,
        )
    finally:
        PIPELINE_LOCK.release()


def start_pipeline_async(
    trigger_type: str = "studio_ui",
    limit_per_source: int = 12,
    keyword_filter: str | None = None,
    sync_sheets: bool = True,
    send_summary_notification: bool = True,
) -> dict[str, Any]:
    """Menjalankan pipeline di background thread agar HTTP request tidak timeout."""
    if not PIPELINE_LOCK.acquire(blocking=False):
        raise PipelineBusyError("Pipeline lain masih sedang berjalan. Tunggu hingga selesai.")

    job_id = uuid.uuid4().hex[:10]
    _set_progress(
        0,
        "Menjadwalkan pipeline...",
        running=True,
        job_id=job_id,
        started_at=datetime.now(timezone.utc).isoformat(),
        finished_at="",
        last_status="running",
        last_error="",
    )

    def _worker() -> None:
        try:
            _execute_pipeline_locked(
                job_id=job_id,
                trigger_type=trigger_type,
                limit_per_source=limit_per_source,
                keyword_filter=keyword_filter,
                sync_sheets=sync_sheets,
                send_summary_notification=send_summary_notification,
            )
        except Exception:
            # Error sudah dicatat oleh _execute_pipeline_locked
            pass
        finally:
            PIPELINE_LOCK.release()

    t = threading.Thread(target=_worker, name=f"pipeline-{job_id}", daemon=True)
    t.start()
    return {"job_id": job_id, "status": "running"}
