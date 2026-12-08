# 🎬 Video Downloader

Aplikasi web untuk mengunduh video dari **YouTube, Facebook, Instagram, TikTok, X/Twitter, Vimeo, Reddit, Twitch, Dailymotion** dan 1000+ situs lain, dengan **kualitas/resolusi yang bisa diatur**.

## ⚡ Cara Paling Mudah (Windows, sekali klik)
1. Buka halaman **[Releases](https://github.com/Suherianto/video-downloader/releases/latest)**
2. Unduh **`VideoDownloader.exe`**
3. Klik dua kali → browser terbuka otomatis → tempel link → **Download**

Tidak perlu install Python, ffmpeg, atau Deno — semuanya sudah di dalam file `.exe`.

> - Jika muncul **"Windows protected your PC"**: klik **More info → Run anyway** (aplikasi belum ditandatangani digital).
> - Jendela hitam yang terbuka adalah mesin aplikasi: **jangan ditutup** selama memakai; tutup untuk keluar.
> - Klik dua kali lagi saat sudah berjalan → hanya membuka browser, tidak dobel.
> - Agar lebih cepat: klik kanan `VideoDownloader.exe` → **Send to → Desktop (create shortcut)**.
> - File `.exe` dibuat ulang otomatis **setiap minggu** dengan yt-dlp terbaru. Jika suatu situs mulai gagal, unduh ulang.

## Cara Pakai di Halaman Web
- Klik **📋 Tempel** (atau tekan Ctrl+V di kotak link) → video langsung dicek otomatis
- Pilih kualitas → **⬇ Download**. Pilihan kualitas terakhir diingat.

## Fitur
- Tempel link → klik **Cek Video** → tampil judul, thumbnail, durasi, resolusi maksimum
- Pilih kualitas: **Terbaik, 4K, 2K, 1080p, 720p, 480p, 360p, 240p, atau Audio MP3**
  (hanya resolusi yang benar-benar tersedia yang ditampilkan)
- Progress bar real-time (persentase, kecepatan, sisa waktu)
- Video + audio otomatis digabung menjadi **MP4**
- Versi **CLI** untuk unduhan massal / playlist
- File di server otomatis dihapus setelah 1 jam

## Persyaratan
1. **Python 3.9+** — https://www.python.org/downloads/ (centang *Add Python to PATH*)
2. **ffmpeg** — sudah otomatis terpasang lewat `pip install -r requirements.txt`
   (paket `imageio-ffmpeg`). Tidak perlu install manual. Jika ffmpeg sistem sudah ada, itu yang dipakai.

## Cara Menjalankan dari Kode Sumber (untuk pengembang)
**Windows:** klik dua kali `run.bat` → browser terbuka di http://127.0.0.1:5000

**macOS / Linux:**
```bash
./run.sh
```
lalu buka http://127.0.0.1:5000

**Manual:**
```bash
pip install -r requirements.txt
python app.py
```

## Versi Command Line
```bash
python cli.py "https://youtu.be/XXXX" -q 1080
python cli.py "https://www.tiktok.com/@user/video/123" -q best -o D:/Video
python cli.py "https://www.instagram.com/reel/XXXX/" -q 720
python cli.py "https://youtube.com/playlist?list=XXXX" -q 720 --playlist
python cli.py "https://youtu.be/XXXX" -q audio
```

## Pengaturan (environment variable)
| Variabel | Fungsi |
|---|---|
| `PORT` | Port server (default 5000) |
| `DOWNLOAD_DIR` | Folder penyimpanan sementara |
| `COOKIES_FILE` | Path `cookies.txt` untuk konten yang butuh login (IG/FB privat, video umur 18+) |
| `KEEP_FILES=1` | Jangan hapus file otomatis |

## Tips & Troubleshooting
- **YouTube: "Requested format is not available"** — YouTube kini mewajibkan JavaScript runtime (Deno).
  Aplikasi memasangnya otomatis; jika gagal jalankan `python -m pip install -U "yt-dlp[default]" deno`,
  lalu jalankan ulang. Baris `JS runtime` di jendela aplikasi harus menunjukkan `deno -> ...`.
- **Cek versi & komponen:** buka http://127.0.0.1:5000/diag (tambahkan `?url=LINK_VIDEO` untuk melihat daftar format).
- **Error / gagal download?** Situs sering berubah — perbarui mesin download:
  `pip install -U yt-dlp`
- **Instagram/Facebook minta login:** ekspor cookies dari browser (ekstensi *Get cookies.txt LOCALLY*), lalu jalankan dengan `COOKIES_FILE=cookies.txt`.
- **Muncul peringatan "ffmpeg tidak ditemukan":** halaman web dan jendela terminal menampilkan *sebabnya*. Solusi:
  1. **Windows (paling pasti):** unduh https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip, ekstrak,
     salin `bin\ffmpeg.exe` ke folder aplikasi (sejajar `app.py`), lalu jalankan ulang `run.bat`.
  2. Atau install ke sistem: `winget install ffmpeg` (Windows), `brew install ffmpeg` (macOS),
     `sudo apt install ffmpeg` (Linux), `pkg install ffmpeg` (Android/Termux).
  3. Pastikan jendela aplikasi lama sudah ditutup — cek nomor versi di bagian bawah halaman.

## Membuat .exe Sendiri
```bash
pip install -r requirements.txt pyinstaller
python build_exe.py
```
Hasil di folder `dist/`.

## Struktur
```
app.py              # backend Flask + yt-dlp
cli.py              # versi command line
templates/index.html# antarmuka web
run.bat / run.sh    # launcher dari kode sumber
build_exe.py        # membuat VideoDownloader.exe (PyInstaller)
.github/workflows/  # GitHub Actions: build .exe otomatis ke halaman Releases
```

> ⚠️ Gunakan hanya untuk konten milik sendiri atau yang diizinkan pemiliknya. Hormati hak cipta dan ketentuan layanan masing-masing platform.
