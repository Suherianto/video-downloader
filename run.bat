@echo off
cd /d "%~dp0"
if not exist venv ( python -m venv venv )
call venv\Scripts\activate
python -m pip install -U -r requirements.txt
if errorlevel 1 echo [PERINGATAN] Instalasi paket gagal, lihat pesan di atas.
python app.py
pause
