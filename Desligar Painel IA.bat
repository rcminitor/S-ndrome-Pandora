@echo off
chcp 65001 >nul
rem Desliga o Painel IA agora (libera a GPU) e impede que ele ligue sozinho ao entrar no Windows.
del "%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\Painel IA Pandora.bat" 2>nul
powershell -NoProfile -Command "Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue | ForEach-Object { Stop-Process -Id $_.OwningProcess -Force -ErrorAction SilentlyContinue }"
echo Painel IA desligado e removido da inicializacao do Windows.
pause
