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
            badge="BMKG NASIONAL",
            badge_color="#DC2626",
            title="Peringatan Dini Cuaca Ekstrem Jabodetabek",
            body_lines=[
                "BMKG memprakirakan hujan lebat disertai petir dan angin kencang",
                "di wilayah Jakarta, Bekasi, Depok, dan Bogor pada sore hingga malam.",
                "Masyarakat diimbau waspada potensi banjir lokal serta kemacetan.",
                "BPBD telah menyiagakan posko darurat di sejumlah titik rawan.",
            ],
            stats=[("CURAH HUJAN", "85 mm/hari"), ("KEC. ANGIN", "45 km/jam"), ("STATUS", "SIAGA")],
            footer="Sumber Simulasi Demo: BMKG & Berita Kini | Sample 01 (Infografis Peringatan)",
            accent="#DC2626",
        ),
        dict(
            filename="sample_02.png",
            badge="EKONOMI DIGITAL",
            badge_color="#065F46",
            title="Inflasi Indonesia Terkendali di Tahun 2026",
            body_lines=[
                "Bank Indonesia mencatat laju inflasi tahunan tetap stabil dalam",
                "sasaran target berkat pasokan pangan nasional yang membaik.",
                "Pertumbuhan ekonomi digital dan ekspor produk manufaktur turut",
                "menopang penguatan rupiah terhadap dolar Amerika Serikat.",
            ],
            stats=[("INFLASI YoY", "2,45%"), ("SUKU BUNGA", "5,75%"), ("KURS USD", "Rp15.420")],
            footer="Sumber Simulasi Demo: Berita Ekonomi | Sample 02 (Statistik & Angka)",
            accent="#065F46",
        ),
        dict(
            filename="sample_03.png",
            badge="TEKNOLOGI & AI",
            badge_color="#0F766E",
            title="Adopsi Kecerdasan Buatan di Kampus Indonesia",
            body_lines=[
                "Mahasiswa Teknik Informatika semakin aktif memanfaatkan teknologi",
                "OCR, Vision-Language Model, dan otomasi Python untuk riset data.",
                "Integrasi Google Sheets, Excel OpenPyXL, serta SQLite mempercepat",
                "pengolahan informasi berita publik secara akurat dan terstruktur.",
            ],
            stats=[("AKURASI VLM", "98,4%"), ("PROYEK AKTIF", "142 Tim"), ("EFISIENSI", "+64%")],
            footer="Sumber Simulasi Demo: Berita Teknologi | Sample 03 (Infografis AI)",
            accent="#0F766E",
        ),
        dict(
            filename="sample_04.png",
            badge="OLAHRAGA",
            badge_color="#16A34A",
            title="Timnas Indonesia Fokus Persiapan Turnamen Asia",
            body_lines=[
                "Skuad Garuda menjalani pemusatan latihan intensif di Jakarta",
                "dengan penekanan pada strategi transisi cepat dan penyelesaian akhir.",
                "Pelatih mengapresiasi semangat pemain muda yang tampil konsisten",
                "dalam laga uji coba internasional pekan ini di Stadion GBK.",
            ],
            stats=[("SKOR UJI COBA", "3 - 1"), ("PENGUASAAN", "58%"), ("PENONTON", "62.500")],
            footer="Sumber Simulasi Demo: Berita Olahraga | Sample 04 (Ringkasan Pertandingan)",
            accent="#16A34A",
        ),
        dict(
            filename="sample_05.png",
            badge="KESEHATAN",
            badge_color="#0891B2",
            title="Tips Menjaga Imunitas di Musim Pancaroba",
            body_lines=[
                "Kementerian Kesehatan menyarankan masyarakat menjaga kualitas tidur,",
                "memperbanyak konsumsi air putih, sayur, dan buah bervitamin C.",
                "Olahraga ringan minimal 30 menit per hari terbukti menurunkan risiko",
                "infeksi saluran pernapasan dan kelelahan selama perubahan cuaca.",
            ],
            stats=[("AIR MINUM", "2 Liter"), ("DURASI TIDUR", "7-8 Jam"), ("OLAHRAGA", "30 mnt/hr")],
            footer="Sumber Simulasi Demo: Berita Kesehatan | Sample 05 (Edukasi Publik)",
            accent="#0891B2",
        ),
    ]
    for cfg in samples:
        p = _render_card(**cfg)
        print(f"Generated: {p}")


if __name__ == "__main__":
    main()
