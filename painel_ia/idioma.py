# -*- coding: utf-8 -*-
"""Barreira contra chinês nas respostas do modelo local (o qwen3 às vezes solta uma palavra na língua dele).

A tradução recusa a resposta e tenta de novo (traduzir_artigo.py). Onde o texto aparece enquanto é escrito
(Tutor), não dá para refazer: o trecho é trocado por um aviso visível, para ninguém achar que nada faltou."""
import re

# ideogramas, kana, hangul e pontuação chinesa
ASIATICO = re.compile(r"[\u3000-\u30ff\u3400-\u9fff\uac00-\ud7af\uf900-\ufaff\uff00-\uffef]")
SO_PORTUGUES = "\n\nResponda só em português do Brasil: nunca use caracteres chineses."
REMOVIDO = "[trecho em chinês removido]"

# pontuação de largura dupla tem equivalente exato: troca em vez de remover
_PONTUACAO = {i: i - 0xFEE0 for i in range(0xFF01, 0xFF5F)} | {0x3000: " ", 0x3001: ",", 0x3002: "."}


def tem_chines(original: str, saida: str) -> bool:
    """Há caractere asiático que não veio do original (nome de autor em chinês, por exemplo, pode ficar)."""
    return bool(set(ASIATICO.findall(saida)) - set(ASIATICO.findall(original)))


class Limpador:
    """Tira o chinês pedaço a pedaço; uma palavra dividida em dois pedaços gera um aviso só."""

    def __init__(self, original: str = ""):
        self.permitidos = set(ASIATICO.findall(original))
        self.removendo = False

    def limpar(self, pedaco: str) -> str:
        saida = []
        for c in pedaco:
            if c not in self.permitidos:
                c = c.translate(_PONTUACAO)
                if ASIATICO.match(c):
                    if not self.removendo:
                        saida.append(REMOVIDO)
                    self.removendo = True
                    continue
            self.removendo = False
            saida.append(c)
        return "".join(saida)


def limpar(original: str, texto: str) -> str:
    return Limpador(original).limpar(texto)
