@echo off
rem File nay CHI duoc chua ky tu ASCII (khong dau) - cmd doc sai file .bat co chu tieng Viet co dau.
chcp 65001 >nul
set PYTHONIOENCODING=utf-8
for /d %%D in ("%~dp06-*") do set "TTS_DIR=%%~fD"
rem Day web + truyen + code server tu project nay sang dien thoai qua adb (khong qua git).
rem Chi gui file moi / da doi. Media khong day (dien thoai tu dong bo git).
python "%TTS_DIR%\android\day_len_dien_thoai.py"
pause
