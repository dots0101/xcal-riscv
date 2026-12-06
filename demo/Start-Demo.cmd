@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"
if exist "%USERPROFILE%\miniconda3\python.exe" (
  "%USERPROFILE%\miniconda3\python.exe" -X utf8 demo.py %*
) else (
  py -3 -X utf8 demo.py %*
)
echo.
pause
