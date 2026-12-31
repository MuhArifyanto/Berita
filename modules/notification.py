"""Modul notifikasi otomatis multi-channel (Chapter 20).

Mendukung:
- Email HTML via SMTP (dengan opsi lampiran laporan.xlsx)
- Pesan Telegram Bot API
- Log lokal persisten di output/notification_log.txt & tabel SQLite notification_logs

Seluruh notifikasi tetap tercatat meskipun kredensial SMTP/Telegram belum diisi
(mode dry-run), sehingga demo & pengujian selalu berjalan lancar.
"""

from __future__ import annotations

import html as html_lib
import logging
import re
import smtplib
from datetime import datetime
from email import encoders
from email.mime.base import MIMEBase
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from pathlib import Path
from typing import Any

import requests

from modules.config import DB_PATH, EXCEL_REPORT_PATH, NOTIFICATION_LOG_PATH, ensure_directories, get_settings
from modules.database import get_alert_rules, get_subscribers, log_notification_db
from modules.preprocessing import is_valid_http_url
from modules.security import mask_emails_in_text, sanitize_email_header

logger = logging.getLogger(__name__)


def _append_log_file(channel: str, recipient: str, subject: str, status: str, message: str) -> None:
    """Menulis log notifikasi dengan penyamaran alamat email (PII masking)."""
    ensure_directories()
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    safe_rcpt = mask_emails_in_text(recipient)
    safe_subject = mask_emails_in_text(subject)
    one_line_msg = mask_emails_in_text(" ".join((message or "").split())[:280])
    line = f"[{timestamp}] [{status.upper()}] [{channel.upper()}] To={safe_rcpt} | Subject={safe_subject} | {one_line_msg}\n"
    with NOTIFICATION_LOG_PATH.open("a", encoding="utf-8") as f:
        f.write(line)


def send_email_smtp(
    recipient: str,
    subject: str,
    html_body: str,
    attachment_path: Path | None = None,
) -> tuple[bool, str]:
    """Mengirim email HTML via SMTP (mendukung TLS port 587)."""
    s = get_settings()
    if not s.smtp_configured:
        return False, "SMTP belum dikonfigurasi pada .env (mode dry-run log)."

    safe_recipient = sanitize_email_header(recipient, max_length=160)
    safe_subject = sanitize_email_header(subject, max_length=180)
    if not safe_recipient or "@" not in safe_recipient:
        return False, "Alamat penerima email tidak valid."

    msg = MIMEMultipart()
    msg["From"] = sanitize_email_header(s.email_from or s.smtp_user, max_length=160)
    msg["To"] = safe_recipient
    msg["Subject"] = safe_subject
    msg.attach(MIMEText(html_body, "html", "utf-8"))

    if attachment_path and attachment_path.exists():
        part = MIMEBase("application", "octet-stream")
        part.set_payload(attachment_path.read_bytes())
        encoders.encode_base64(part)
        part.add_header("Content-Disposition", f'attachment; filename="{attachment_path.name}"')
        msg.attach(part)

    try:
        with smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=15) as server:
            server.ehlo()
            server.starttls()
            server.login(s.smtp_user, s.smtp_password)
            server.send_message(msg)
        return True, "Email terkirim melalui SMTP."
    except Exception as exc:
        logger.warning("Gagal kirim SMTP ke %s: %s", recipient, exc)
        return False, f"Gagal kirim SMTP: {exc}"


def send_telegram_message(text: str) -> tuple[bool, str]:
    """Mengirim pesan notifikasi melalui Telegram Bot API."""
    s = get_settings()
    if not s.telegram_configured:
        return False, "Telegram Bot belum dikonfigurasi pada .env (mode dry-run log)."

    url = f"https://api.telegram.org/bot{s.telegram_bot_token}/sendMessage"
    try:
        resp = requests.post(
            url,
            json={"chat_id": s.telegram_chat_id, "text": text[:3900], "disable_web_page_preview": False},
            timeout=12,
        )
        if resp.ok:
            return True, "Pesan Telegram terkirim."
        return False, f"Telegram API HTTP {resp.status_code}"
    except Exception as exc:
        logger.warning("Gagal kirim Telegram: %s", exc)
        return False, f"Gagal kirim Telegram: {exc}"


def _unsubscribe_url(token: str) -> str:
    if not token:
        return ""
    base = get_settings().public_api_base_url
    return f"{base}/api/subscribers/unsubscribe?token={token}"


def _build_unsubscribe_html(token: str) -> str:
    url = _unsubscribe_url(token)
    if not url:
        return ""
    safe_url = html_lib.escape(url, quote=True)
    return (
        "<hr style='border:none;border-top:1px solid #e2e8f0;margin:20px 0'>"
        "<p style='font-size:12px;color:#64748b'>"
        "Anda menerima email ini karena mendaftar di Berita Kini. "
        f"<a href='{safe_url}' style='color:#dc2626'>Berhenti berlangganan (Unsubscribe)</a>"
        "</p>"
    )


def _filter_articles_for_subscriber(
    articles: list[dict[str, Any]], subscriber: dict[str, Any]
) -> list[dict[str, Any]]:
    """Menyaring berita sesuai kategori & kata kunci pilihan subscriber."""
    cats = {c.lower().strip() for c in subscriber.get("categories", []) if c}
    kws = [str(k).lower().strip() for k in subscriber.get("keywords", []) if str(k).strip()]
    if not cats and not kws:
        return articles

    matched: list[dict[str, Any]] = []
    for art in articles:
        art_cat = str(art.get("category_slug", "") or art.get("categorySlug", "") or art.get("category_name", "")).lower()
        cat_hit = (not cats) or (art_cat in cats) or (art_cat.replace(" ", "-") in cats)
        if kws:
            haystack = f"{art.get('title', '')} {art.get('content_snippet', '')} {art.get('contentSnippet', '')}".lower()
            kw_hit = any(re.search(rf"\b{re.escape(kw)}\b", haystack) for kw in kws)
        else:
            kw_hit = True
        if cat_hit and kw_hit:
            matched.append(art)
    return matched


def dispatch_notification(
    subject: str,
    plain_message: str,
    html_body: str | None = None,
    trigger_event: str = "system",
    attach_excel: bool = False,
    extra_email: str | None = None,
    extra_unsubscribe_token: str = "",
    skip_subscribers: bool = False,
    db_path: Path = DB_PATH,
) -> list[dict[str, Any]]:
    """Mengirim notifikasi ke channel aktif (Email/Telegram) dan selalu mencatat ke log."""
    s = get_settings()
    results: list[dict[str, Any]] = []
    safe_subject = sanitize_email_header(subject)
    html_content = html_body or (
        f"<h3 style='font-family:Inter,Arial,sans-serif'>{html_lib.escape(safe_subject)}</h3>"
        f"<pre style='white-space:pre-wrap'>{html_lib.escape(plain_message)}</pre>"
    )
    excel_file = EXCEL_REPORT_PATH if attach_excel and EXCEL_REPORT_PATH.exists() else None

    # Peta email -> unsubscribe_token (kosong untuk admin EMAIL_TO)
    recipient_tokens: dict[str, str] = {}
    if extra_email:
        recipient_tokens[extra_email.strip().lower()] = extra_unsubscribe_token
    if s.email_to and not extra_email:
        for e in s.email_to.split(","):
            if e.strip():
                recipient_tokens.setdefault(e.strip().lower(), "")
    if not skip_subscribers and not extra_email:
        for sub in get_subscribers(active_only=True, include_tokens=True, db_path=db_path):
            recipient_tokens.setdefault(sub["email"].lower(), sub.get("unsubscribe_token", ""))

    recipients = list(recipient_tokens.keys())

    if s.smtp_configured and recipients:
        for rcpt in recipients[:20]:
            unsub_tok = recipient_tokens.get(rcpt, "")
            final_html = html_content + _build_unsubscribe_html(unsub_tok)
            ok, detail = send_email_smtp(rcpt, subject, final_html, attachment_path=excel_file)
            status = "sent" if ok else "failed"
            _append_log_file("email", rcpt, subject, status, detail)
            log_notification_db("email", rcpt, subject, f"{plain_message}\n[{detail}]", status, trigger_event, db_path)
            results.append({"channel": "email", "recipient": rcpt, "status": status, "detail": detail})
    else:
        rcpt = ", ".join(recipients) if recipients else "local-console"
        status = "dry_run"
        if s.smtp_configured and not recipients:
            detail = "Dicatat lokal di notification_log.txt (EMAIL_TO admin kosong; notifikasi personal dikirim ke subscriber aktif)."
        else:
            detail = "Dicatat lokal di notification_log.txt (SMTP belum diisi)."
        _append_log_file("email", rcpt, subject, status, plain_message)
        log_notification_db("email", rcpt, subject, plain_message, status, trigger_event, db_path)
        results.append({"channel": "email", "recipient": rcpt, "status": status, "detail": detail})

    if s.telegram_configured and not extra_email:
        ok, detail = send_telegram_message(f"{subject}\n\n{plain_message}")
        status = "sent" if ok else "failed"
        _append_log_file("telegram", s.telegram_chat_id, subject, status, detail)
        log_notification_db("telegram", s.telegram_chat_id, subject, plain_message, status, trigger_event, db_path)
        results.append({"channel": "telegram", "recipient": s.telegram_chat_id, "status": status, "detail": detail})

    return results


def send_personalized_subscriber_alerts(
    new_articles: list[dict[str, Any]],
    db_path: Path = DB_PATH,
) -> list[dict[str, Any]]:
    """Mengirim email alert terfilter per topik/keyword ke tiap subscriber aktif."""
    if not new_articles:
        return []
    subs = get_subscribers(active_only=True, include_tokens=True, db_path=db_path)
    sent_results: list[dict[str, Any]] = []
    for sub in subs[:30]:
        matched = _filter_articles_for_subscriber(new_articles, sub)
        if not matched:
            continue
        lines = [
            f"- {a.get('title', '')} ({a.get('category_name', a.get('category', ''))})\n  {a.get('link', '')}"
            for a in matched[:10]
        ]
        pref_label = ", ".join(sub.get("category_names") or []) or "Semua Kategori"
        kw_label = ", ".join(sub.get("keywords") or [])
        if kw_label:
            pref_label += f" | Keyword: {kw_label}"
        subject = f"[Berita Kini] {len(matched)} Berita Baru Sesuai Topik Anda"
        plain = f"Halo {sub['name']},\nPreferensi Anda: {pref_label}\n\n" + "\n".join(lines)

        items_html = []
        for a in matched[:10]:
            safe_title = html_lib.escape(str(a.get("title", "")))
            safe_cat = html_lib.escape(str(a.get("category_name", a.get("category", ""))))
            raw_link = str(a.get("link", ""))
            if is_valid_http_url(raw_link):
                title_html = f"<a href='{html_lib.escape(raw_link, quote=True)}' rel='noopener noreferrer'>{safe_title}</a>"
            else:
                title_html = safe_title
            items_html.append(f"<li><strong>[{safe_cat}]</strong> {title_html}</li>")

        html = (
            f"<div style='font-family:Inter,Arial,sans-serif;color:#0f172a'>"
            f"<h2 style='color:#1565c0'>Berita Kini — Rekomendasi Topik Anda</h2>"
            f"<p>Halo <strong>{html_lib.escape(str(sub['name']))}</strong>, ada "
            f"<strong>{len(matched)}</strong> berita baru ({html_lib.escape(pref_label)}):</p>"
            f"<ul>{''.join(items_html)}</ul></div>"
        )
        res = dispatch_notification(
            subject=subject,
            plain_message=plain,
            html_body=html,
            trigger_event="personalized_alert",
            extra_email=sub["email"],
            extra_unsubscribe_token=sub.get("unsubscribe_token", ""),
            skip_subscribers=True,
            db_path=db_path,
        )
        sent_results.extend(res)
    return sent_results


def check_and_notify_keyword_alerts(
    new_articles: list[dict[str, Any]],
    db_path: Path = DB_PATH,
) -> dict[str, Any]:
    """Mencocokkan berita baru terhadap aturan keyword di SQLite dan mengirim alert."""
    rules = get_alert_rules(active_only=True, db_path=db_path)
    if not rules or not new_articles:
        return {"matched_count": 0, "matches": [], "notifications": []}

    matches: list[dict[str, Any]] = []
    for art in new_articles:
        haystack = f"{art.get('title', '')} {art.get('content_snippet', '')}".lower()
        # Word-boundary regex agar keyword pendek seperti "AI" tidak salah cocok dengan "naik"/"baik"
        hit_keywords = [
            r["keyword"]
            for r in rules
            if re.search(rf"\b{re.escape(r['keyword'].lower())}\b", haystack)
        ]
        if hit_keywords:
            matches.append(
                {
                    "title": art["title"],
                    "link": art["link"],
                    "category": art.get("category_name", ""),
                    "keywords": hit_keywords,
                }
            )

    if not matches:
        return {"matched_count": 0, "matches": [], "notifications": []}

    lines = [f"- [{', '.join(m['keywords'])}] {m['title']} ({m['category']})\n  {m['link']}" for m in matches[:10]]
    subject = f"[Berita Kini Alert] {len(matches)} Berita Prioritas Baru Ditemukan"
    plain = "Ditemukan berita yang cocok dengan kata kunci pantauan Anda:\n\n" + "\n".join(lines)
    html_items_parts = []
    for m in matches[:15]:
        safe_title = html_lib.escape(str(m.get("title", "")))
        safe_cat = html_lib.escape(str(m.get("category", "")))
        safe_kws = html_lib.escape(", ".join(str(k) for k in m.get("keywords", [])))
        raw_link = str(m.get("link", ""))
        if is_valid_http_url(raw_link):
            safe_link = html_lib.escape(raw_link, quote=True)
            title_html = f"<a href='{safe_link}' rel='noopener noreferrer'>{safe_title}</a>"
        else:
            title_html = safe_title
        html_items_parts.append(f"<li><strong>[{safe_kws}]</strong> {title_html} <small>({safe_cat})</small></li>")
    html_items = "".join(html_items_parts)
    html = (
        f"<div style='font-family:Inter,Arial,sans-serif;color:#0f172a'>"
        f"<h2 style='color:#1565c0'>Berita Kini — Alert Kata Kunci</h2>"
        f"<p>Ditemukan <strong>{len(matches)}</strong> berita baru sesuai aturan pantauan:</p>"
        f"<ul>{html_items}</ul></div>"
    )
    notif_results = dispatch_notification(
        subject=subject,
        plain_message=plain,
        html_body=html,
        trigger_event="keyword_alert",
        attach_excel=False,
        skip_subscribers=True,
        db_path=db_path,
    )
    sub_results = send_personalized_subscriber_alerts(new_articles, db_path=db_path)
    return {
        "matched_count": len(matches),
        "matches": matches[:15],
        "notifications": [*notif_results, *sub_results],
    }


def read_notification_log_tail(max_lines: int = 80) -> str:
    """Membaca baris terbaru output/notification_log.txt secara hemat memori."""
    if not NOTIFICATION_LOG_PATH.exists():
        return ""
    file_size = NOTIFICATION_LOG_PATH.stat().st_size
    read_size = min(file_size, 65536)
    with NOTIFICATION_LOG_PATH.open("rb") as f:
        f.seek(max(0, file_size - read_size))
        chunk = f.read().decode("utf-8", errors="replace")
    lines = chunk.splitlines()
    return "\n".join(lines[-max_lines:])
