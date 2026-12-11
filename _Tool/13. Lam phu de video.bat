@echo off
rem File nay CHI duoc chua ky tu ASCII (khong dau) - cmd doc sai file .bat co chu tieng Viet co dau.
rem Phu de tieng Viet cho video co phu de cung (Trung/Anh): OCR + Google Dich => Media\sub\<id>.vtt
rem Doi tu dich sai: them vao "Doi tu khi doc" tren web (dung chung voi truyen), khong can chay lai file nay.
chcp 65001 >nul
set PYTHONIOENCODING=utf-8
for /d %%D in ("%~dp06-*") do set "TTS_DIR=%%~fD"
cd /d "%TTS_DIR%"

:ask
echo.
echo  Dan link web (http://.../#/video/watch/xxxx) hoac id video, nhieu cai cach nhau dau cach.
echo  Enter trong = thoat.
set "IN="
set /p "IN=> "
if not defined IN exit /b 0
python video_sub.py %IN%
goto ask
