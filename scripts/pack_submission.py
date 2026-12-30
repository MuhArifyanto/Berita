"""Buat arsip ZIP pengumpulan UAS yang bersih (bebas kredensial, node_modules, cache, dan file editor opsional)."""
from __future__ import annotations

import argparse
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from modules.security import is_forbidden_secret_file

# Folder yang selalu dikecualikan dari ZIP pengumpulan
EXCLUDED_DIRS = {
    ".git",
    "node_modules",
    "dist",
    ".angular",
    "__pycache__",
    ".pytest_cache",
    "uploads",
    ".cursor",
    ".vscode",
    "history",  # di dalam backup/history/
}

# File root/opsional yang selalu dikecualikan
EXCLUDED_FILES = {
    ".editorconfig",
    ".prettierrc",
    "Thumbs.db",
    ".DS_Store",
}

TEXT_EXTENSIONS = {
    ".py", ".ts", ".js", ".mjs", ".html", ".css", ".json", ".toml",
    ".md", ".txt", ".csv", ".ps1", ".example", ".yml", ".yaml",
}


def _load_env_secret_values(env_path: Path) -> dict[str, str]:
    """Membaca nilai rahasia dari .env hanya di memori untuk pemindaian kebocoran (tidak pernah dicetak)."""
    secrets: dict[str, str] = {}
    if not env_path.exists():
        return secrets
    sensitive_keys = {
        "GEMINI_API_KEY",
        "SMTP_PASSWORD",
        "ADMIN_API_KEY",
        "TELEGRAM_BOT_TOKEN",
    }
    for raw in env_path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip().strip('"').strip("'")
        if key in sensitive_keys and len(val) >= 6:
            secrets[key] = val
    return secrets


def _should_include(path: Path) -> bool:
    rel = path.relative_to(ROOT)
    parts = rel.parts
    if any(part in EXCLUDED_DIRS for part in parts):
        return False
    if path.name in EXCLUDED_FILES:
        return False
    if path.name.startswith("UAS_Project_") and path.suffix.lower() == ".zip":
        return False
    if path.suffix.lower() in {".pyc", ".pyo", ".db-wal", ".db-shm", ".sqlite3-journal"}:
        return False
    if is_forbidden_secret_file(path):
        return False
    return True


def _check_missing_docs() -> list[str]:
    warnings: list[str] = []
    laporan = ROOT / "dokumentasi" / "laporan_uas.pdf"
    if not laporan.exists():
        warnings.append("dokumentasi/laporan_uas.pdf belum ada")
    ss_dir = ROOT / "dokumentasi" / "screenshot"
    if not ss_dir.exists() or not any(p.is_file() for p in ss_dir.iterdir()):
        warnings.append("dokumentasi/screenshot/ masih kosong")
    video_file = ROOT / "dokumentasi" / "link_video_demo.txt"
    if video_file.exists():
        txt = video_file.read_text(encoding="utf-8", errors="ignore")
        if "GANTI_DENGAN_LINK_VIDEO_DEMO" in txt:
            warnings.append("dokumentasi/link_video_demo.txt masih placeholder")
    else:
        warnings.append("dokumentasi/link_video_demo.txt belum ada")
    return warnings


def pack_submission(output_zip: Path, folder_prefix: str, dry_run: bool = False) -> int:
    secrets = _load_env_secret_values(ROOT / ".env")
    files_to_pack = sorted(
        p for p in ROOT.rglob("*")
        if p.is_file() and _should_include(p)
    )

    leaks: list[str] = []
    total_bytes = 0
    for p in files_to_pack:
        total_bytes += p.stat().st_size
        if p.suffix.lower() in TEXT_EXTENSIONS or p.name.startswith("."):
            content = p.read_text(encoding="utf-8", errors="ignore")
            for key, val in secrets.items():
                if val in content:
                    leaks.append(f"{p.relative_to(ROOT)} mengandung nilai {key}")

    if leaks:
        print("[DIBATALKAN] Terdeteksi potensi kebocoran kredensial:")
        for item in leaks:
            print(f"  - {item}")
        return 1

    print(f"Total file lolos seleksi: {len(files_to_pack)} ({total_bytes / 1024:.1f} KB sebelum kompresi)")
    doc_warnings = _check_missing_docs()
    if doc_warnings:
        print("[CATATAN] Berkas UAS yang belum lengkap:")
        for w in doc_warnings:
            print(f"  - {w}")

    if dry_run:
        print("[DRY-RUN] Tidak ada file ZIP yang dibuat. Jalankan tanpa --dry-run saat dokumen siap.")
        return 0

    output_zip.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for p in files_to_pack:
            rel = p.relative_to(ROOT)
            zf.write(p, arcname=f"{folder_prefix}/{rel.as_posix()}")

    # Verifikasi ulang isi arsip ZIP
    with zipfile.ZipFile(output_zip, "r") as zf:
        bad_zip = zf.testzip()
        if bad_zip:
            print(f"[ERROR] File korup dalam ZIP: {bad_zip}")
            return 1
        forbidden_in_zip = [
            name for name in zf.namelist()
            if is_forbidden_secret_file(Path(name))
        ]
        if forbidden_in_zip:
            print(f"[ERROR] File rahasia ditemukan dalam ZIP: {forbidden_in_zip}")
            return 1

    print(f"[OK] ZIP pengumpulan dibuat: {output_zip} ({output_zip.stat().st_size / 1024:.1f} KB)")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Buat ZIP pengumpulan UAS Berita Kini yang bersih.")
    parser.add_argument(
        "--output",
        type=Path,
        default=ROOT / "UAS_Project_Kelompok_Berita_Kini.zip",
        help="Path file ZIP hasil (default: UAS_Project_Kelompok_Berita_Kini.zip)",
    )
    parser.add_argument(
        "--folder",
        type=str,
        default="UAS_Project_Kelompok_01",
        help="Nama folder root di dalam ZIP (default: UAS_Project_Kelompok_01)",
    )
    parser.add_argument("--dry-run", action="store_true", help="Hanya simulasi dan audit keamanan tanpa membuat ZIP")
    args = parser.parse_args()
    return pack_submission(args.output.resolve(), args.folder.strip() or "UAS_Project_Kelompok_01", args.dry_run)


if __name__ == "__main__":
    raise SystemExit(main())
