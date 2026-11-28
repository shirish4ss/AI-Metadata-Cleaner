@echo off
setlocal EnableExtensions
cd /d "%~dp0"
title AI Metadata Cleaner
chcp 65001 >nul
set PYTHONUTF8=1

rem ------------------------------------------------ find Python
set "PY="
python --version >nul 2>nul && set "PY=python"
if not defined PY (
  py --version >nul 2>nul && set "PY=py"
)
if not defined PY (
  echo.
  echo   [X] Python was not found on this PC.
  echo.
  echo   Install it free from:  https://www.python.org/downloads/
  echo   IMPORTANT: on the very first install screen, TICK the box
  echo   "Add python.exe to PATH", then reopen this file.
  echo.
  pause
  exit /b 1
)

rem ------------------------------------------------ Pillow (one time only)
%PY% -c "import PIL" >nul 2>nul
if errorlevel 1 (
  echo  First run: installing the Pillow library ^(one time, ~15 seconds^)...
  %PY% -m pip install --quiet pillow
)

rem ------------------------------------------------ run the tool
if not "%~1"=="" (
  rem files were dragged onto this .bat
  %PY% ai_metadata_cleaner.py --files %*
) else (
  %PY% ai_metadata_cleaner.py
)

echo.
pause
