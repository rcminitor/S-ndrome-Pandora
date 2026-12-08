@echo off
chcp 65001 > nul
title Pandora — Estudo Local (GPU: bge-m3 + qwen2.5-coder)
cd /d "%~dp0"

echo ============================================================
echo   Iniciando Pandora Estudo Local (100%% GPU)
echo ============================================================

REM Encerra eventual instancia anterior na porta 8000
powershell -Command "Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue | ForEach-Object { Stop-Process -Id $_.OwningProcess -Force -ErrorAction SilentlyContinue }"

REM Garante que o Ollama esteja ativo
powershell -Command "try { Invoke-WebRequest -Uri 'http://127.0.0.1:11434/api/tags' -TimeoutSec 2 -UseBasicParsing | Out-Null; exit 0 } catch { exit 1 }"
if errorlevel 1 (
    echo Iniciando servidor Ollama em segundo plano...
    start "" /B ollama serve > nul 2>&1
    timeout /t 3 /nobreak > nul
)

echo Abrindo painel em http://127.0.0.1:8000 ...
start "" cmd /c "timeout /t 2 /nobreak > nul && start http://127.0.0.1:8000"

python -m uvicorn api:app --host 127.0.0.1 --port 8000
pause
