# -*- coding: utf-8 -*-
"""Correção determinística depois da tradução na GPU (sem modelo, sem custo de placa).

corrigir(): troca formas erradas conhecidas pelas do glossário validado
(linhas "! errado => certo" em scripts_gpu/glossario_traducao.txt). Usado por traduzir_artigo.py.

Criado em 11/12/2026 após o teste com a carta do escore de Brier (M3).
"""
from __future__ import annotations

import re
from pathlib import Path

GLOSSARIO = Path(__file__).resolve().parent.parent / "scripts_gpu" / "glossario_traducao.txt"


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
