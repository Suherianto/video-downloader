"""
Video Downloader - Facebook, YouTube, Instagram, TikTok, X/Twitter, dan 1000+ situs lain.
Backend: Flask + yt-dlp + ffmpeg.
"""
from __future__ import annotations

import os
import re
import platform
import shutil
import subprocess
import sys
import threading
import uuid
from pathlib import Path

from flask import Flask, jsonify, render_template, request, send_file, abort
import yt_dlp

BASE_DIR = Path(__file__).resolve().parent
DOWNLOAD_DIR = Path(os.environ.get("DOWNLOAD_DIR", BASE_DIR / "downloads"))
DOWNLOAD_DIR.mkdir(parents=True, exist_ok=True)


APP_VERSION = "1.2"
FFMPEG_NOTE = ""  # penjelasan kenapa ffmpeg tidak ditemukan (ditampilkan di web)


def _try_imageio():
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()


def find_ffmpeg():
    """Cari ffmpeg di beberapa tempat. Urutan:
    1. file ffmpeg(.exe) di folder aplikasi / folder ffmpeg/bin
    2. PATH sistem
    3. lokasi umum Windows (winget, choco, scoop, C:\\ffmpeg)
    4. paket pip imageio-ffmpeg (dipasang otomatis bila belum ada)
    """
    global FFMPEG_NOTE
    exe = "ffmpeg.exe" if os.name == "nt" else "ffmpeg"
    candidates = [BASE_DIR / exe, BASE_DIR / "ffmpeg" / "bin" / exe, BASE_DIR / "ffmpeg" / exe]
    if os.name == "nt":
        la = Path(os.environ.get("LOCALAPPDATA", ""))
        candidates += [la / "Microsoft" / "WinGet" / "Links" / exe,
                       Path("C:/ffmpeg/bin") / exe,
                       Path("C:/ProgramData/chocolatey/bin") / exe,
                       Path.home() / "scoop" / "shims" / exe]
        candidates += sorted((la / "Microsoft" / "WinGet" / "Packages").glob(f"*FFmpeg*/**/bin/{exe}"))
    for c in candidates:
        if c.is_file():
            return str(c)
    path = shutil.which("ffmpeg")
    if path:
        return path

    try:
        return _try_imageio()
    except ImportError:
        # Paket belum terpasang -> coba pasang otomatis ke Python yang sedang dipakai
        print("  ffmpeg belum ada, memasang paket imageio-ffmpeg ...")
        r = subprocess.run([sys.executable, "-m", "pip", "install", "imageio-ffmpeg"],
                           capture_output=True, text=True)
        if r.returncode == 0:
            try:
                return _try_imageio()
            except Exception as e:  # noqa: BLE001
                FFMPEG_NOTE = f"imageio-ffmpeg terpasang tetapi gagal dipakai: {e}"
        else:
            FFMPEG_NOTE = ("Gagal memasang imageio-ffmpeg otomatis: "
                           + (r.stderr.strip().splitlines() or ["(tanpa pesan)"])[-1])
    except Exception as e:  # noqa: BLE001
        FFMPEG_NOTE = f"imageio-ffmpeg tidak menyediakan ffmpeg untuk sistem ini ({platform.system()} {platform.machine()}): {e}"
    return None


FFMPEG_PATH = find_ffmpeg()
HAS_FFMPEG = FFMPEG_PATH is not None

app = Flask(__name__)
JOBS: dict[str, dict] = {}
JOBS_LOCK = threading.Lock()

# Pilihan kualitas yang ditawarkan ke pengguna
QUALITY_PRESETS = {
    "best":  {"label": "Terbaik (otomatis)", "height": None},
    "2160":  {"label": "4K (2160p)", "height": 2160},
    "1440":  {"label": "2K (1440p)", "height": 1440},
    "1080":  {"label": "Full HD (1080p)", "height": 1080},
    "720":   {"label": "HD (720p)", "height": 720},
    "480":   {"label": "SD (480p)", "height": 480},
    "360":   {"label": "360p", "height": 360},
    "240":   {"label": "240p (hemat kuota)", "height": 240},
    "audio": {"label": "Audio saja (MP3)", "height": None},
}

URL_RE = re.compile(r"^https?://", re.I)


def detect_platform(url: str) -> str:
    u = url.lower()
    for key, name in [
        ("youtube.com", "YouTube"), ("youtu.be", "YouTube"),
        ("facebook.com", "Facebook"), ("fb.watch", "Facebook"),
        ("instagram.com", "Instagram"), ("tiktok.com", "TikTok"),
        ("twitter.com", "X / Twitter"), ("x.com", "X / Twitter"),
        ("vimeo.com", "Vimeo"), ("dailymotion.com", "Dailymotion"),
        ("reddit.com", "Reddit"), ("twitch.tv", "Twitch"),
        ("pinterest.", "Pinterest"), ("soundcloud.com", "SoundCloud"),
    ]:
        if key in u:
            return name
    return "Lainnya"


def build_format(quality: str) -> str:
    """Bangun selector format yt-dlp sesuai kualitas yang dipilih."""
    if quality == "audio":
        return "bestaudio/best"
    height = QUALITY_PRESETS.get(quality, {}).get("height")
    if not HAS_FFMPEG:
        # Tanpa ffmpeg tidak bisa menggabungkan video+audio -> pakai format tunggal
        return f"best[height<={height}]/best" if height else "best"
    if height:
        return (f"bestvideo[height<={height}][ext=mp4]+bestaudio[ext=m4a]/"
                f"bestvideo[height<={height}]+bestaudio/"
                f"best[height<={height}]/best")
    return "bestvideo[ext=mp4]+bestaudio[ext=m4a]/bestvideo+bestaudio/best"


def base_opts() -> dict:
    opts = {"quiet": True, "no_warnings": True, "noplaylist": True,
            "socket_timeout": 30, "retries": 5}
    if FFMPEG_PATH:
        opts["ffmpeg_location"] = FFMPEG_PATH
    cookies = os.environ.get("COOKIES_FILE")  # untuk konten yang butuh login (IG/FB)
    if cookies and Path(cookies).exists():
        opts["cookiefile"] = cookies
    return opts


@app.get("/")
def index():
    return render_template("index.html", presets=QUALITY_PRESETS, has_ffmpeg=HAS_FFMPEG,
                           ffmpeg_note=FFMPEG_NOTE, os_name=platform.system(),
                           is_termux="com.termux" in sys.prefix, version=APP_VERSION)


@app.post("/api/info")
def api_info():
    url = (request.json or {}).get("url", "").strip()
    if not URL_RE.match(url):
        return jsonify(error="URL tidak valid. Harus diawali http:// atau https://"), 400
    try:
        with yt_dlp.YoutubeDL({**base_opts(), "skip_download": True}) as ydl:
            info = ydl.extract_info(url, download=False)
    except Exception as e:  # noqa: BLE001
        return jsonify(error=f"Gagal membaca video: {clean_err(e)}"), 400

    heights = sorted({f.get("height") for f in info.get("formats", [])
                      if f.get("height") and f.get("vcodec") not in (None, "none")},
                     reverse=True)
    available = ["best"] + [k for k, v in QUALITY_PRESETS.items()
                            if v["height"] and heights and v["height"] <= heights[0]
                            and any(h >= v["height"] * 0.9 for h in heights)] + ["audio"]
    if not heights:  # situs tidak memberi info resolusi -> tampilkan semua
        available = list(QUALITY_PRESETS)

    return jsonify(
        title=info.get("title"),
        thumbnail=info.get("thumbnail"),
        duration=info.get("duration"),
        uploader=info.get("uploader") or info.get("channel"),
        platform=detect_platform(url),
        heights=heights,
        qualities=[{"id": k, "label": QUALITY_PRESETS[k]["label"]} for k in available],
    )


@app.post("/api/download")
def api_download():
    data = request.json or {}
    url = data.get("url", "").strip()
    quality = data.get("quality", "best")
    if not URL_RE.match(url):
        return jsonify(error="URL tidak valid"), 400
    if quality not in QUALITY_PRESETS:
        return jsonify(error="Kualitas tidak dikenal"), 400

    job_id = uuid.uuid4().hex[:12]
    with JOBS_LOCK:
        JOBS[job_id] = {"status": "queued", "progress": 0.0, "speed": "", "eta": "",
                        "file": None, "error": None, "filename": None}
    threading.Thread(target=run_download, args=(job_id, url, quality), daemon=True).start()
    return jsonify(job_id=job_id)


def run_download(job_id: str, url: str, quality: str):
    job = JOBS[job_id]
    job_dir = DOWNLOAD_DIR / job_id
    job_dir.mkdir(parents=True, exist_ok=True)

    def hook(d):
        if d["status"] == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
            done = d.get("downloaded_bytes", 0)
            job.update(status="downloading",
                       progress=round(done / total * 100, 1) if total else job["progress"],
                       speed=(d.get("_speed_str") or "").strip(),
                       eta=(d.get("_eta_str") or "").strip())
        elif d["status"] == "finished":
            job.update(status="processing", progress=100.0)

    opts = {**base_opts(),
            "format": build_format(quality),
            "outtmpl": str(job_dir / "%(title).150B [%(id)s].%(ext)s"),
            "restrictfilenames": False,
            "windowsfilenames": True,
            "progress_hooks": [hook]}
    if quality == "audio" and HAS_FFMPEG:
        opts["postprocessors"] = [{"key": "FFmpegExtractAudio",
                                   "preferredcodec": "mp3", "preferredquality": "192"}]
    elif HAS_FFMPEG:
        opts["merge_output_format"] = "mp4"

    try:
        job["status"] = "starting"
        with yt_dlp.YoutubeDL(opts) as ydl:
            ydl.download([url])
        files = [p for p in job_dir.iterdir() if p.is_file() and not p.name.endswith(".part")]
        if not files:
            raise RuntimeError("File hasil unduhan tidak ditemukan")
        f = max(files, key=lambda p: p.stat().st_size)
        job.update(status="done", file=str(f), filename=f.name, progress=100.0,
                   size=f.stat().st_size)
    except Exception as e:  # noqa: BLE001
        job.update(status="error", error=clean_err(e))


def clean_err(e: Exception) -> str:
    msg = re.sub(r"\x1b\[[0-9;]*m", "", str(e))
    return msg.replace("ERROR: ", "")[:400]


@app.get("/api/progress/<job_id>")
def api_progress(job_id):
    job = JOBS.get(job_id)
    if not job:
        return jsonify(error="Job tidak ditemukan"), 404
    return jsonify({k: v for k, v in job.items() if k != "file"})


@app.get("/api/file/<job_id>")
def api_file(job_id):
    job = JOBS.get(job_id)
    if not job or job["status"] != "done":
        abort(404)
    return send_file(job["file"], as_attachment=True, download_name=job["filename"])


def cleanup_worker(max_age=3600):
    """Hapus file unduhan yang lebih tua dari 1 jam (agar disk tidak penuh)."""
    import time
    while True:
        now = time.time()
        for d in DOWNLOAD_DIR.iterdir():
            if d.is_dir() and now - d.stat().st_mtime > max_age:
                shutil.rmtree(d, ignore_errors=True)
                JOBS.pop(d.name, None)
        time.sleep(600)


if __name__ == "__main__":
    if os.environ.get("KEEP_FILES") != "1":
        threading.Thread(target=cleanup_worker, daemon=True).start()
    port = int(os.environ.get("PORT", 5000))
    print(f"\n  Video Downloader v{APP_VERSION} berjalan di  http://127.0.0.1:{port}\n"
          f"  Python : {sys.executable}\n"
          f"  ffmpeg : {FFMPEG_PATH or 'TIDAK ditemukan (kualitas terbatas)'}")
    if FFMPEG_NOTE:
        print(f"  Sebab  : {FFMPEG_NOTE}")
    print()
    app.run(host="0.0.0.0", port=port, debug=False, threaded=True)
