@echo off
title NutriScan Web App
cd /d "%~dp0"

where python >nul 2>nul
if %errorlevel%==0 (
    python run.py
) else (
    py run.py
)

if %errorlevel% neq 0 (
    echo.
    echo NutriScan exited with an error. Check the message above.
    pause
)
