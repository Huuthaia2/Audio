@echo off
rem File nay CHI duoc chua ky tu ASCII (khong dau) - cmd doc sai file .bat co chu tieng Viet co dau.
chcp 65001 >nul
set PYTHONIOENCODING=utf-8
for /d %%D in ("%~dp01-*") do set "DL_DIR=%%~fD"

rem Chay GUI bang pythonw (khong cua so console); loi thi hien hop thong bao - xem _Tool\chay_gui.pyw
start "" pythonw "%~dp0chay_gui.pyw" "%DL_DIR%\update_truyencogiaothao.py"
