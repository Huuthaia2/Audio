@echo off
rem File nay CHI duoc chua ky tu ASCII (khong dau) - cmd doc sai file .bat co chu tieng Viet co dau.
chcp 65001 >nul
set PYTHONIOENCODING=utf-8
for /d %%D in ("%~dp01-*") do set "DL_DIR=%%~fD"

echo ==================================================
echo              TAI TRUYEN THEO LINK
echo ==================================================
echo  Nguon: truyencogiaothao - https://truyencogiaothaox.net
echo         doctruyen14      - https://doctruyen14.net
echo.
echo  - Co san 2 link TRANG NGUON = quet ca nguon: truyen moi dang + chuong moi
echo  - Dan them link TRUYEN (link chuong cung duoc) = chi tai truyen do
echo  - Truyen da co: chi lay chuong moi
echo  - Tai xong tu cap nhat web tren may (KHONG push)
echo  - Muon dua len web online: chay "2. Cap nhat web.bat"
echo.
echo  Cua so se hien len - dung tat cua so nay.
echo ==================================================
python "%DL_DIR%\tai_theo_link.py"
if errorlevel 1 pause
