"""
Falhas das tarefas em segundo plano
===================================

O painel roda sem janela: um erro no backup, na fila ou no resumo semanal sumia sem ninguém ver.
Aqui a falha fica anotada até a mesma tarefa dar certo, e a página do painel mostra (/api/estado).
O erro completo vai para o diário (diario.py). A lista da página é só memória: ao religar o painel, as tarefas rodam de novo e anotam o que ainda falhar.
"""
from __future__ import annotations

import logging
from contextlib import contextmanager
from datetime import datetime

FALHAS: dict[str, dict] = {}


def anotar(tarefa: str, erro: str = "") -> None:
    """Guarda a falha da tarefa; sem erro, apaga a anotação anterior."""
    if erro:
        FALHAS[tarefa] = {"quando": datetime.now().isoformat(timespec="minutes"), "erro": erro[:300]}
    else:
        FALHAS.pop(tarefa, None)


@contextmanager
def vigiar(tarefa: str):
    """Roda a tarefa sem derrubar o painel e anota se ela falhou."""
    try:
        yield
    except Exception as e:
        anotar(tarefa, f"{type(e).__name__}: {e}")
        logging.getLogger("painel").exception("Falhou: %s", tarefa)
    else:
        anotar(tarefa)


def listar() -> list[dict]:
    return [{"tarefa": tarefa, **dados} for tarefa, dados in list(FALHAS.items())]
