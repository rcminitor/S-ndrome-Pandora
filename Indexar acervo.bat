@echo off
chcp 65001 >nul
rem Atualiza o indice do BGE-M3 (so o que mudou no cofre). Precisa do Ollama ligado.
cd /d "%~dp0agentes_crewai"
python rag.py indexar
pause
