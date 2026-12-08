@echo off
chcp 65001 > nul
title Pandora — Indexar PDFs e Notas (bge-m3)
cd /d "%~dp0"
python indexar.py
echo.
pause
