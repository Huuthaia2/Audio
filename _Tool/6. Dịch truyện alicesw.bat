@echo off
rem File nay CHI duoc chua ky tu ASCII (khong dau) - cmd doc sai file .bat co chu tieng Viet co dau.
chcp 65001 >nul
set PYTHONIOENCODING=utf-8
for /d %%D in ("%~dp01-*") do set "DL_DIR=%%~fD"
for %%A in ("%~dp0..\..\alicesw") do set "ALICE_DIR=%%~fA"

if not exist "%ALICE_DIR%\alicesw_downloader.py" (
    echo [!] Khong thay thu muc alicesw canh thu muc Audio: %ALICE_DIR%
    pause
    exit /b 1
)
rem Chay GUI bang pythonw (khong cua so console); loi thi hien hop thong bao - xem _Tool\chay_gui.pyw
start "" pythonw "%~dp0chay_gui.pyw" "%DL_DIR%\update_alicesw.py" --chi-dich
