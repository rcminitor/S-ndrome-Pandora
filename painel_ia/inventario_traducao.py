# -*- coding: utf-8 -*-
"""Inventário das referências (PDFs do cofre) para a tradução: idioma e situação.

Só leitura. Usa as mesmas regras do traduzir_artigo.py (listar, ja_em_portugues, _estado.json).
Grava Traducoes_GPU\\00_Inventario_idiomas.csv e mostra o resumo.

Uso: python inventario_traducao.py
"""
import csv
import sys
from argparse import Namespace

from indexar import extrair_paginas_pdf
from traduzir_artigo import ESTADO, SAIDA, arquivo_ao_lado, ja_em_portugues, ler_estado, listar
from config import VAULT_DIR


def main() -> int:
    est = ler_estado()
    pdfs = listar(Namespace(arquivo=[], pasta=None))
    linhas = []
    for pdf in pdfs:
        try:
            pag = extrair_paginas_pdf(pdf)
        except Exception as exc:
            pag, erro = [], str(exc)[:80]
        else:
            erro = ""
        texto = " ".join(t for _, t in pag[:3])
        if est.get(pdf.stem, {}).get("estado") == "português":  # marcado (às vezes à mão) no _estado.json
            idioma = "português"
        elif not pag:
            idioma = "sem texto (escaneado?)"
        elif ja_em_portugues(texto):
            idioma = "português"
        else:
            idioma = "inglês/outro"
        e = est.get(pdf.stem, {})
        linhas.append({
            "pasta": pdf.parent.relative_to(VAULT_DIR).as_posix(),
            "arquivo": pdf.name,
            "idioma": idioma,
            "estado": e.get("estado", "pendente"),
            "alertas": e.get("alertas", ""),
            "traducao_ao_lado": "sim" if arquivo_ao_lado(pdf).exists() else "não",
            "erro": erro,
        })
    SAIDA.mkdir(exist_ok=True)
    destino = SAIDA / "00_Inventario_idiomas.csv"
    with destino.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(linhas[0]), delimiter=";")
        w.writeheader()
        w.writerows(linhas)
    from collections import Counter
    print(f"{len(linhas)} PDFs em {VAULT_DIR / 'PDF'}")
    print("idioma:", dict(Counter(l["idioma"] for l in linhas)))
    en = [l for l in linhas if l["idioma"] == "inglês/outro"]
    print("inglês por estado:", dict(Counter(l["estado"] for l in en)))
    print("inglês com .traducao.md ao lado:", sum(l["traducao_ao_lado"] == "sim" for l in en))
    print("Inventário:", destino)
    return 0


if __name__ == "__main__":
    sys.exit(main())
