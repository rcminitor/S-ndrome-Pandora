@echo off
rem Cria o gpt-oss-pandora: gpt-oss:20b com contexto de 16k (o padrao de 4k deixa a resposta vazia).
ollama create gpt-oss-pandora:20b -f "%~dp0Modelfile.gpt-oss-pandora"
