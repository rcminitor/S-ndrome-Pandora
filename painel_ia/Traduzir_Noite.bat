@echo off
chcp 65001 > nul
title Pandora - Traducao de artigos (GPU)
cd /d "%~dp0"
rem Traduz os artigos em ingles do acervo (PDF\ do cofre) em rodadas de 10.
rem Marker e Ollama NUNCA rodam juntos na placa; pausa de 3 min entre artigos (modelo fora da placa);
rem para sozinho se a memoria da placa ou a temperatura passarem do limite.
rem Os artigos em portugues sao pulados. Retoma de onde parou: pode fechar a janela a qualquer hora.
rem Cada traducao fica ao lado do PDF: <nome>.traducao.md (Painel local: "Original x traducao").
rem Uso: rode sem argumento (acervo inteiro) ou arraste uma pasta de PDFs sobre este arquivo.
set PASTA=%~1
echo Pasta: %PASTA%
echo Vai usar a placa de video por muitas horas (o monitor nao apaga enquanto roda).
set /p OK=Feche programas pesados e digite SIM para continuar:
if /i not "%OK%"=="SIM" (
  echo Cancelado.
  pause
  exit /b
)
:rodada
if "%PASTA%"=="" (
  python traduzir_artigo.py --limite 10 --pausa 3
) else (
  python traduzir_artigo.py --pasta "%PASTA%" --limite 10 --pausa 3
)
if errorlevel 3 goto fim
if errorlevel 1 goto parou
goto rodada
:parou
echo.
echo Parou (placa ocupada, Ollama fechado ou protecao da placa). O progresso foi salvo.
pause
exit /b
:fim
echo.
echo Todos os artigos pendentes foram traduzidos.
pause
