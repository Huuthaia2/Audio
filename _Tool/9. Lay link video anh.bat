@echo off
rem File nay CHI duoc chua ky tu ASCII (khong dau) - cmd doc sai file .bat co chu tieng Viet co dau.
chcp 65001 >nul
set PYTHONIOENCODING=utf-8
for %%A in ("%~dp0..\..\Python\_media_link") do set "LINK_DIR=%%~fA"

echo ==================================================
echo       LAY LINK VIDEO / ANH (KHONG TAI FILE)
echo ==================================================
echo  Video: inwporn, hentaivietsub, pat, x1hub, taiav
echo  Anh:   vinahentai, buondua, twitter
echo  Luu vao: Audio\Media (chi o may, KHONG push)
echo.
echo  - Quet moi: lay muc moi dang tren trang nguon
echo  - Quet lai du lieu cu: lay link cho moi muc da tung tai
echo  - Tat giua chung: chay lai se lam tiep
echo  - Xem tren web: chay "3. Mo web tren may.bat" (nut Video / Hinh anh)
echo.
echo  Cua so se hien len - dung tat cua so nay.
echo ==================================================
if not exist "%LINK_DIR%\lay_link_gui.py" (
    echo [!] Khong thay %LINK_DIR%\lay_link_gui.py
    pause
    exit /b 1
)
python "%LINK_DIR%\lay_link_gui.py"
if errorlevel 1 pause
