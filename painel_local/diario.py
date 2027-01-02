"""
Diário do Painel de Estudo
==========================

O painel roda sem janela (pythonw): um erro, ou a parada do programa, sumia sem deixar rastro.
Aqui ficam em _local/painel_estudo.log (fora do Git) os erros, a hora em que o painel ligou e como parou.

Parada forçada (Gerenciador de Tarefas, outro programa, PC desligado) não avisa o programa. Por isso
ele deixa um arquivo ".ligado", renovado a cada minuto: se na partida o arquivo ainda está lá, a
execução anterior parou sem aviso, e a data dele diz quando. Se o Windows registrou que o PC foi desligado
nessa hora, a parada está explicada; se não, a página do painel avisa (PARADA, em /api/estado).
"""
from __future__ import annotations

import atexit
import ctypes
import faulthandler
import logging
import os
import subprocess
import sys
import threading
from datetime import datetime, timedelta, timezone
from logging.handlers import RotatingFileHandler
from pathlib import Path

ARQUIVO = Path(__file__).resolve().parents[1] / "_local" / "painel_estudo.log"
LOG = logging.getLogger("painel")
LOG.setLevel(logging.INFO)
_sinal: Path | None = None
_travamento = None
_ao_fechar = None
PARADA: dict = {}                                    # parada sem explicação da execução anterior, até ele ver o aviso


def pc_desligou(quando: datetime) -> bool:
    """O Windows registrou um desligamento normal perto dessa hora? Sem resposta, não: melhor avisar à toa."""
    de, ate = (f"{(quando + timedelta(minutes=m)).astimezone(timezone.utc):%Y-%m-%dT%H:%M:%S}.000Z" for m in (-2, 3))
    consulta = ("*[System[((EventID=1074 and Provider[@Name='User32']) or (EventID=6006 and Provider[@Name='EventLog']))"
                f" and TimeCreated[@SystemTime>='{de}' and @SystemTime<='{ate}']]]")
    try:
        r = subprocess.run(["wevtutil", "qe", "System", f"/q:{consulta}", "/c:1", "/f:xml"], capture_output=True, timeout=10,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.TimeoutExpired):
        return False
    return r.returncode == 0 and b"<Event" in r.stdout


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
    global _sinal, _travamento, _ao_fechar
    sinal, travamento = arquivo.with_suffix(".ligado"), arquivo.with_suffix(".travamento")
    PARADA.clear()
    travou = travamento.exists() and travamento.stat().st_size > 0
    if travou:
        LOG.error("A execução anterior travou:\n%s", travamento.read_text(encoding="utf-8", errors="replace").strip())
    if sinal.exists():
        quando = datetime.fromtimestamp(sinal.stat().st_mtime)
        processo, hora = sinal.read_text(encoding="utf-8").strip() or "?", f"{quando:%d/%m/%Y %H:%M}"
        if not travou and pc_desligou(quando):
            LOG.info("A execução anterior (processo %s) terminou por volta de %s, quando o PC foi desligado", processo, hora)
        else:
            LOG.warning("A execução anterior (processo %s) parou sem aviso por volta de %s: programa encerrado por fora, "
                        "travamento ou queda do PC", processo, hora)
            PARADA.update(quando=quando.isoformat(timespec="minutes"), travou=travou)
    _travamento = travamento.open("w", encoding="utf-8")
    faulthandler.enable(_travamento)
    sinal.write_text(str(os.getpid()), encoding="utf-8")
    _sinal = sinal
    LOG.info("Painel ligado (processo %s)", os.getpid())
    atexit.register(parou, "o programa terminou")
    if os.name == "nt":                              # fechar a janela do "Iniciar painel.bat" não passa pelo atexit
        @ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.c_uint)
        def ao_fechar(evento):
            if evento in (2, 5, 6):                  # janela fechada, sessão encerrada, PC desligando
                parou("a janela foi fechada ou o Windows encerrou a sessão")
            return 0                                 # segue o encerramento normal
        _ao_fechar = ao_fechar                       # sem esta referência, o Python descarta a função
        ctypes.windll.kernel32.SetConsoleCtrlHandler(_ao_fechar, 1)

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
