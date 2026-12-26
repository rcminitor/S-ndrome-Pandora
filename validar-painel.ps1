$ErrorActionPreference = 'Stop'
$Python = Get-Command python -ErrorAction SilentlyContinue
if (-not $Python) {
    Write-Error "Python nao encontrado no PATH."
    exit 1
}

# Guardiao do acervo e todos os testes, com o pytest, como no GitHub e antes de cada commit.
# O "unittest discover" deixava de fora os testes escritos como funcao.
& $Python.Source (Join-Path $PSScriptRoot 'scripts\conferir_commit.py')
exit $LASTEXITCODE
