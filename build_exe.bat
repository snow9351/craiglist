@echo off
echo ============================================
echo  Build scraper.exe (single file)
echo ============================================
echo.

REM Check scraper.enc exists
if not exist "scraper.enc" (
    echo ERROR: scraper.enc not found.
    echo Run "venv\Scripts\python.exe protect.py" first.
    pause
    exit /b 1
)

echo Installing PyInstaller...
venv\Scripts\pip install pyinstaller -q

echo.
echo Building exe — this takes 1-3 minutes...
echo.

venv\Scripts\pyinstaller ^
    --onefile ^
    --name scraper ^
    --add-data "scraper.enc;." ^
    --hidden-import requests ^
    --hidden-import bs4 ^
    --hidden-import lxml ^
    --collect-all lxml ^
    --hidden-import pandas ^
    --hidden-import openpyxl ^
    --hidden-import phonenumbers ^
    --hidden-import dotenv ^
    --hidden-import sqlite3 ^
    --hidden-import csv ^
    --hidden-import logging ^
    --hidden-import cryptography ^
    --collect-all cryptography ^
    run.py

if %errorlevel% neq 0 (
    echo.
    echo BUILD FAILED. See errors above.
    pause
    exit /b 1
)

echo.
echo ============================================
echo  Done!  dist\scraper.exe  is ready.
echo ============================================
echo.
echo How to use:
echo   1. Copy dist\scraper.exe to any Windows machine
echo   2. Put a .env file next to the exe (optional)
echo   3. Run:  scraper.exe --states Texas,Florida
echo   4. Enter password when prompted
echo.
echo Output files (leads.db, output\, logs\) are saved
echo in the same folder as the exe.
echo.
pause
