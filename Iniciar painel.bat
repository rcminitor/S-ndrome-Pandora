@echo off
chcp 65001 >nul
rem Abre o Painel de Estudo (porta 8765) e o Painel IA Local (Ollama + porta 8000).
cd /d "%~dp0"

powershell -Command "try { Invoke-WebRequest -Uri 'http://127.0.0.1:11434/api/tags' -TimeoutSec 2 -UseBasicParsing | Out-Null; exit 0 } catch { exit 1 }"
if errorlevel 1 (
    where ollama >nul 2>&1
    if not errorlevel 1 (
        echo Iniciando Ollama em segundo plano...
        start "" /B ollama serve >nul 2>&1
        timeout /t 2 /nobreak >nul
    )
)

powershell -Command "try { Invoke-WebRequest -Uri 'http://127.0.0.1:8000/status' -TimeoutSec 2 -UseBasicParsing | Out-Null; exit 0 } catch { exit 1 }"
if errorlevel 1 (
    if exist "painel_ia\api.py" (
        echo Iniciando Painel IA Local na porta 8000...
        start "" /D "%~dp0painel_ia" /B cmd /c "python -m uvicorn api:app --host 127.0.0.1 --port 8000 >> "%~dp0painel_ia\uvicorn.log" 2>&1"
    )
)

python painel_local\servidor.py
pause
