@echo off
rem File nay CHI duoc chua ky tu ASCII (khong dau) - cmd doc sai file .bat co chu tieng Viet co dau.
rem Mo mode Video + Hinh anh cho dien thoai (web GitHub Pages) qua Cloudflare Tunnel. Chi tiet: 6-*\tunnel.py
chcp 65001 >nul
set PYTHONIOENCODING=utf-8
for /d %%D in ("%~dp06-*") do set "TTS_DIR=%%~fD"
python "%TTS_DIR%\tunnel.py"
echo.
pause
