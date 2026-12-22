@echo off
chcp 65001 >nul
rem Conta trechos relevantes e referencias citadas de cada PDF do acervo (sem IA, sem internet)
rem e publica so os numeros no Registro de leituras do site.
cd /d "%~dp0"
python painel_local\contar_leituras.py --publicar
pause
