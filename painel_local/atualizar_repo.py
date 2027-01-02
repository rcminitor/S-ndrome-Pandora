"""
Traz do GitHub o que falta, sem deixar a atualização pela metade
================================================================

Quando o computador e o GitHub mudam as mesmas linhas, `git pull --rebase` para no meio: o repositório
fica fora do ramo, com marcas de conflito dentro dos arquivos, e todo envio seguinte falha. Aqui a
atualização é desfeita na hora, e os commits e as mudanças deste computador continuam como estavam.

No Windows, o pull também para no meio quando outro programa (antivírus, por exemplo) está com um arquivo
aberto. Isso passa em instantes: desfaz, espera e tenta de novo, sem confundir com mudança nas mesmas linhas.
"""
from __future__ import annotations

import subprocess
import time
from collections.abc import Callable
from pathlib import Path


# O commit roda o Guardião e a bateria de testes (.githooks/pre-commit), que já levam
# mais de 3 minutos; os outros comandos do git continuam com o limite curto de quem chama.
LIMITE_COMMIT = 900
ESPERAS = (1, 2, 4)       # segundos entre as tentativas quando um arquivo está preso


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
    for espera in (*ESPERAS, None):
        p = git("pull", "--rebase", "--autostash", "-q", *destino)
        if p.returncode == 0:
            return
        erro, arquivos = (p.stderr or p.stdout).strip()[:200], []
        if pela_metade():
            arquivos = git("-c", "core.quotepath=false", "diff", "--name-only", "--diff-filter=U").stdout.splitlines()
            desfazer(git)
        elif "unable to unlink" not in erro:           # sem internet, sem ramo remoto: repetir não resolve
            raise RuntimeError("git pull: " + erro)
        if arquivos:
            raise RuntimeError(f"este computador e o GitHub mudaram as mesmas linhas de {', '.join(arquivos[:5])}. "
                               "Nada foi enviado nem perdido; peça ajuda ao Claude.")
        if espera:
            time.sleep(espera)
    raise RuntimeError(f"o Git não conseguiu terminar a atualização. Nada foi enviado nem perdido; tente de novo. Detalhe: {erro}")


def desfazer(git: Callable[..., subprocess.CompletedProcess]) -> None:
    """Desfaz a atualização; insiste, porque deixá-la pela metade bloqueia todos os envios seguintes."""
    for espera in (*ESPERAS, None):
        r = git("rebase", "--abort")
        if r.returncode == 0:
            return
        if espera:
            time.sleep(espera)
    raise RuntimeError("git rebase --abort: " + (r.stderr or r.stdout).strip()[:200])
