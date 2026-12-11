@echo off
chcp 65001 >nul
rem Liga o Painel IA (porta 8000) agora e faz ele ligar sozinho ao entrar no Windows.
rem Para desligar: "Desligar Painel IA.bat".
set "SCRIPT=%~dp0painel_ia\_painel_ia_oculto.ps1"
set "INICIAR=%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\Painel IA Pandora.bat"
(
  echo @echo off
  echo start "" powershell -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "%SCRIPT%"
) > "%INICIAR%"
powershell -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "%SCRIPT%"
echo.
echo Ligando o Painel IA (pode levar ~30 s para carregar os modelos na GPU).
echo Ele tambem vai ligar sozinho ao entrar no Windows.
echo Para desligar: "Desligar Painel IA.bat".
pause
