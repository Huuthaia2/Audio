@echo off
rem File nay CHI duoc chua ky tu ASCII (khong dau) - cmd doc sai file .bat co chu tieng Viet co dau.
rem Tai + cap nhat MOI nguon truyen trong 1 cua so (thay bat 4-8 cu): truyencogiaothao, alicesw, fsnovel, 18mh.
chcp 65001 >nul
set PYTHONIOENCODING=utf-8
for /d %%D in ("%~dp01-*") do set "DL_DIR=%%~fD"

if not exist "%DL_DIR%\kho_truyen_gui.py" (
    echo [!] Khong thay %DL_DIR%\kho_truyen_gui.py
    pause
    exit /b 1
)
rem Chay GUI bang pythonw (khong cua so console); loi thi hien hop thong bao - xem _Tool\chay_gui.pyw
start "" pythonw "%~dp0chay_gui.pyw" "%DL_DIR%\kho_truyen_gui.py"
