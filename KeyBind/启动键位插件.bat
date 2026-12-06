@echo off
chcp 65001 >nul
title KeyBind - Touhou Hisoutensoku
cd /d "%~dp0"

echo.
echo   KeyBind - Touhou Hisoutensoku / Hisoutensoku
echo   ------------------------------------------------
echo.

where python >nul 2>nul
if errorlevel 1 (
    echo   [ERROR] Python not found. Install Python 3 and add it to PATH.
    echo.
    pause
    exit /b 1
)

set PYTHONIOENCODING=utf-8
python keybind.py %*

if errorlevel 1 (
    echo.
    echo   Plugin exited with an error. Please report the message above.
    echo.
    pause
)
