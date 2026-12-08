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

FROZEN = getattr(sys, "frozen", False)  # True saat berjalan sebagai VideoDownloader.exe
if FROZEN and len(sys.argv) > 1 and sys.argv[1] == "-m":
    sys.exit("Perintah ini tidak didukung oleh VideoDownloader.exe")  # cegah proses beranak tanpa henti
BASE_DIR = Path(sys.executable).resolve().parent if FROZEN else Path(__file__).resolve().parent
RES_DIR = Path(getattr(sys, "_MEIPASS", BASE_DIR))  # file bawaan (templates, bin/) di dalam .exe
BUNDLED_BIN = RES_DIR / "bin"
_default_dl = (Path(__import__("tempfile").gettempdir()) / "VideoDownloader") if FROZEN else BASE_DIR / "downloads"
DOWNLOAD_DIR = Path(os.environ.get("DOWNLOAD_DIR", _default_dl))
DOWNLOAD_DIR.mkdir(parents=True, exist_ok=True)


APP_VERSION = "1.5"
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
    candidates = [BUNDLED_BIN / exe, BASE_DIR / exe, BASE_DIR / "ffmpeg" / "bin" / exe,
                  BASE_DIR / "ffmpeg" / exe]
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
        if FROZEN:  # di dalam .exe tidak ada pip
            FFMPEG_NOTE = "ffmpeg tidak ikut terkemas di aplikasi ini"
            return None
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


def _pip_install(*pkgs) -> bool:
    if FROZEN:  # di dalam .exe, sys.executable adalah aplikasi itu sendiri -> JANGAN dijalankan
        return False
    print(f"  Memasang paket: {' '.join(pkgs)} ...")
    r = subprocess.run([sys.executable, "-m", "pip", "install", "-U", *pkgs],
                       capture_output=True, text=True)
    return r.returncode == 0


def find_js_runtime():
    """YouTube kini mewajibkan JavaScript runtime agar yt-dlp bisa membuka format video.
    Cari deno / node / bun di sistem, jika tidak ada pakai paket pip `deno` (dipasang otomatis).
    Hasil: (nama_runtime, path) atau (None, None)."""
    try:
        import yt_dlp_ejs  # noqa: F401  (skrip pemecah tantangan YouTube)
    except ImportError:
        _pip_install("yt-dlp[default]")
    exe = "deno.exe" if os.name == "nt" else "deno"
    if (BUNDLED_BIN / exe).is_file():
        return "deno", str(BUNDLED_BIN / exe)
    for name in ("deno", "node", "bun"):
        path = shutil.which(name)
        if path:
            return name, path
    for attempt in range(2):
        try:
            import deno
            path = deno.find_deno_bin()
            if path and Path(path).is_file():
                return "deno", str(path)
        except Exception:  # noqa: BLE001
            pass
        if attempt == 0 and not _pip_install("deno"):
            break
        import importlib
        importlib.invalidate_caches()
    return None, None


JS_RUNTIME, JS_RUNTIME_PATH = find_js_runtime()

app = Flask(__name__, template_folder=str(RES_DIR / "templates"))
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
    """Bangun selector format yt-dlp sesuai kualitas yang dipilih.
    Selalu diakhiri fallback longgar agar tidak gagal "Requested format is not available"."""
    if quality == "audio":
        return "bestaudio/bestaudio*/best"
    height = QUALITY_PRESETS.get(quality, {}).get("height")
    if not HAS_FFMPEG:
        # Tanpa ffmpeg tidak bisa menggabungkan video+audio -> pakai format tunggal
        return (f"best[height<={height}]/" if height else "") + "best/bestvideo*"
    if height:
        return (f"bv*[height<={height}][ext=mp4]+ba[ext=m4a]/"
                f"bv*[height<={height}]+ba/"
                f"b[height<={height}]/"
                f"bv*[height<={height}]/"
                "bv*+ba/b")
    return "bv*[ext=mp4]+ba[ext=m4a]/bv*+ba/b"


FALLBACK_FORMAT = "bv*+ba/b/bv*/ba*"


def base_opts() -> dict:
    opts = {"quiet": True, "no_warnings": True, "noprogress": True, "noplaylist": True,
            "socket_timeout": 30, "retries": 5}
    if FFMPEG_PATH:
        opts["ffmpeg_location"] = FFMPEG_PATH
    if JS_RUNTIME:
        opts["js_runtimes"] = {JS_RUNTIME: {"path": JS_RUNTIME_PATH}}
    cookies = os.environ.get("COOKIES_FILE")  # untuk konten yang butuh login (IG/FB)
    if cookies and Path(cookies).exists():
        opts["cookiefile"] = cookies
    return opts


@app.get("/")
def index():
    return render_template("index.html", presets=QUALITY_PRESETS, has_ffmpeg=HAS_FFMPEG, has_js=bool(JS_RUNTIME),
                           ffmpeg_note=FFMPEG_NOTE, os_name=platform.system(),
                           is_termux="com.termux" in sys.prefix, version=APP_VERSION)


@app.post("/api/info")
def api_info():
    url = (request.json or {}).get("url", "").strip()
    if not URL_RE.match(url):
        return jsonify(error="URL tidak valid. Harus diawali http:// atau https://"), 400
    try:
        with yt_dlp.YoutubeDL({**base_opts(), "skip_download": True,
                               "ignore_no_formats_error": True}) as ydl:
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
        # Rangkaian percobaan: kualitas pilihan -> format apa pun -> klien YouTube alternatif
        attempts = [({}, None),
                    ({"format": FALLBACK_FORMAT},
                     "Kualitas yang dipilih tidak tersedia, memakai kualitas terbaik yang ada.")]
        if "youtu" in url.lower():
            for clients in (["tv", "web_safari"], ["android_vr"], ["ios", "mweb"]):
                attempts.append(({"format": FALLBACK_FORMAT,
                                  "extractor_args": {"youtube": {"player_client": clients}}},
                                 "Memakai jalur alternatif YouTube; kualitas bisa berbeda dari pilihan."))
        last_err = None
        for extra, note in attempts:
            try:
                with yt_dlp.YoutubeDL({**opts, **extra}) as ydl:
                    ydl.download([url])
                if note:
                    job["note"] = note
                last_err = None
                break
            except yt_dlp.utils.DownloadError as e:
                msg = str(e)
                if not any(k in msg for k in ("Requested format is not available",
                                              "No video formats", "Only images are available")):
                    raise
                last_err = e
                job.update(status="starting", note="Mencoba cara lain...")
                for leftover in job_dir.iterdir():
                    leftover.unlink(missing_ok=True)
        if last_err:
            raise last_err
        files = [p for p in job_dir.iterdir() if p.is_file() and not p.name.endswith(".part")]
        if not files:
            raise RuntimeError("File hasil unduhan tidak ditemukan")
        f = max(files, key=lambda p: p.stat().st_size)
        job.update(status="done", file=str(f), filename=f.name, progress=100.0,
                   size=f.stat().st_size)
    except Exception as e:  # noqa: BLE001
        job.update(status="error", error=clean_err(e))


def clean_err(e: Exception) -> str:
    msg = re.sub(r"\x1b\[[0-9;]*m", "", str(e)).replace("ERROR: ", "")[:400]
    low = msg.lower()
    if "requested format is not available" in low or "only images are available" in low:
        msg += (" — Solusi: tutup aplikasi lalu jalankan ulang run.bat agar yt-dlp & Deno diperbarui. "
                f"[Diagnostik: aplikasi v{APP_VERSION}, yt-dlp {yt_dlp.version.__version__}, "
                f"JS runtime {JS_RUNTIME or 'TIDAK ADA'}]")
    elif "sign in to confirm" in low or "login" in low or "cookies" in low:
        msg += " — Video ini butuh login: gunakan COOKIES_FILE (lihat README)."
    return msg


@app.get("/diag")
def diag():
    """Halaman diagnostik: versi & komponen. Tambah ?url=... untuk melihat daftar format."""
    data = {"aplikasi": APP_VERSION, "python": sys.version.split()[0], "python_path": sys.executable,
            "sistem": f"{platform.system()} {platform.release()} {platform.machine()}",
            "yt_dlp": yt_dlp.version.__version__, "ffmpeg": FFMPEG_PATH, "ffmpeg_note": FFMPEG_NOTE,
            "js_runtime": JS_RUNTIME, "js_runtime_path": JS_RUNTIME_PATH}
    try:
        import yt_dlp_ejs
        data["yt_dlp_ejs"] = getattr(yt_dlp_ejs, "__version__", "terpasang")
    except ImportError:
        data["yt_dlp_ejs"] = None
    url = request.args.get("url", "").strip()
    if URL_RE.match(url):
        try:
            with yt_dlp.YoutubeDL({**base_opts(), "skip_download": True,
                                   "ignore_no_formats_error": True}) as ydl:
                info = ydl.extract_info(url, download=False)
            data["formats"] = [f"{f.get('format_id')} | {f.get('ext')} | "
                               f"{f.get('resolution') or ''} | v:{f.get('vcodec')} a:{f.get('acodec')}"
                               for f in info.get("formats") or []]
        except Exception as e:  # noqa: BLE001
            data["formats_error"] = clean_err(e)
    return jsonify(data)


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


def _running_version(port: int):
    """Versi aplikasi yang sudah berjalan di port ini (None jika bukan aplikasi ini)."""
    import json
    import urllib.request
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/diag", timeout=3) as r:
            return json.load(r).get("aplikasi")
    except Exception:  # noqa: BLE001
        return None


def _pause():
    if FROZEN:  # agar jendela .exe tidak langsung tertutup sebelum pesan terbaca
        input("\n  Tekan Enter untuk menutup...")


def main():
    import socket
    import webbrowser
    port = int(os.environ.get("PORT", 5000))
    url = f"http://127.0.0.1:{port}"
    no_browser = os.environ.get("NO_BROWSER") == "1"

    with socket.socket() as sock:
        port_busy = sock.connect_ex(("127.0.0.1", port)) == 0
    if port_busy:
        running = _running_version(port)
        if running == APP_VERSION:
            print(f"  Video Downloader sudah berjalan, membuka {url} ...")
            if not no_browser:
                webbrowser.open(url)
            return
        print(f"\n  [!] Port {port} sudah dipakai"
              + (f" oleh Video Downloader VERSI LAMA (v{running})." if running else " program lain.")
              + "\n      Tutup jendela hitam Video Downloader yang lama, lalu jalankan ulang.\n")
        _pause()
        sys.exit(1)

    if os.environ.get("KEEP_FILES") != "1":
        threading.Thread(target=cleanup_worker, daemon=True).start()
    print(f"\n  ===== Video Downloader v{APP_VERSION} =====\n"
          f"  Buka di browser : {url}\n"
          f"  yt-dlp  : {yt_dlp.version.__version__}\n"
          f"  ffmpeg  : {FFMPEG_PATH or 'TIDAK ditemukan (kualitas terbatas)'}\n"
          f"  JS runtime (wajib utk YouTube): "
          f"{f'{JS_RUNTIME} -> {JS_RUNTIME_PATH}' if JS_RUNTIME else 'TIDAK ditemukan'}")
    if FFMPEG_NOTE:
        print(f"  Sebab   : {FFMPEG_NOTE}")
    print(f"  Diagnostik: {url}/diag\n"
          "  >> JANGAN tutup jendela ini selama memakai aplikasi. Tutup jendela ini untuk keluar. <<\n")
    if not no_browser:
        threading.Timer(1.5, lambda: webbrowser.open(url)).start()
    host = os.environ.get("HOST", "127.0.0.1")  # HOST=0.0.0.0 agar bisa diakses dari HP satu WiFi
    app.run(host=host, port=port, debug=False, threaded=True)


if __name__ == "__main__":
    try:
        main()
    except Exception as e:  # noqa: BLE001
        print(f"\n  [ERROR] {e}")
        _pause()
        raise
