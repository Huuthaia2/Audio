@echo off
rem File nay CHI duoc chua ky tu ASCII (khong dau) - cmd doc sai file .bat co chu tieng Viet co dau.
chcp 65001 >nul
set PYTHONIOENCODING=utf-8
for /d %%D in ("%~dp01-*") do set "DL_DIR=%%~fD"
for /d %%D in ("%~dp02-*") do set "WEB_DIR=%%~fD"

echo ==================================================
echo       TAI + DICH TRUYEN 18MH.NET (NGUON 9)
echo ==================================================
echo  Nguon:   https://18mh.net/novel/all/jtll (Phan loai + Nhan -> tag tren web)
echo  Dich:    Google, 5 truyen cung luc, loi thi doi IP + dich lai
echo  Luu vao: zzz\alicesw\18mh.net\txt
echo  - Lan dau quet het; lan sau chi lay truyen moi / chuong moi / chuong vua mo khoa
echo  - Tat giua chung: chay lai se lam tiep
echo  - Xong se dong bo Truyen\9-18mh + lam lai stories.json (KHONG push)
echo ==================================================
python "%DL_DIR%\update_18mh.py" --cat jtll --threads 5

echo.
echo Dong bo Truyen\9-18mh...
python "%WEB_DIR%\sync_nguon_khac.py"
python "%WEB_DIR%\update_index.py"
echo.
echo === Xong. Nhan phim bat ky de dong. ===
pause >nul
