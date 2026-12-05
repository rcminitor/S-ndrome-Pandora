@echo off
chcp 65001 >nul
rem Pergunta ao acervo: o BGE-M3 acha os trechos e o modelo de chat responde com a origem.
rem A pergunta e digitada dentro do Python (nao passa pela linha de comando do Windows).
cd /d "%~dp0agentes_crewai"
python rag.py indexar
python rag.py perguntar
pause
