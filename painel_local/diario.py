"""
Diário do Painel de Estudo
==========================

O painel roda sem janela (pythonw): um erro, ou a parada do programa, sumia sem deixar rastro.
Aqui ficam em _local/painel_estudo.log (fora do Git) os erros, a hora em que o painel ligou e como parou.

Parada forçada (Gerenciador de Tarefas, outro programa, PC desligado) não avisa o programa. Por isso
ele deixa um arquivo ".ligado", renovado a cada minuto: se na partida o arquivo ainda está lá, a
execução anterior parou sem aviso, e a data dele diz quando.
"""
from __future__ import annotations

import atexit
import faulthandler
import logging
import os
import sys
import threading
from datetime import datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path

ARQUIVO = Path(__file__).resolve().parents[1] / "_local" / "painel_estudo.log"
LOG = logging.getLogger("painel")
LOG.setLevel(logging.INFO)
_sinal: Path | None = None
_travamento = None


def iniciar(arquivo: Path = ARQUIVO) -> None:
    """Manda para o arquivo os avisos e erros do programa, das tarefas em segundo plano e do Flask."""
    arquivo.parent.mkdir(parents=True, exist_ok=True)
    em_arquivo = RotatingFileHandler(arquivo, maxBytes=500_000, backupCount=2, encoding="utf-8", delay=True)
    em_arquivo.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s", "%d/%m/%Y %H:%M:%S"))
    # Os pedidos comuns do navegador (INFO do werkzeug) não interessam; do próprio painel, tudo.
    em_arquivo.addFilter(lambda r: r.levelno >= logging.WARNING or r.name == LOG.name)
    logging.getLogger().addHandler(em_arquivo)
    if sys.stderr is not None:                       # com janela, continua aparecendo nela também
        na_janela = logging.StreamHandler()
        na_janela.setLevel(logging.WARNING)
        logging.getLogger().addHandler(na_janela)

    def no_programa(tipo, erro, rastro):
        if not issubclass(tipo, KeyboardInterrupt):
            LOG.critical("O painel parou por um erro", exc_info=(tipo, erro, rastro))

    def na_tarefa(args):
        if args.exc_type is not SystemExit:
            LOG.error("Erro em tarefa em segundo plano", exc_info=(args.exc_type, args.exc_value, args.exc_traceback))

    sys.excepthook, threading.excepthook = no_programa, na_tarefa


def ligou(arquivo: Path = ARQUIVO, intervalo: float = 60) -> None:
    """Chamar só quando esta cópia vai mesmo atender: registra a partida e como a anterior terminou."""
    global _sinal, _travamento
    sinal, travamento = arquivo.with_suffix(".ligado"), arquivo.with_suffix(".travamento")
    if travamento.exists() and travamento.stat().st_size:
        LOG.error("A execução anterior travou:\n%s", travamento.read_text(encoding="utf-8", errors="replace").strip())
    if sinal.exists():
        quando = datetime.fromtimestamp(sinal.stat().st_mtime)
        LOG.warning("A execução anterior (processo %s) parou sem aviso por volta de %s: PC desligado, programa encerrado "
                    "por fora ou travamento", sinal.read_text(encoding="utf-8").strip() or "?", f"{quando:%d/%m/%Y %H:%M}")
    _travamento = travamento.open("w", encoding="utf-8")
    faulthandler.enable(_travamento)
    sinal.write_text(str(os.getpid()), encoding="utf-8")
    _sinal = sinal
    LOG.info("Painel ligado (processo %s)", os.getpid())
    atexit.register(parou, "o programa terminou")

    def renovar():
        while not parada.wait(intervalo):
            try:
                os.utime(sinal)
            except OSError:
                pass                                 # OneDrive ou antivírus com o arquivo preso: tenta no próximo minuto
    parada = threading.Event()
    threading.Thread(target=renovar, daemon=True).start()


def parou(motivo: str) -> None:
    """Registra uma parada com aviso. A segunda chamada não faz nada."""
    global _sinal
    if _sinal is None:
        return
    LOG.info("Painel desligado: %s", motivo)
    _sinal.unlink(missing_ok=True)
    _sinal = None
