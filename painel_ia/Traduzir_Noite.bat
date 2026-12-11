@echo off
chcp 65001 > nul
title Pandora - Traducao de artigos (GPU)
cd /d "%~dp0"
rem Traduz no maximo 5 artigos por vez. Marker e Ollama NUNCA rodam juntos na placa,
rem e o script para sozinho se a memoria da placa ou a temperatura passarem do limite.
rem Uso: arraste uma pasta de PDFs sobre este arquivo, ou rode sem argumento (padrao: Relevantes)
set PASTA=%~1
if "%PASTA%"=="" set PASTA=Relevantes
echo Pasta: %PASTA%
echo Vai usar a placa de video por bastante tempo (ate 5 artigos).
set /p OK=Feche programas pesados e digite SIM para continuar:
if /i not "%OK%"=="SIM" (
  echo Cancelado.
  pause
  exit /b
)
python traduzir_artigo.py --pasta "%PASTA%"
echo.
pause
