"""Integra evidências existentes de leitura comentada, sem criar eventos ou datas."""
from collections import Counter
from pathlib import Path

from acervo_ativo import codigos_ativos
from leitura_comentada import _carregar_js, ler_comentarios


def integrar(saida, cofre, site):
    guia = Path(site) / "dados_leitura.js"
    if not guia.exists():
        return []
    itens, avisos = ler_comentarios(cofre.raiz, _carregar_js(guia))
    ativos = codigos_ativos(site, cofre.raiz)
    fontes = {str(f["codigo"]): f for f in cofre.todas()}
    repetidos = Counter(str(i["codigo"]) for i in itens)
    for item in itens:
        codigo = str(item["codigo"])
        if repetidos[codigo] != 1:
            avisos.append(f"{codigo}: registros de agentes duplicados; integração suspensa")
            continue
        if codigo not in ativos or codigo not in fontes:
            continue
        if item.get("leitura_completa") is not True or not item.get("mapa_paginas") or not item.get("observacoes"):
            avisos.append(f"{codigo}: evidência de conclusão insuficiente")
            continue
        linha = next((x for x in saida if x["codigo"] == codigo), None)
        if linha is None:
            f = fontes[codigo]
            linha = dict(titulo=f["titulo"], codigo=codigo, status_cofre=f["status"],
                         pdf=Path(f["pdf"]).stem, ia_vezes=None, ia_inicio="", ia_fim="",
                         ia_status="", relevantes=None, traduzidos=None, referencias=None,
                         citadas=None, baixadas=None, eu_li="", eu_li_estado="nao_lido", eu_li_paginas="")
            saida.append(linha)
        linha.update(ia_agentes_confirmada=True,
                     ia_agentes_origem="Leitura/Leitura comentada IA/" + codigo + ".json",
                     ia_agentes_data="",
                     ia_agentes_ressalvas=bool(item.get("nao_confirmado") or item.get("divergencias_fichamento")))
    return avisos
