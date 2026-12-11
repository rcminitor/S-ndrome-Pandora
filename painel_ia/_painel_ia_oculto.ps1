# Liga o Painel IA (porta 8000) sem abrir janela. Chamado pelos .bat de ligar.
$pasta = $PSScriptRoot

# Ja esta ligado? Entao nao faz nada.
if (Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue) { exit 0 }

# Garante o Ollama ativo
try { Invoke-WebRequest -Uri 'http://127.0.0.1:11434/api/tags' -TimeoutSec 2 -UseBasicParsing | Out-Null }
catch {
    Start-Process ollama -ArgumentList 'serve' -WindowStyle Hidden
    Start-Sleep -Seconds 3
}

# Sobe a API escondida. Usa python (não pythonw): sem console o uvicorn cai ao gravar o log.
# O log vai para painel_ia\painel_ia.log.
Start-Process python -ArgumentList '-m','uvicorn','api:app','--host','127.0.0.1','--port','8000' `
    -WorkingDirectory $pasta -WindowStyle Hidden `
    -RedirectStandardError (Join-Path $pasta 'painel_ia.log') -RedirectStandardOutput (Join-Path $pasta 'painel_ia_saida.log')
