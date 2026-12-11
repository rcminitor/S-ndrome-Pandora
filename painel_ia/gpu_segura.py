# -*- coding: utf-8 -*-
"""Guarda da placa de vídeo: a RTX 5060 Ti (16 GB) também alimenta o monitor.

Regras: uma carga pesada por vez (Marker OU Ollama), folga mínima de VRAM para o monitor,
e parada imediata se a GPU falhar ou esquentar demais.
"""
import subprocess
import time

import psutil

TOTAL_MB = 16311
FOLGA_MONITOR_MB = 2500      # sempre livre para o Windows/monitor
LIMITE_USO_OLLAMA_MB = TOTAL_MB - FOLGA_MONITOR_MB
LIMITE_USO_MARKER_MB = 12000
LIVRE_ANTES_MARKER_MB = 1500  # uso máximo permitido ANTES de iniciar uma carga pesada
TEMP_MAX_C = 83
MEMORIA_LIVRE_MIN_GB = 6.0   # RAM disponível + paginação livre; em 11/12/2026 o Windows ficou sem memória virtual (evento 10:26)


class GpuInsegura(RuntimeError):
    pass


def ler() -> tuple[int, int]:
    """(memória usada em MB, temperatura em °C). Levanta GpuInsegura se a GPU não responder."""
    try:
        r = subprocess.run(["nvidia-smi", "--query-gpu=memory.used,temperature.gpu", "--format=csv,noheader,nounits"],
                           capture_output=True, text=True, timeout=15)
    except Exception as exc:
        raise GpuInsegura(f"nvidia-smi não respondeu: {exc}")
    if r.returncode != 0 or "lost" in (r.stdout + r.stderr).lower():
        raise GpuInsegura("GPU não responde (" + (r.stdout + r.stderr).strip()[:120] + "). Reinicie o computador.")
    usado, temp = (int(float(x)) for x in r.stdout.strip().split(","))
    return usado, temp


def verificar_memoria() -> None:
    livre = (psutil.virtual_memory().available + psutil.swap_memory().free) / 2**30
    if livre < MEMORIA_LIVRE_MIN_GB:
        raise GpuInsegura(f"memória do computador quase esgotada ({livre:.1f} GB livres, mínimo {MEMORIA_LIVRE_MIN_GB}): "
                          "parando antes que o Windows trave.")


def verificar(limite_uso_mb: int) -> None:
    """Aborta antes que a placa ou a memória do computador passem do limite."""
    verificar_memoria()
    usado, temp = ler()
    if usado > limite_uso_mb:
        raise GpuInsegura(f"VRAM em {usado} MB (limite {limite_uso_mb} MB): parando para proteger o monitor.")
    if temp > TEMP_MAX_C:
        raise GpuInsegura(f"GPU a {temp} °C (limite {TEMP_MAX_C}): parando para esfriar.")


def esperar_vram_livre(max_uso_mb: int = LIVRE_ANTES_MARKER_MB, espera_s: int = 90) -> None:
    """Espera a VRAM esvaziar (modelo descarregado) antes de iniciar a próxima carga pesada."""
    fim = time.time() + espera_s
    while True:
        usado, _ = ler()
        if usado <= max_uso_mb:
            return
        if time.time() > fim:
            raise GpuInsegura(f"VRAM não liberou: {usado} MB em uso (preciso de até {max_uso_mb} MB).")
        time.sleep(3)
