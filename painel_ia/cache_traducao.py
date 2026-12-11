# -*- coding: utf-8 -*-
"""Tradução de trechos com cache: Etapa 1 (GPU) compartilhada pelo painel e pelo lote noturno.

Mesma máquina do tradutor de artigos (glossário, proteção, checagem de números/siglas/sentido,
nova tentativa com alerta). O cache é chaveado por versão da checagem + modelo + glossário + texto,
então mudar o glossário refaz só o que é traduzido de novo."""

import hashlib
import json

from config import BASE_DIR

CACHE = BASE_DIR / "cache_traducao_trechos.json"
VERSAO = "checagem-v3"


def ler_cache() -> dict:
    try:
        return json.loads(CACHE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def gravar_cache(cache: dict) -> None:
    tmp = CACHE.with_suffix(".tmp")
    tmp.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
    tmp.replace(CACHE)


def chave(texto: str) -> str:
    from traduzir_artigo import MODELO
    from traduzir_lote import ler_glossario
    return hashlib.sha256(f"{VERSAO}\n{MODELO}\n{ler_glossario()}\n{texto}".encode("utf-8")).hexdigest()


def traduzir(texto: str, cache: dict | None = None) -> tuple[str, list[str], bool]:
    """Devolve (tradução, alertas, veio_do_cache). Grava no cache ao traduzir."""
    from traduzir_artigo import SISTEMA_EXTRA, pares_glossario, traduzir_bloco
    from traduzir_lote import ler_glossario, montar_sistema
    cache = ler_cache() if cache is None else cache
    k = chave(texto)
    if k in cache:
        return cache[k]["t"], cache[k]["alertas"], True
    sistema = montar_sistema(ler_glossario()) + SISTEMA_EXTRA
    glos = pares_glossario()
    trad, alertas = traduzir_bloco(texto, sistema, glos)
    if alertas:
        trad2, al2 = traduzir_bloco(texto, sistema, glos,
                                    "\n\nATENÇÃO, corrija na nova tradução: " + "; ".join(alertas))
        if len(al2) < len(alertas):
            trad, alertas = trad2, al2
    cache = ler_cache() | cache  # outra execução pode ter gravado no meio tempo
    cache[k] = {"t": trad, "alertas": alertas}
    gravar_cache(cache)
    return trad, alertas, False


def guardar_revisado(texto: str, traducao: str) -> None:
    cache = ler_cache()
    cache[chave(texto)] = {"t": traducao, "alertas": [], "origem": "revisado"}
    gravar_cache(cache)
