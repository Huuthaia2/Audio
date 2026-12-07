@echo off
rem File nay CHI duoc chua ky tu ASCII (khong dau) - cmd doc sai file .bat co chu tieng Viet co dau.
chcp 65001 >nul
set PYTHONIOENCODING=utf-8
for %%A in ("%~dp0..\..\Python\_media_link") do set "LINK_DIR=%%~fA"

if not exist "%LINK_DIR%\lay_link_gui.py" (
    echo [!] Khong thay %LINK_DIR%\lay_link_gui.py
    pause
    exit /b 1
)
rem Chay GUI bang pythonw (khong cua so console); loi thi hien hop thong bao - xem _Tool\chay_gui.pyw
start "" pythonw "%~dp0chay_gui.pyw" "%LINK_DIR%\lay_link_gui.py"
