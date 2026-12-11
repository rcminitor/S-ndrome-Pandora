"""Leitura única do conjunto publicável: fonte + manifesto + PDF físico."""
from __future__ import annotations

from pathlib import Path

from guardiao_acervo import ler_json_js


def itens_ativos(painel: Path, raiz_pdfs: Path | None = None) -> list[dict]:
    """``raiz_pdfs`` é onde os PDFs existem de fato (o cofre); o site só guarda metadados."""
    painel = Path(painel).resolve()
    raiz = Path(raiz_pdfs).resolve() if raiz_pdfs else painel
    inventario = ler_json_js(painel / "dados_inventario.js", "DADOS_INVENTARIO")
    manifesto = ler_json_js(painel / "dados_pdfs.js", "DADOS_PDFS")
    autorizados = {
        str(item.get("arquivo", "")).replace("\\", "/")
        for item in manifesto
        if str(item.get("arquivo", "")).replace("\\", "/").startswith("PDF/")
    }
    ativos = []
    for item in inventario:
        arquivo = str(item.get("arquivo", "")).replace("\\", "/")
        caminho = (raiz / arquivo).resolve()
        if arquivo in autorizados and caminho.is_relative_to(raiz) and caminho.is_file():
            ativos.append(item)
    return ativos


def codigos_ativos(painel: Path, raiz_pdfs: Path | None = None) -> set[str]:
    return {str(item.get("codigo", "")).strip() for item in itens_ativos(painel, raiz_pdfs)}
