"""
Membuat aplikasi satu-file (VideoDownloader.exe di Windows) yang sudah berisi
Python, yt-dlp, ffmpeg dan Deno. Pengguna cukup klik dua kali.

    pip install -r requirements.txt pyinstaller
    python build_exe.py

Hasil: dist/VideoDownloader.exe  (atau dist/VideoDownloader di macOS/Linux)
"""
import os
import shutil
import sys
from pathlib import Path

import deno
import imageio_ffmpeg
import PyInstaller.__main__

ROOT = Path(__file__).resolve().parent
BIN = ROOT / "build" / "bin"
EXE = ".exe" if os.name == "nt" else ""
SEP = ";" if os.name == "nt" else ":"

shutil.rmtree(BIN, ignore_errors=True)
BIN.mkdir(parents=True)
shutil.copy2(imageio_ffmpeg.get_ffmpeg_exe(), BIN / f"ffmpeg{EXE}")
shutil.copy2(deno.find_deno_bin(), BIN / f"deno{EXE}")
for f in BIN.iterdir():
    f.chmod(0o755)
    print(f"  dikemas: {f.name} ({f.stat().st_size / 1e6:.0f} MB)")

args = [
    str(ROOT / "app.py"),
    "--name", "VideoDownloader",
    "--onefile",
    "--console",                       # jendela status; tutup jendela = keluar
    "--noconfirm", "--clean",
    "--add-data", f"{ROOT / 'templates'}{SEP}templates",
    "--add-binary", f"{BIN}{SEP}bin",
    "--collect-all", "yt_dlp_ejs",     # skrip JavaScript pemecah tantangan YouTube
    "--exclude-module", "imageio_ffmpeg",  # ffmpeg sudah ada di bin/, jangan dobel
    "--exclude-module", "deno",
    "--distpath", str(ROOT / "dist"),
    "--workpath", str(ROOT / "build" / "work"),
    "--specpath", str(ROOT / "build"),
]
icon = ROOT / "icon.ico"
if icon.exists():
    args += ["--icon", str(icon)]

PyInstaller.__main__.run(args)
out = ROOT / "dist" / f"VideoDownloader{EXE}"
print(f"\n  Selesai: {out}  ({out.stat().st_size / 1e6:.0f} MB)")
sys.exit(0)
