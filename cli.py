"""Versi command-line.  Contoh:
    python cli.py "https://youtu.be/xxxx" -q 720
    python cli.py "https://www.tiktok.com/@user/video/123" -q best -o D:/Video
    python cli.py "https://..." -q audio
"""
import argparse
import yt_dlp
from app import build_format, base_opts, QUALITY_PRESETS, HAS_FFMPEG

p = argparse.ArgumentParser(description="Download video dari YouTube, FB, IG, TikTok, dll.")
p.add_argument("url", nargs="+", help="Satu atau lebih URL video")
p.add_argument("-q", "--quality", default="best", choices=list(QUALITY_PRESETS),
               help="Kualitas: " + ", ".join(QUALITY_PRESETS))
p.add_argument("-o", "--output", default="downloads", help="Folder tujuan (default: downloads)")
p.add_argument("--playlist", action="store_true", help="Unduh seluruh playlist")
a = p.parse_args()

opts = {**base_opts(), "quiet": False, "noprogress": False, "noplaylist": not a.playlist,
        "format": build_format(a.quality),
        "outtmpl": f"{a.output}/%(title).150B [%(id)s].%(ext)s", "windowsfilenames": True}
if a.quality == "audio" and HAS_FFMPEG:
    opts["postprocessors"] = [{"key": "FFmpegExtractAudio", "preferredcodec": "mp3", "preferredquality": "192"}]
elif HAS_FFMPEG:
    opts["merge_output_format"] = "mp4"

with yt_dlp.YoutubeDL(opts) as ydl:
    ydl.download(a.url)
