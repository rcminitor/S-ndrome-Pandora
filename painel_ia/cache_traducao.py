# -*- coding: utf-8 -*-
"""Tradução de trechos com cache: Etapa 1 (GPU) compartilhada pelo painel e pelo lote noturno.

Mesma máquina do tradutor de artigos (glossário, proteção, checagem de números/siglas/sentido,
nova tentativa com alerta). O cache é chaveado por versão da checagem + modelo + glossário + texto,
então mudar o glossário refaz só o que é traduzido de novo."""

import hashlib
import json
import re

from config import BASE_DIR

CACHE = BASE_DIR / "cache_traducao_trechos.json"
VERSAO = "checagem-v5-validacao"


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


MARCA = "[Tabela, colunas alinhadas]"
_CELULA = re.compile(r"\S(?:.*?\S)?(?= {3,}|$)")


def _rotulos(tabela: str) -> list[str]:
    vistos = []
    for linha in tabela.splitlines():
        for m in _CELULA.finditer(linha):
            c = m.group()
            if re.search(r"[A-Za-zÀ-ú]{2}", c) and c not in vistos:
                vistos.append(c)
    return vistos


def _traduzir_tabela(tabela: str, sistema: str, glos) -> tuple[str, list[str]]:
    """Traduz só as células com palavras, numa chamada só; números e espaços ficam.

    Cada célula traduzida ocupa a largura da original (preenchida com espaços);
    se ficar maior, a linha cresce mas a separação de 3+ espaços se mantém."""
    from traduzir_artigo import traduzir_bloco
    rot = _rotulos(tabela)
    if not rot:
        return tabela, []
    entrada = "\n".join(f"{i + 1}. {r}" for i, r in enumerate(rot))
    trad, alertas = traduzir_bloco(entrada, sistema, glos,
        "\n\nSão rótulos de células de uma tabela. Traduza cada linha numerada, "
        "na mesma ordem e numeração, uma por linha, sem acrescentar nada.")
    mapa = {}
    for linha in trad.splitlines():
        m = re.match(r"\s*(\d+)[.)]\s*(.+)", linha)
        if m and 1 <= int(m.group(1)) <= len(rot):
            mapa[rot[int(m.group(1)) - 1]] = m.group(2).strip()
    if len(mapa) < len(rot):
        return tabela, ["tabela: rótulos não traduzidos por completo; mantido o original"]
    linhas = []
    for linha in tabela.splitlines():
        partes, pos, sobra = [], 0, 0
        for m in _CELULA.finditer(linha):
            c = m.group()
            novo = mapa.get(c, c)
            vao = linha[pos:m.start()]
            if sobra and pos:  # o rótulo anterior cresceu: desconta do vão, mantendo 3 espaços
                corte = min(sobra, max(0, len(vao) - 3))
                vao, sobra = vao[corte:], sobra - corte
            partes.append(vao + novo.ljust(len(c)))
            sobra += max(0, len(novo) - len(c))
            pos = m.end()
        linhas.append(("".join(partes) + linha[pos:]).rstrip())
    return "\n".join(linhas), alertas


def _traduzir_texto(texto: str, sistema: str, glos) -> tuple[str, list[str]]:
    """Prosa pelo tradutor normal (com nova tentativa); tabelas pelos rótulos."""
    from traduzir_artigo import traduzir_bloco
    saida, todos = [], []
    for parte in texto.split("\n\n"):
        if parte.startswith(MARCA):
            tab, al = _traduzir_tabela(parte[len(MARCA):].strip("\n"), sistema, glos)
            saida.append(f"{MARCA}\n{tab}")
        else:
            tab, al = traduzir_bloco(parte, sistema, glos)
            if al:
                t2, a2 = traduzir_bloco(parte, sistema, glos,
                                        "\n\nATENÇÃO, corrija na nova tradução: " + "; ".join(al))
                if len(a2) < len(al):
                    tab, al = t2, a2
            saida.append(tab)
        todos += al
    return "\n\n".join(saida), todos


def traduzir(texto: str, cache: dict | None = None) -> tuple[str, list[str], bool]:
    """Devolve (tradução, alertas, veio_do_cache). Grava no cache ao traduzir."""
    from traduzir_artigo import SISTEMA_EXTRA, pares_glossario
    from traduzir_lote import ler_glossario, montar_sistema
    cache = ler_cache() if cache is None else cache
    k = chave(texto)
    if k in cache:
        return cache[k]["t"], cache[k]["alertas"], True
    sistema = montar_sistema(ler_glossario()) + SISTEMA_EXTRA
    glos = pares_glossario()
    trad, alertas = _traduzir_texto(texto, sistema, glos)
    cache = ler_cache() | cache  # outra execução pode ter gravado no meio tempo
    cache[k] = {"t": trad, "alertas": alertas}
    gravar_cache(cache)
    return trad, alertas, False


def guardar_revisado(texto: str, traducao: str) -> None:
    cache = ler_cache()
    cache[chave(texto)] = {"t": traducao, "alertas": [], "origem": "revisado"}
    gravar_cache(cache)
