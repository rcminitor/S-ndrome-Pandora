"""Traduções em PDF (Google Drive) dos artigos do acervo.

Lê `dados_traducoes.js` (raiz do repo), que guarda só o nome de cada PDF e o ID do
arquivo traduzido no Drive privado do Romulo. Nenhum texto de artigo passa por aqui:
o painel só mostra um link que abre a tradução no Drive.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

ARQUIVO = "dados_traducoes.js"
VARIAVEL = "window.DADOS_TRADUCOES ="
_ID_DRIVE = re.compile(r"^[A-Za-z0-9_-]{20,}$")


def url_drive(file_id: str | None) -> str | None:
    """Link de leitura de um arquivo do Drive; nada se o ID não tiver a forma de um ID do Drive."""
    if file_id and _ID_DRIVE.match(file_id):
        return f"https://drive.google.com/file/d/{file_id}/view"
    return None


def carregar(raiz: Path) -> dict[str, str]:
    """Mapa nome do PDF (sem .pdf) -> link da tradução no Drive. Vazio se o arquivo faltar ou estiver quebrado."""
    arq = Path(raiz) / ARQUIVO
    try:
        texto = arq.read_text(encoding="utf-8-sig")
        dados = json.loads(texto[texto.index(VARIAVEL) + len(VARIAVEL):].strip().removesuffix(";"))
    except (OSError, ValueError):
        return {}
    mapa = {}
    for item in dados.get("itens", []):
        url = url_drive(item.get("traducao"))
        if url and item.get("nome"):
            mapa[item["nome"]] = url
    # Cópia EuropePMC vinculada à mesma fonte 51 pelo pesquisador.
    original = "tony-buffington-et-al-2014-from-fus-to-pandora-syndrome"
    copia = "01_Buffington_2014_FUS_to_Pandora_copia_EuropePMC"
    if original in mapa:
        mapa.setdefault(copia, mapa[original])
    return mapa
