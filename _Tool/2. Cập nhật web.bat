@echo off
rem File nay CHI duoc chua ky tu ASCII (khong dau) - cmd doc sai file .bat co chu tieng Viet co dau.
chcp 65001 >nul
set PYTHONIOENCODING=utf-8
for /d %%D in ("%~dp02-*") do set "WEB_DIR=%%~fD"
for /d %%D in ("%~dp01-*") do set "DL_DIR=%%~fD"
rem Thu muc alicesw: canh repo Audio, khong co thi ban trong Documents
set "KHO_ALICE_DIR=%~dp0..\..\alicesw"
if not exist "%KHO_ALICE_DIR%\" set "KHO_ALICE_DIR=%USERPROFILE%\Documents\zzz\alicesw"

echo ==================================================
echo              CAP NHAT WEB DOC TRUYEN
echo ==================================================
echo.
echo [1/4] Chia the loai cho truyen moi tai (truyencogiaothao)...
python "%WEB_DIR%\auto_sort_giaothao.py"

echo.
echo [2/4] Dong bo nguon alicesw (nen truyen moi / doi vao Truyen\4-alicesw)...
python "%WEB_DIR%\sync_alicesw.py"

echo.
echo [2b/4] Dong bo 4 nguon: 18av, fsnovel, langyou + sosing, doctruyen14 (thu muc Truyen 5 den 8)...
python "%WEB_DIR%\sync_nguon_khac.py"
echo [2c/4] Truyen audio book18 (tool 9 lay link) - thu muc Truyen 10-book18...
python "%WEB_DIR%\sync_book18.py"

echo.
echo [2c/4] Luot doc fsnovel (truyen moi + truyen lay qua 30 ngay) de sap xep "Doc nhieu"...
for /d %%D in ("%~dp01-*") do python "%%~fD\fsnovel_views.py" --days 30

echo.
echo [2d/4] Diem danh gia truyencogiaothao (truyen moi + lay qua 30 ngay) de sap xep "Danh gia cao"...
for /d %%D in ("%~dp01-*") do python "%%~fD\giaothao_ratings.py" --days 30

echo.
echo [3/5] Tao lai danh sach truyen (stories.json)...
python "%WEB_DIR%\update_index.py"

echo.
echo [4/5] Tim truyen trung (trung.json cho nut "Ban trung" - chi tinh truyen moi / doi)...
python "%WEB_DIR%\build_trung.py"

echo.
echo [5/5] Dua len GitHub de web online cap nhat
cd /d "%~dp0.."
git -c safe.directory=* -c core.quotepath=false status --short -- stories.json trung.json "Truy*"
set "p="
set /p p=Push len GitHub? (y/n):
if /i "%p%"=="y" (
    rem Commit + ghep truyen A10 tu tai + push
    python "%DL_DIR%\tai_tu_dong.py" --chi-day
)

echo.
echo Xong!
if "%~1"=="" pause
