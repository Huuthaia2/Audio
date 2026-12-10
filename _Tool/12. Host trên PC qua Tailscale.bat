@echo off
rem File nay CHI duoc chua ky tu ASCII (khong dau) - cmd doc sai file .bat co chu tieng Viet co dau.
rem PC lam server giong dien thoai (android/start.sh): web + doc giong TTS + Video/Anh chung 1 cong 9999,
rem may khac cung tai khoan Tailscale mo http://<IP Tailscale cua PC>:9999 (khong can GitHub Pages / Cloudflare).
chcp 65001 >nul
set PYTHONIOENCODING=utf-8
for /d %%D in ("%~dp06-*") do set "TTS_DIR=%%~fD"
for %%R in ("%~dp0..") do set "KHO_WEB_DIR=%%~fR"
set KHO_BIND=127.0.0.1
set KHO_TAILSCALE=1
set "TS_IP="
for /f "usebackq delims=" %%I in (`tailscale ip -4 2^>nul`) do if not defined TS_IP set "TS_IP=%%I"
cd /d "%TTS_DIR%"

echo ==================================================
echo          HOST KHO TRUYEN TREN PC (TAILSCALE)
echo ==================================================
if defined TS_IP (
  echo  May khac mo:  http://%TS_IP%:9999
) else (
  echo  [!] Chua thay Tailscale - bat app Tailscale roi chay lai file nay.
)
echo  Tren PC nay:  http://127.0.0.1:9999
echo.
echo  Muon tat: dong cua so nay.
echo ==================================================

rem Server tu dung (loi...) => tu chay lai sau 2 giay. Muon tat han: dong cua so nay.
:serve
python story_server.py
echo.
echo  [!] Server vua dung - tu chay lai sau 2 giay (dong cua so nay de tat han)...
timeout /t 2 >nul
goto serve
