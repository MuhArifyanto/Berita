"""Membuat 5 gambar contoh berita/infografis Indonesia di folder images/ untuk pengujian OCR & VLM."""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

BASE_DIR = Path(__file__).resolve().parent.parent
IMAGES_DIR = BASE_DIR / "images"


def _load_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = [
        r"C:\Windows\Fonts\arialbd.ttf" if bold else r"C:\Windows\Fonts\arial.ttf",
        r"C:\Windows\Fonts\segoeuib.ttf" if bold else r"C:\Windows\Fonts\segoeui.ttf",
        r"C:\Windows\Fonts\calibrib.ttf" if bold else r"C:\Windows\Fonts\calibri.ttf",
    ]
    for path in candidates:
        if Path(path).exists():
            return ImageFont.truetype(path, size=size)
    return ImageFont.load_default()


def _render_card(
    filename: str,
    badge: str,
    badge_color: str,
    title: str,
    body_lines: list[str],
    stats: list[tuple[str, str]],
    footer: str,
    bg_color: str = "#FFFFFF",
    accent: str = "#1565C0",
) -> Path:
    IMAGES_DIR.mkdir(parents=True, exist_ok=True)
    w, h = 1100, 660
    img = Image.new("RGB", (w, h), bg_color)
    draw = ImageDraw.Draw(img)

    # Header bar
    draw.rectangle([0, 0, w, 12], fill=accent)
    draw.rounded_rectangle([54, 48, 290, 92], radius=8, fill=badge_color)
    draw.text((74, 58), badge, fill="#FFFFFF", font=_load_font(22, bold=True))

    # Title
    draw.text((54, 120), title, fill="#0F172A", font=_load_font(38, bold=True))
    draw.line([54, 184, w - 54, 184], fill="#CBD5E1", width=2)

    # Body text
    y = 212
    body_font = _load_font(25, bold=False)
    for line in body_lines:
        draw.text((54, y), line, fill="#334155", font=body_font)
        y += 42

    # Stat boxes (uji ekstraksi angka/tabel untuk perbandingan OCR vs VLM!)
    if stats:
        box_y = 435
        box_w = (w - 108 - 24 * (len(stats) - 1)) // len(stats)
        for i, (label, val) in enumerate(stats):
            x0 = 54 + i * (box_w + 24)
            draw.rounded_rectangle([x0, box_y, x0 + box_w, box_y + 125], radius=12, fill="#F1F5F9", outline="#CBD5E1", width=2)
            draw.text((x0 + 22, box_y + 20), label, fill="#64748B", font=_load_font(20, bold=False))
            draw.text((x0 + 22, box_y + 56), val, fill=accent, font=_load_font(36, bold=True))

    draw.line([54, 592, w - 54, 592], fill="#E2E8F0", width=2)
    draw.text((54, 608), footer, fill="#64748B", font=_load_font(19, bold=False))

    out_path = IMAGES_DIR / filename
    img.save(out_path, format="PNG")
    return out_path


def main() -> None:
    samples = [
        dict(
            filename="sample_01.png",
            badge="BMKG CUACA EKSTREM",
            badge_color="#DC2626",
            title="Peringatan Dini Cuaca Ekstrem & Banjir Lokal",
            body_lines=[
                "BMKG memprakirakan hujan lebat disertai petir dan angin kencang",
                "di wilayah Jakarta, Bekasi, Depok, dan Bogor pada sore hingga malam.",
                "Masyarakat diimbau waspada potensi banjir lokal serta genangan air.",
                "BPBD telah menyiagakan posko darurat di sejumlah titik rawan.",
            ],
            stats=[("CURAH HUJAN", "85 mm/hari"), ("KEC. ANGIN", "45 km/jam"), ("STATUS", "SIAGA")],
            footer="Sumber Simulasi Demo: BMKG & BPBD | Sample 01 (Infografis Peringatan Dini)",
            accent="#DC2626",
        ),
        dict(
            filename="sample_02.png",
            badge="GEMPA BUMI BMKG",
            badge_color="#B91C1C",
            title="Laporan Dampak Gempa Trenggalek Jawa Timur",
            body_lines=[
                "BMKG mencatat gempa bumi tektonik berkekuatan magnitudo 6,4",
                "yang mengguncang Trenggalek dan terasa hingga Yogyakarta serta Bali.",
                "Deformasi lempeng samudera menjadi pemicu utama getaran tersebut.",
                "BPBD melaporkan sejumlah bangunan dan fasilitas umum rusak ringan.",
            ],
            stats=[("MAGNITUDO", "M 6,4"), ("RUMAH RUSAK", "13 Unit"), ("TSUNAMI", "TIDAK")],
            footer="Sumber Simulasi Demo: BMKG & detik.com | Sample 02 (Statistik Gempa Bumi)",
            accent="#B91C1C",
        ),
        dict(
            filename="sample_03.png",
            badge="ERUPSI GUNUNG API",
            badge_color="#EA580C",
            title="Aktivitas Erupsi Gunung Semeru Lumajang",
            body_lines=[
                "Gunung Semeru tercatat mengalami erupsi berulang sejak pagi hari",
                "dengan tinggi kolom abu vulkanik mencapai 1.100 meter di atas puncak.",
                "Warga diminta menjauhi zona bahaya di sepanjang aliran lahar dingin",
                "dan menggunakan masker untuk mengantisipasi dampak abu vulkanik.",
            ],
            stats=[("ERUPSI HARI INI", "4 Kali"), ("KOLOM ABU", "1.100 m"), ("RADIUS AMAN", "5 km")],
            footer="Sumber Simulasi Demo: PVMBG & BNPB | Sample 03 (Infografis Vulkanik)",
            accent="#EA580C",
        ),
        dict(
            filename="sample_04.png",
            badge="TANAH LONGSOR",
            badge_color="#B45309",
            title="Siaga Longsor Kawasan Pegunungan & Perbukitan",
            body_lines=[
                "Curah hujan tinggi memicu tanah longsor yang menutup akses jalan",
                "penghubung antarwilayah serta membahayakan area permukiman lereng.",
                "Tim gabungan BPBD, TNI, dan Polri mengerahkan alat berat evakuasi",
                "dan mengimbau warga segera melapor bila muncul retakan tanah baru.",
            ],
            stats=[("TITIK RAWAN", "18 Lokasi"), ("JALUR TUTUP", "2 Ruas"), ("POSKO AKTIF", "6 Pos")],
            footer="Sumber Simulasi Demo: BPBD & BNPB | Sample 04 (Ringkasan Evakuasi Longsor)",
            accent="#B45309",
        ),
        dict(
            filename="sample_05.png",
            badge="KARHUTLA & BANJIR",
            badge_color="#0F766E",
            title="Panduan Mitigasi Bencana Alam BNPB 2026",
            body_lines=[
                "BNPB mendorong kesiapsiagaan daerah menghadapi risiko banjir,",
                "angin puting beliung, kekeringan, serta kebakaran hutan dan lahan.",
                "Siapkan tas siaga bencana berisi air minum, obat, senter, dan dokumen",
                "penting serta pantau peringatan dini resmi BMKG dan BPBD setempat.",
            ],
            stats=[("HOTSPOT KARHUTLA", "24 Titik"), ("AIR BERSIH", "3 Liter"), ("EVAKUASI", "112 / BPBD")],
            footer="Sumber Simulasi Demo: BNPB | Sample 05 (Edukasi Mitigasi Bencana)",
            accent="#0F766E",
        ),
    ]
    for cfg in samples:
        p = _render_card(**cfg)
        print(f"Generated: {p}")


if __name__ == "__main__":
    main()
