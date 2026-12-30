"""
Traz do GitHub o que falta, sem deixar a atualização pela metade
================================================================

Quando o computador e o GitHub mudam as mesmas linhas, `git pull --rebase` para no meio: o repositório
fica fora do ramo, com marcas de conflito dentro dos arquivos, e todo envio seguinte falha. Aqui a
atualização é desfeita na hora, e os commits e as mudanças deste computador continuam como estavam.
"""
from __future__ import annotations

import subprocess
from collections.abc import Callable
from pathlib import Path


# O commit roda o Guardião e a bateria de testes (.githooks/pre-commit), que já levam
# mais de 3 minutos; os outros comandos do git continuam com o limite curto de quem chama.
LIMITE_COMMIT = 900


def puxar(git: Callable[..., subprocess.CompletedProcess], *destino: str) -> None:
    """Roda o pull por `git(*args)`, que devolve o resultado sem levantar erro; falha vira RuntimeError."""
    def pela_metade() -> bool:
        r = git("rev-parse", "--absolute-git-dir")
        pasta = r.stdout.strip()
        return r.returncode == 0 and bool(pasta) and any(
            (Path(pasta) / nome).exists() for nome in ("rebase-merge", "rebase-apply"))

    if pela_metade():      # começada por outra pessoa ou agente: não cabe a esta função desfazer
        raise RuntimeError("há uma atualização do Git pela metade nesta pasta. Nada foi enviado; "
                           "termine ou desfaça essa atualização, ou peça ajuda ao Claude.")
    p = git("pull", "--rebase", "--autostash", "-q", *destino)
    if p.returncode == 0:
        return
    if not pela_metade():
        raise RuntimeError("git pull: " + (p.stderr or p.stdout).strip()[:200])
    arquivos = git("-c", "core.quotepath=false", "diff", "--name-only", "--diff-filter=U").stdout.splitlines()
    desfeito = git("rebase", "--abort")
    if desfeito.returncode != 0:
        raise RuntimeError("git rebase --abort: " + (desfeito.stderr or desfeito.stdout).strip()[:200])
    raise RuntimeError(f"este computador e o GitHub mudaram as mesmas linhas de {', '.join(arquivos[:5])}. "
                       "Nada foi enviado nem perdido; peça ajuda ao Claude.")
