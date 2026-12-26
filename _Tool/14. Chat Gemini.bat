@echo off
rem File nay CHI duoc chua ky tu ASCII (khong dau).
rem Cua so chat voi Gemini, key lay tu file .env o goc project.
chcp 65001 >nul
set PYTHONIOENCODING=utf-8
for /d %%D in ("%~dp08-*") do set "DIR=%%~fD"
start "" pythonw "%~dp0chay_gui.pyw" "%DIR%\chat_gemini.py"
