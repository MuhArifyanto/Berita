"""Modul pengolahan & laporan Excel otomatis menggunakan OpenPyXL (Chapter 14).

Menghasilkan file output/laporan.xlsx lengkap dengan:
- Sheet Ringkasan (KPI, formula COUNTIF/COUNTA/AVERAGE, grafik kategori & sentimen)
- Sheet Data Berita (header bergaya, filter, hyperlink sumber, conditional formatting)
- Sheet Hasil OCR & VLM (rekaman ekstraksi hibrida Tesseract + Gemini Vision)
- Sheet Log Notifikasi (riwayat alert otomatis)

Juga menyediakan fungsi membaca/mengolah file Excel yang sudah ada.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any

from openpyxl import Workbook, load_workbook
from openpyxl.chart import BarChart, PieChart, Reference
from openpyxl.formatting.rule import CellIsRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from modules.config import DB_PATH, EXCEL_REPORT_PATH, ensure_directories
from modules.database import get_analytics, get_articles, get_notification_logs, get_ocr_results
from modules.security import atomic_replace_path, sanitize_spreadsheet_cell

HEADER_FILL = PatternFill(start_color="1565C0", end_color="1565C0", fill_type="solid")
SUBHEADER_FILL = PatternFill(start_color="E3F2FD", end_color="E3F2FD", fill_type="solid")
ZEBRA_FILL = PatternFill(start_color="F8FAFC", end_color="F8FAFC", fill_type="solid")
POS_FILL = PatternFill(start_color="DCFCE7", end_color="DCFCE7", fill_type="solid")
NEG_FILL = PatternFill(start_color="FEE2E2", end_color="FEE2E2", fill_type="solid")
NEU_FILL = PatternFill(start_color="E2E8F0", end_color="E2E8F0", fill_type="solid")

HEADER_FONT = Font(color="FFFFFF", bold=True, size=11, name="Calibri")
TITLE_FONT = Font(color="0F172A", bold=True, size=15, name="Calibri")
SECTION_FONT = Font(color="1565C0", bold=True, size=11, name="Calibri")
LINK_FONT = Font(color="1D4ED8", underline="single", size=10, name="Calibri")

THIN_BORDER = Border(
    left=Side(style="thin", color="CBD5E1"),
    right=Side(style="thin", color="CBD5E1"),
    top=Side(style="thin", color="CBD5E1"),
    bottom=Side(style="thin", color="CBD5E1"),
)


def _auto_fit_columns(ws, max_width: int = 48, min_width: int = 12) -> None:
    for col_idx in range(1, ws.max_column + 1):
        letter = get_column_letter(col_idx)
        max_len = 0
        for row in ws.iter_rows(min_col=col_idx, max_col=col_idx, values_only=True):
            val = row[0]
            if val is not None and not str(val).startswith("="):
                max_len = max(max_len, len(str(val)))
        ws.column_dimensions[letter].width = max(min_width, min(max_width, max_len + 3))


def _style_header_row(ws, row_idx: int, num_cols: int) -> None:
    for col in range(1, num_cols + 1):
        cell = ws.cell(row=row_idx, column=col)
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = THIN_BORDER
    ws.row_dimensions[row_idx].height = 24


def generate_excel_report(
    output_path: Path = EXCEL_REPORT_PATH,
    db_path: Path = DB_PATH,
) -> dict[str, Any]:
    """Membaca data SQLite dan menghasilkan laporan Excel terformat + formula + grafik."""
    ensure_directories()
    articles, total_articles = get_articles(limit=10000, db_path=db_path)
    analytics = get_analytics(db_path=db_path)
    ocr_rows = get_ocr_results(limit=200, db_path=db_path)
    notif_rows = get_notification_logs(limit=200, db_path=db_path)

    wb = Workbook()

    # =========================================================
    # SHEET 1: Data Berita (dibuat lebih dulu agar direferensi rumus)
    # =========================================================
    ws_data = wb.active
    ws_data.title = "Data Berita"
    headers = [
        "ID",
        "Judul Berita",
        "Kategori",
        "Sumber",
        "Tanggal",
        "Sentimen",
        "Skor Sentimen",
        "Waktu Baca (mnt)",
        "Views",
        "Bookmark",
        "Kata Kunci",
        "Tautan Sumber",
    ]
    ws_data.append(headers)
    _style_header_row(ws_data, 1, len(headers))

    for row_idx, art in enumerate(articles, start=2):
        values = [
            sanitize_spreadsheet_cell(art["id"]),
            sanitize_spreadsheet_cell(art["title"]),
            sanitize_spreadsheet_cell(art["category"]),
            sanitize_spreadsheet_cell(art["sourceName"]),
            sanitize_spreadsheet_cell(art["date"]),
            sanitize_spreadsheet_cell(art["sentiment"]),
            art["sentimentScore"],
            art["readTime"],
            art["viewCount"],
            "Ya" if art["isBookmarked"] else "Tidak",
            sanitize_spreadsheet_cell(", ".join(art.get("keywords", []))),
            sanitize_spreadsheet_cell(art["link"]),
        ]
        ws_data.append(values)
        for col_idx in range(1, len(headers) + 1):
            c = ws_data.cell(row=row_idx, column=col_idx)
            c.border = THIN_BORDER
            c.alignment = Alignment(vertical="center", wrap_text=(col_idx in (2, 11)))
            if row_idx % 2 == 1:
                c.fill = ZEBRA_FILL
        link_cell = ws_data.cell(row=row_idx, column=12)
        if art["link"].startswith(("http://", "https://")):
            link_cell.hyperlink = art["link"]
            link_cell.font = LINK_FONT

    last_data_row = max(2, len(articles) + 1)
    ws_data.freeze_panes = "A2"
    ws_data.auto_filter.ref = f"A1:L{last_data_row}"

    # Conditional formatting pada kolom Sentimen (F)
    sent_range = f"F2:F{last_data_row}"
    ws_data.conditional_formatting.add(sent_range, CellIsRule(operator="equal", formula=['"Positif"'], fill=POS_FILL))
    ws_data.conditional_formatting.add(sent_range, CellIsRule(operator="equal", formula=['"Negatif"'], fill=NEG_FILL))
    ws_data.conditional_formatting.add(sent_range, CellIsRule(operator="equal", formula=['"Netral"'], fill=NEU_FILL))

    _auto_fit_columns(ws_data)
    ws_data.column_dimensions["B"].width = 48
    ws_data.column_dimensions["L"].width = 36

    # =========================================================
    # SHEET 2: Ringkasan (KPI, Formula Dinamis & Grafik)
    # =========================================================
    ws_sum = wb.create_sheet(title="Ringkasan", index=0)
    ws_sum["A1"] = "LAPORAN OTOMATIS BERITA KINI — UAS AUTOMATION SYSTEMS"
    ws_sum["A1"].font = TITLE_FONT
    ws_sum.merge_cells("A1:F1")
    ws_sum["A2"] = f"Dibuat otomatis pada: {datetime.now().strftime('%d-%m-%Y %H:%M:%S')} | Sumber data: SQLite (database/project.db)"
    ws_sum["A2"].font = Font(color="64748B", italic=True, size=10)
    ws_sum.merge_cells("A2:F2")

    ws_sum["A4"] = "METRIK UTAMA (RUMUS EXCEL DINAMIS)"
    ws_sum["A4"].font = SECTION_FONT
    kpi_rows = [
        ("Total Artikel", f"=COUNTA('Data Berita'!A2:A{last_data_row})" if articles else 0),
        ("Total Sumber Media", analytics["totals"]["sources"]),
        ("Total Kategori Aktif", analytics["totals"]["categories"]),
        ("Rata-rata Waktu Baca (mnt)", f"=IFERROR(AVERAGE('Data Berita'!H2:H{last_data_row}),0)" if articles else 0),
        ("Total Views Artikel", f"=SUM('Data Berita'!I2:I{last_data_row})" if articles else 0),
        ("Total Komentar Tersimpan", analytics["totals"]["comments"]),
        ("Total Hasil OCR & VLM", analytics["totals"]["ocr_results"]),
        ("Total Log Notifikasi", analytics["totals"]["notifications"]),
    ]
    ws_sum.cell(row=5, column=1, value="Indikator")
    ws_sum.cell(row=5, column=2, value="Nilai")
    _style_header_row(ws_sum, 5, 2)
    for i, (label, formula) in enumerate(kpi_rows, start=6):
        c_lbl = ws_sum.cell(row=i, column=1, value=label)
        c_val = ws_sum.cell(row=i, column=2, value=formula)
        c_lbl.fill = SUBHEADER_FILL
        c_lbl.font = Font(bold=True, size=10)
        c_lbl.border = THIN_BORDER
        c_val.border = THIN_BORDER
        c_val.alignment = Alignment(horizontal="center")
        if "Rata-rata" in label:
            c_val.number_format = "0.0"

    # Tabel Distribusi Kategori dengan rumus COUNTIF
    cat_start_row = 16
    ws_sum.cell(row=cat_start_row - 1, column=1, value="DISTRIBUSI BERITA PER KATEGORI").font = SECTION_FONT
    ws_sum.cell(row=cat_start_row, column=1, value="Kategori")
    ws_sum.cell(row=cat_start_row, column=2, value="Jumlah")
    _style_header_row(ws_sum, cat_start_row, 2)
    cats = analytics["by_category"] or [{"name": "Nasional", "count": 0}]
    for i, cat in enumerate(cats, start=cat_start_row + 1):
        c1 = ws_sum.cell(row=i, column=1, value=sanitize_spreadsheet_cell(cat["name"]))
        c2 = ws_sum.cell(
            row=i,
            column=2,
            value=f"=COUNTIF('Data Berita'!$C$2:$C${last_data_row}, A{i})" if articles else 0,
        )
        c1.border = THIN_BORDER
        c2.border = THIN_BORDER
        c2.alignment = Alignment(horizontal="center")
    cat_end_row = cat_start_row + len(cats)

    # Tabel Distribusi Sentimen dengan rumus COUNTIF
    ws_sum.cell(row=4, column=4, value="DISTRIBUSI SENTIMEN").font = SECTION_FONT
    ws_sum.cell(row=5, column=4, value="Sentimen")
    ws_sum.cell(row=5, column=5, value="Jumlah")
    for col in (4, 5):
        cell = ws_sum.cell(row=5, column=col)
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
        cell.alignment = Alignment(horizontal="center")
        cell.border = THIN_BORDER
    for idx, label in enumerate(("Positif", "Netral", "Negatif"), start=6):
        c1 = ws_sum.cell(row=idx, column=4, value=label)
        c2 = ws_sum.cell(
            row=idx,
            column=5,
            value=f"=COUNTIF('Data Berita'!$F$2:$F${last_data_row}, D{idx})" if articles else 0,
        )
        c1.border = THIN_BORDER
        c2.border = THIN_BORDER
        c2.alignment = Alignment(horizontal="center")

    # Grafik Batang: Kategori
    bar_chart = BarChart()
    bar_chart.type = "col"
    bar_chart.style = 10
    bar_chart.title = "Jumlah Berita per Kategori"
    bar_chart.y_axis.title = "Jumlah"
    bar_data = Reference(ws_sum, min_col=2, min_row=cat_start_row, max_row=cat_end_row)
    bar_cats = Reference(ws_sum, min_col=1, min_row=cat_start_row + 1, max_row=cat_end_row)
    bar_chart.add_data(bar_data, titles_from_data=True)
    bar_chart.set_categories(bar_cats)
    bar_chart.legend = None
    bar_chart.width = 16
    bar_chart.height = 9
    ws_sum.add_chart(bar_chart, "D15")

    # Grafik Pie: Sentimen
    pie_chart = PieChart()
    pie_chart.title = "Proporsi Sentimen Berita"
    pie_data = Reference(ws_sum, min_col=5, min_row=5, max_row=8)
    pie_cats = Reference(ws_sum, min_col=4, min_row=6, max_row=8)
    pie_chart.add_data(pie_data, titles_from_data=True)
    pie_chart.set_categories(pie_cats)
    pie_chart.width = 11
    pie_chart.height = 6.5
    ws_sum.add_chart(pie_chart, "G4")

    _auto_fit_columns(ws_sum, max_width=34, min_width=14)
    ws_sum.column_dimensions["C"].width = 4

    # =========================================================
    # SHEET 3: Hasil OCR & VLM
    # =========================================================
    ws_ocr = wb.create_sheet(title="Hasil OCR & VLM")
    ocr_headers = [
        "ID",
        "Nama File",
        "Mode",
        "Confidence OCR (%)",
        "Jumlah Kata OCR",
        "Headline (AI)",
        "Kategori",
        "Sentimen",
        "Teks OCR Lokal",
        "Teks Gemini VLM",
        "Ringkasan AI",
        "Model",
        "Waktu",
    ]
    ws_ocr.append(ocr_headers)
    _style_header_row(ws_ocr, 1, len(ocr_headers))
    for r_idx, row in enumerate(ocr_rows, start=2):
        ws_ocr.append([
            row.get("id"),
            sanitize_spreadsheet_cell(row.get("filename")),
            sanitize_spreadsheet_cell(row.get("mode")),
            round(float(row.get("ocr_confidence", 0.0)), 1),
            row.get("ocr_word_count", 0),
            sanitize_spreadsheet_cell(row.get("headline", "")),
            sanitize_spreadsheet_cell(row.get("category", "")),
            sanitize_spreadsheet_cell(row.get("sentiment", "")),
            sanitize_spreadsheet_cell((row.get("ocr_text") or "")[:1000]),
            sanitize_spreadsheet_cell((row.get("vlm_text") or "")[:1000]),
            sanitize_spreadsheet_cell(row.get("summary", "")),
            sanitize_spreadsheet_cell(row.get("model_used", "")),
            sanitize_spreadsheet_cell(row.get("created_at", "")),
        ])
        for c_idx in range(1, len(ocr_headers) + 1):
            cell = ws_ocr.cell(row=r_idx, column=c_idx)
            cell.border = THIN_BORDER
            cell.alignment = Alignment(vertical="top", wrap_text=(c_idx in (6, 9, 10, 11)))
    ws_ocr.freeze_panes = "A2"
    _auto_fit_columns(ws_ocr, max_width=42, min_width=12)

    # =========================================================
    # SHEET 4: Log Notifikasi
    # =========================================================
    ws_notif = wb.create_sheet(title="Log Notifikasi")
    notif_headers = ["ID", "Channel", "Penerima", "Subjek", "Pesan", "Status", "Trigger", "Waktu"]
    ws_notif.append(notif_headers)
    _style_header_row(ws_notif, 1, len(notif_headers))
    for r_idx, n in enumerate(notif_rows, start=2):
        ws_notif.append([
            n.get("id"),
            sanitize_spreadsheet_cell(n.get("channel")),
            sanitize_spreadsheet_cell(n.get("recipient")),
            sanitize_spreadsheet_cell(n.get("subject")),
            sanitize_spreadsheet_cell((n.get("message") or "")[:500]),
            sanitize_spreadsheet_cell(n.get("status")),
            sanitize_spreadsheet_cell(n.get("trigger_event")),
            sanitize_spreadsheet_cell(n.get("created_at")),
        ])
        for c_idx in range(1, len(notif_headers) + 1):
            c = ws_notif.cell(row=r_idx, column=c_idx)
            c.border = THIN_BORDER
            c.alignment = Alignment(vertical="top", wrap_text=(c_idx in (4, 5)))
    ws_notif.freeze_panes = "A2"
    _auto_fit_columns(ws_notif, max_width=45, min_width=12)

    tmp_xlsx = output_path.with_suffix(".xlsx.tmp")
    wb.save(tmp_xlsx)
    atomic_replace_path(tmp_xlsx, output_path)

    return {
        "output_path": str(output_path),
        "filename": output_path.name,
        "file_size": output_path.stat().st_size,
        "total_articles": total_articles,
        "total_ocr": len(ocr_rows),
        "total_notifications": len(notif_rows),
        "sheets": wb.sheetnames,
    }


def read_excel_summary(path: Path = EXCEL_REPORT_PATH) -> dict[str, Any]:
    """Membaca & mengolah kembali file Excel menggunakan OpenPyXL (memenuhi 'membaca Excel')."""
    if not path.exists():
        return {"exists": False, "path": str(path), "sheets": [], "sample_rows": []}

    wb = load_workbook(path, data_only=False)
    sheet_info = []
    for name in wb.sheetnames:
        ws = wb[name]
        sheet_info.append({"name": name, "rows": ws.max_row, "cols": ws.max_column})

    sample_rows: list[dict[str, Any]] = []
    if "Data Berita" in wb.sheetnames:
        ws = wb["Data Berita"]
        headers = [ws.cell(row=1, column=c).value for c in range(1, ws.max_column + 1)]
        for r in range(2, min(ws.max_row + 1, 12)):
            row_dict = {str(headers[c - 1]): ws.cell(row=r, column=c).value for c in range(1, ws.max_column + 1)}
            sample_rows.append(row_dict)

    return {
        "exists": True,
        "path": str(path),
        "file_size": path.stat().st_size,
        "sheets": sheet_info,
        "sample_rows": sample_rows,
    }
