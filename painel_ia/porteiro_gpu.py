# -*- coding: utf-8 -*-
"""Porteiro único da GPU: decide, pelo custo, se uma tarefa pode usar a placa agora.

Regra do Romulo (11/12/2026):
  - só UMA tarefa grande por vez (Tutor, auditoria, tradução, dossiê, pré-banca, resumo de memória);
  - tarefas pequenas (reranker) podem rodar juntas entre si, desde que a soma não passe do
    orçamento de VRAM (o monitor também usa a RTX 5060 Ti).
Regra de 14/12/2026, depois de duas quedas da GPU em 13/12 com o qwen3:14b e o bge-m3 se
alternando na placa: enquanto houver uma tarefa grande, nenhuma pequena entra. Os embeddings
do bge-m3 rodam na CPU (num_gpu=0) e não passam mais por aqui.

Vale entre processos (Painel IA, painel local, tradução em lote, MCP pandora-gpu): cada
reserva é um arquivo em _reservas_gpu/; reservas de processos que morreram são descartadas.

Uso:
    from porteiro_gpu import reservar, GRANDE
    with reservar("tutor", GRANDE):
        ... chamada ao Ollama ...
"""
from __future__ import annotations

import contextlib
import json
import os
import sys
import threading
import time
from pathlib import Path

import psutil
import requests

import gpu_segura as gs

sys.path.append(str(Path(__file__).resolve().parents[1] / "scripts"))
from trava_sessao import raiz_principal  # noqa: E402

try:
    import msvcrt
except ImportError:          # fora do Windows (testes do GitHub): a mesma trava, com fcntl
    msvcrt = None
    import fcntl

# Custos estimados em MB de VRAM (qwen3:14b ~9,3 GB de pesos + contexto).
GRANDE = ("grande", 10500)
RERANKER = ("pequeno", 2500)   # bge-reranker-v2-m3 (CrossEncoder)
CONTEXTO_MB = 2200             # contexto de ~12 mil tokens + buffers, somado aos pesos de outro modelo

ORCAMENTO_MB = gs.LIMITE_USO_OLLAMA_MB     # total - folga do monitor
MODELO_GRANDE = os.environ.get("PANDORA_LLM_MODEL", "qwen3:14b")
OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/")

# A placa é uma só: a cópia de trabalho (worktree) usa a mesma fila da pasta principal.
DIR = raiz_principal() / "painel_ia" / "_reservas_gpu"
_TRAVA = DIR / ".trava"
_local = threading.local()


class GpuOcupada(RuntimeError):
    pass


def _travar(f) -> None:
    """Trava o arquivo sem esperar; OSError se outro processo já o tem."""
    if msvcrt:
        f.seek(0)
        msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
    else:
        fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)


def _destravar(f) -> None:
    if msvcrt:
        f.seek(0)
        msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
    else:
        fcntl.flock(f.fileno(), fcntl.LOCK_UN)


@contextlib.contextmanager
def _trava():
    """Trava curta entre processos, só para ler/gravar as reservas."""
    DIR.mkdir(exist_ok=True)
    f = open(_TRAVA, "a+b")
    try:
        while True:
            try:
                _travar(f)
                break
            except OSError:
                time.sleep(0.05)
        yield
    finally:
        try:
            _destravar(f)
        except OSError:
            pass
        f.close()


def _ativas() -> list[dict]:
    ativas = []
    for p in DIR.glob("*.json"):
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
            vivo = psutil.pid_exists(d["pid"])
        except Exception:
            vivo = False
        if not vivo:
            p.unlink(missing_ok=True)
            continue
        ativas.append(d)
    return ativas


def _grande_carregado(modelo: str = "") -> bool:
    """O modelo pedido (e não outro qualquer) já está na placa?"""
    try:
        r = requests.get(f"{OLLAMA_URL}/api/ps", timeout=3)
        return any(m.get("name", "").startswith(modelo or MODELO_GRANDE) for m in r.json().get("models", []))
    except Exception:
        return False


def classe_do_modelo(modelo: str) -> tuple[str, int]:
    """Custo do modelo pedido. GRANDE vale para o modelo padrão do projeto; outro modelo custa o
    tamanho dele no Ollama + contexto. Sem isso, um modelo de 13 GB entrava como se tivesse 10,5 GB."""
    if modelo == MODELO_GRANDE:
        return GRANDE
    try:
        r = requests.get(f"{OLLAMA_URL}/api/tags", timeout=3)
        for m in r.json().get("models", []):
            if m.get("name") in (modelo, f"{modelo}:latest"):
                return ("grande", int(m["size"]) // 2**20 + CONTEXTO_MB)
    except Exception:
        pass
    return GRANDE


def _motivo_recusa(tipo: str, custo: int, ativas: list[dict], modelo: str = "") -> str | None:
    """None se pode entrar; senão, o motivo."""
    gs.verificar_memoria()
    usado, temp = gs.ler()
    if temp > gs.TEMP_MAX_C:
        return f"GPU a {temp} °C (limite {gs.TEMP_MAX_C})"
    grandes = [a for a in ativas if a["tipo"] == "grande"]
    if tipo == "grande":
        if grandes:
            g = grandes[0]
            return f"já há uma tarefa grande na GPU: {g['nome']} (desde {g['inicio']})"
        extra = 0 if _grande_carregado(modelo) else custo
    else:
        if grandes:
            g = grandes[0]
            return f"tarefa grande na GPU ({g['nome']}, desde {g['inicio']}): tarefas pequenas esperam"
        # o que já está reservado pode ainda não aparecer no nvidia-smi
        reservado = sum(a["custo"] for a in ativas)
        extra = custo + max(0, reservado - usado)
    if usado + extra > ORCAMENTO_MB:
        return f"sem folga de VRAM: {usado} MB em uso + {extra} MB pedidos > orçamento {ORCAMENTO_MB} MB"
    return None


@contextlib.contextmanager
def reservar(nome: str, classe: tuple[str, int] = GRANDE, espera_s: int | None = None, modelo: str = ""):
    """Espera a vez na GPU (até espera_s) e libera ao sair. Levanta GpuOcupada se não der.
    `modelo`: informe quando não for o modelo padrão (com classe_do_modelo)."""
    tipo, custo = classe
    if custo > ORCAMENTO_MB:      # nunca vai caber: avisa já, em vez de esperar 10 minutos
        raise GpuOcupada(f"'{modelo or nome}' precisa de cerca de {custo} MB e o orçamento da placa é "
                         f"{ORCAMENTO_MB} MB (o monitor usa a mesma GPU). Use {MODELO_GRANDE} ou um modelo menor.")
    atual = getattr(_local, "classe", None)
    if atual is not None and (atual == "grande" or tipo == "pequeno"):
        # já dentro de uma reserva igual ou maior nesta thread (ex.: indexação inteira): não repete o custo
        yield
        return
    if espera_s is None:
        espera_s = 600 if tipo == "grande" else 120
    fim = time.time() + espera_s
    arq = DIR / f"{os.getpid()}_{threading.get_ident()}_{time.time_ns()}.json"
    while True:
        with _trava():
            ativas = _ativas()
            motivo = _motivo_recusa(tipo, custo, ativas, modelo)
            if motivo is None:
                arq.write_text(json.dumps({
                    "pid": os.getpid(), "nome": nome, "tipo": tipo, "custo": custo,
                    "inicio": time.strftime("%H:%M:%S"),
                }, ensure_ascii=False), encoding="utf-8")
                break
        if time.time() > fim:
            raise GpuOcupada(f"GPU ocupada para '{nome}': {motivo}. Tente de novo quando a outra tarefa terminar.")
        time.sleep(2)
    _local.classe = tipo
    if tipo == "grande":
        _manter_acordado(True)
    try:
        yield
    finally:
        if tipo == "grande":
            _manter_acordado(False)
        _local.classe = None
        arq.unlink(missing_ok=True)


# Pedido temporário ao Windows (SetThreadExecutionState): enquanto uma tarefa grande usa a GPU,
# o monitor não apaga e o PC não suspende. Em 13/12/2026 a placa caiu ("GPU is lost") no mesmo
# segundo em que o Windows apagou a tela por inatividade, com a GPU a ~95%. Vale só para a thread
# que reservou e o Windows desfaz sozinho se o processo terminar; a configuração global não muda.
_ES_CONTINUOUS, _ES_SYSTEM_REQUIRED, _ES_DISPLAY_REQUIRED = 0x80000000, 0x00000001, 0x00000002


def _manter_acordado(ligar: bool) -> None:
    try:
        import ctypes
        estado = _ES_CONTINUOUS | (_ES_SYSTEM_REQUIRED | _ES_DISPLAY_REQUIRED if ligar else 0)
        ctypes.windll.kernel32.SetThreadExecutionState(estado)
    except (AttributeError, OSError):  # fora do Windows: nada a fazer
        pass


def situacao() -> dict:
    """Para o /status: quem está usando a GPU agora."""
    with _trava():
        ativas = _ativas()
    try:
        usado, temp = gs.ler()
    except Exception:
        usado, temp = None, None
    return {"tarefas": ativas, "vram_usada_mb": usado, "orcamento_mb": ORCAMENTO_MB, "temperatura_c": temp}
