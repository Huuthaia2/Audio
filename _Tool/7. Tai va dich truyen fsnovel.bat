@echo off
rem File nay CHI duoc chua ky tu ASCII (khong dau) - cmd doc sai file .bat co chu tieng Viet co dau.
chcp 65001 >nul
set PYTHONIOENCODING=utf-8
for /d %%D in ("%~dp01-*") do set "DL_DIR=%%~fD"
for /d %%D in ("%~dp02-*") do set "WEB_DIR=%%~fD"
for %%A in ("%~dp0..\..\alicesw") do set "ALICE_DIR=%%~fA"

echo ==================================================
echo       TAI + DICH TRUYEN FSNOVEL (NGUON 6)
echo ==================================================
echo  Nguon:   https://fsnovel.com/page/1439/ lui ve trang 1 (moi the loai)
echo  Dich:    Google, 5 truyen cung luc, loi dich thi doi IP + dich lai - bo qua truyen da tai
echo  Luu vao: %ALICE_DIR%\fsnovel.com\downloaded\(the loai)
echo  - Tat giua chung: chay lai se lam tiep trang dang do
echo  - Xong se dong bo Truyen\6-fsnovel + lam lai stories.json (KHONG push)
echo  - Muon dua len web online: chay "2. Cap nhat web.bat"
echo ==================================================
if not exist "%ALICE_DIR%\fsnovel_downloader.py" (
    echo [!] Khong thay fsnovel_downloader.py trong %ALICE_DIR%
    pause
    exit /b 1
)
python "%DL_DIR%\update_fsnovel.py" --from 1439 --to 1 --threads 5

echo.
echo Lay the cho truyen fsnovel cu (lan dau lau, file da co the thi bo qua)...
python "%DL_DIR%\tag_cu_fsnovel.py"

echo.
echo Dong bo Truyen\6-fsnovel...
python "%WEB_DIR%\sync_nguon_khac.py"
python "%DL_DIR%\fsnovel_views.py" --days 30
python "%WEB_DIR%\update_index.py"
echo.
echo === Xong. Nhan phim bat ky de dong. ===
pause >nul
