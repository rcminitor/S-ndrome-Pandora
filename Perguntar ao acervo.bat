@echo off
chcp 65001 >nul
rem Pergunta ao acervo: o BGE-M3 acha os trechos e o modelo de chat responde com a origem.
cd /d "%~dp0agentes_crewai"
python rag.py indexar
:de_novo
echo.
set "P="
set /p "P=Pergunta (Enter vazio para sair): "
if "%P%"=="" exit /b
python rag.py perguntar "%P%"
goto de_novo
