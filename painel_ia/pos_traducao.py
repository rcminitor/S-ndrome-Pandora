# -*- coding: utf-8 -*-
"""Etapa determinística depois da tradução na GPU (sem modelo, sem custo de placa).

1. corrigir(): troca formas erradas conhecidas pelas do glossário validado
   (linhas "! errado => certo" em scripts_gpu/glossario_traducao.txt).
2. separar_referencias(): a lista de referências não vai ao modelo; fica no original.
3. avisos_ingles(): aponta trechos em que sobrou inglês no meio do português.

Criado em 11/12/2026 após o teste com a carta do escore de Brier (M3).
"""
from __future__ import annotations

import re
from pathlib import Path

GLOSSARIO = Path(__file__).resolve().parent.parent / "scripts_gpu" / "glossario_traducao.txt"

_TITULO_REFS = re.compile(
    r"^\s*(references|references and notes|bibliography|literature cited|works cited)\s*:?\s*$",
    re.IGNORECASE | re.MULTILINE,
)
# palavras-função do inglês que não deveriam aparecer num texto em português
_PALAVRAS_EN = re.compile(
    r"\b(the|and|neither|nor|which|whereas|however|therefore|of|with|that|this|these|those|"
    r"is|are|was|were|has|have|been|from|into|than|not|but|or)\b",
    re.IGNORECASE,
)


def termos_do_glossario(caminho: Path = GLOSSARIO) -> list[str]:
    """Linhas 'origem = destino' (vão ao modelo). Ignora comentários (#) e correções (!)."""
    if not caminho.exists():
        return []
    linhas = [l.strip() for l in caminho.read_text(encoding="utf-8").splitlines()]
    return [l for l in linhas if l and not l.startswith(("#", "!"))]


def carregar_correcoes(caminho: Path = GLOSSARIO) -> list[tuple[str, str]]:
    if not caminho.exists():
        return []
    pares = []
    for linha in caminho.read_text(encoding="utf-8").splitlines():
        linha = linha.strip()
        if linha.startswith("!") and "=>" in linha:
            errado, certo = (p.strip() for p in linha[1:].split("=>", 1))
            if errado:
                pares.append((errado, certo))
    # mais longas primeiro, para "pontuação de Brier" ganhar de "pontuação"
    return sorted(pares, key=lambda p: -len(p[0]))


def _mesma_caixa(modelo: str, novo: str) -> str:
    if modelo[:1].isupper() and novo[:1].islower():
        return novo[:1].upper() + novo[1:]
    return novo


def corrigir(texto: str, correcoes: list[tuple[str, str]] | None = None) -> str:
    if correcoes is None:
        correcoes = carregar_correcoes()
    for errado, certo in correcoes:
        padrao = re.compile(r"(?<!\w)" + re.escape(errado) + r"(?!\w)", re.IGNORECASE)
        texto = padrao.sub(lambda m: _mesma_caixa(m.group(0), certo), texto)
    return texto


def separar_referencias(texto: str) -> tuple[str, str | None]:
    """Corta no ÚLTIMO título de referências que esteja na segunda metade do texto."""
    achados = [m for m in _TITULO_REFS.finditer(texto) if m.start() > len(texto) * 0.5]
    if not achados:
        return texto, None
    m = achados[-1]
    return texto[: m.start()].rstrip(), texto[m.start():].strip()


# [1] ... | 1. Autor, ... | Autor, A. B. ... (1997) (autor-data, ex.: JRSS-B) | Ð (1998) (mesmo autor)
_INICIO_REF = re.compile(
    r"^\s*\[\d+\]\s|^\s*\d+\.\s+[A-Z][a-zA-Z'\- ]+,"
    r"|^\s*[A-Z][\w'\-]+(?: [A-Z][\w'\-]+)*, (?:[A-Z]\.\s?)+.{0,200}?\((?:1[89]|20)\d{2}[a-z]?\)"
    r"|^\s*[Ð—–]+\s*\((?:1[89]|20)\d{2}"
    # Sobrenome, X., Sobrenome, Y.: Título ... (2010) (Springer)
    r"|^\s*[A-Z][\w'\-]+(?: [A-Z][\w'\-]+)*, (?:[A-Z]\.\s?){1,3}(?:,|:)"
    # A. Sobrenome, B. Sobrenome. ... 2008. (JMLR); exige ano na linha
    r"|^\s*(?:[A-Z]\.\s?){1,3}[A-Z][\w'\-]+(?: [IVX]+)?(?:,|\.| and).*\b(?:1[89]|20)\d{2}[a-z]?\b"
    # Sobrenome, Nome, ... 2015. (ICML/NeurIPS); só vale já dentro de uma lista de referências
    r"|^\s*[A-Z][\w'\-]+, [A-Z][\w.'\-]*.*\b(?:1[89]|20)\d{2}[a-z]?(?:\.|\s*$)"
)
_FIM_ABREV = re.compile(r"\b[A-Z]\.\s*$|,\s*$")
_CABECALHO = re.compile(r"^\f?\s*(?:\d{1,4}\s+\S.{0,80}|\S.{0,80}\s\d{1,4})\s*$")  # cabeçalho corrido com nº de página
_FIM_REF = re.compile(r"\b(1[89]|20)\d{2}\b.*\.\s*$|^\s*doi:", re.IGNORECASE)


def segmentar(texto: str) -> list[tuple[str, str]]:
    """Divide em [('corpo'|'refs', texto)], na ordem. Cada lista de referências (após um título
    'References') fica num segmento 'refs', que não vai ao modelo. Serve para PDFs com várias
    cartas/artigos, cada um com sua lista."""
    segs: list[tuple[str, list[str]]] = [("corpo", [])]
    em_refs = False
    aberta = False  # entrada de referência ainda sem fechar (quebra de linha do PDF)
    linhas = texto.splitlines()
    for i, linha in enumerate(linhas):
        if _TITULO_REFS.match(linha):
            segs.append(("refs", [linha]))
            em_refs, aberta = True, False
            continue
        if em_refs:
            if not linha.strip() or _CABECALHO.match(linha):
                segs[-1][1].append(linha)  # linha em branco ou cabeçalho de página no meio da lista
                continue
            # até 3 linhas seguintes: nº de página + título corrido podem separar duas referências
            seguintes = [l for l in linhas[i + 1:i + 8] if l.strip()][:3]
            if (_INICIO_REF.match(linha) or aberta or linha.strip().lower().startswith("doi:")
                    or (len(linha.strip()) < 90 and any(_INICIO_REF.match(l) for l in seguintes))):
                segs[-1][1].append(linha)
                # "J. R." no fim da linha é abreviatura de periódico quebrada, não fim de entrada.
                aberta = not _FIM_REF.search(linha) or bool(_FIM_ABREV.search(linha))
                continue
            em_refs = False
            segs.append(("corpo", []))
        segs[-1][1].append(linha)
    saida = [(tipo, "\n".join(ls).strip()) for tipo, ls in segs if "\n".join(ls).strip()]
    # Sobra curta no fim do documento logo após uma lista, cheia de anos: é o resto da lista
    # (colunas do PDF embaralhadas, visto no Hoffman e Gelman 2014).
    if len(saida) >= 2 and saida[-2][0] == "refs" and saida[-1][0] == "corpo":
        resto = saida[-1][1]
        if len(resto) < 2000 and len(re.findall(r"\b(?:1[89]|20)\d{2}\b", resto)) >= max(3, len(resto) // 250):
            saida[-2:] = [("refs", saida[-2][1] + "\n" + resto)]
    return saida


def avisos_ingles(texto: str, minimo: int = 2) -> list[str]:
    """Linhas com 'minimo' ou mais palavras-função do inglês (excluídos os termos mantidos em inglês)."""
    mantidos = [t.split("=", 1)[1].strip() for t in termos_do_glossario() if "=" in t]
    avisos = []
    for linha in texto.splitlines():
        limpa = linha
        for termo in mantidos:
            limpa = re.sub(re.escape(termo), " ", limpa, flags=re.IGNORECASE)
        achadas = _PALAVRAS_EN.findall(limpa)
        if len(achadas) >= minimo or any(a.lower() in ("neither", "nor", "whereas") for a in achadas):
            trecho = linha.strip()
            avisos.append((trecho[:160] + "…") if len(trecho) > 160 else trecho)
    return avisos
