Write-Host ""
Write-Host "============================================" -ForegroundColor Cyan
Write-Host "  Build scraper.exe (single file)"          -ForegroundColor Cyan
Write-Host "============================================" -ForegroundColor Cyan
Write-Host ""

# Check scraper.enc exists
if (-not (Test-Path "scraper.enc")) {
    Write-Host "ERROR: scraper.enc not found." -ForegroundColor Red
    Write-Host "Run this first:  venv\Scripts\python.exe protect.py" -ForegroundColor Yellow
    exit 1
}

Write-Host "Installing PyInstaller..." -ForegroundColor Gray
venv\Scripts\pip install pyinstaller -q

Write-Host ""
Write-Host "Building exe — this takes 1-3 minutes..." -ForegroundColor Yellow
Write-Host ""

venv\Scripts\pyinstaller `
    --onefile `
    --name scraper `
    --add-data "scraper.enc;." `
    --hidden-import requests `
    --hidden-import bs4 `
    --hidden-import lxml `
    --collect-all lxml `
    --hidden-import pandas `
    --hidden-import openpyxl `
    --hidden-import phonenumbers `
    --hidden-import dotenv `
    --hidden-import sqlite3 `
    --hidden-import cryptography `
    --collect-all cryptography `
    run.py

if ($LASTEXITCODE -ne 0) {
    Write-Host ""
    Write-Host "BUILD FAILED. See errors above." -ForegroundColor Red
    exit 1
}

Write-Host ""
Write-Host "============================================" -ForegroundColor Green
Write-Host "  Done!  dist\scraper.exe  is ready."       -ForegroundColor Green
Write-Host "============================================" -ForegroundColor Green
Write-Host ""
Write-Host "How to use:" -ForegroundColor Cyan
Write-Host "  1. Copy dist\scraper.exe to any Windows machine"
Write-Host "  2. Put a .env file next to the exe (optional)"
Write-Host "  3. Run:  .\scraper.exe --states Texas,Florida"
Write-Host "  4. Enter password when prompted"
Write-Host ""
Write-Host "Output files (leads.db, output\, logs\) are saved"
Write-Host "in the same folder as the exe."
Write-Host ""
