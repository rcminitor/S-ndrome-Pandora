"""Integra evidências existentes de leitura comentada, sem criar eventos ou datas."""
from collections import Counter
from pathlib import Path
import hashlib
import json
from datetime import datetime

from acervo_ativo import codigos_ativos
from leitura_comentada import _carregar_js, fora_do_guia, ler_comentarios


def _data_arquivo(caminho: Path) -> str:
    """Data de modificação do arquivo de registro; vazio se ele não existir."""
    try:
        return datetime.fromtimestamp(caminho.stat().st_mtime).date().isoformat()
    except OSError:
        return ""


def integrar(saida, cofre, site):
    guia = Path(site) / "dados_leitura.js"
    if not guia.exists():
        return []
    reserva = fora_do_guia(Path(site) / "dados_inventario.js")
    itens, avisos = ler_comentarios(cofre.raiz, _carregar_js(guia), reserva=reserva)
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
        origem = "Leitura/Leitura comentada IA/" + codigo + ".json"
        linha.update(ia_agentes_confirmada=True,
                     ia_agentes_origem=origem,
                     ia_agentes_data="",
                     ia_agentes_data_arquivo=_data_arquivo(Path(cofre.raiz) / origem),
                     ia_agentes_ressalvas=bool(item.get("nao_confirmado") or item.get("divergencias_fichamento")))
    return avisos


def integrar_fichamentos(saida, cofre, site):
    """Importa a auditoria local dos logs; nunca publica sessões ou transcrições."""
    arquivo = cofre.raiz / "Leitura" / "Registros agentes conferidos.json"
    if not arquivo.exists():
        return []
    dados = json.loads(arquivo.read_text(encoding="utf-8"))
    if dados.get("schema_version") != 1:
        raise ValueError("Versão desconhecida dos registros conferidos")
    registros = dados.get("registros", [])
    contagem = Counter(str(x.get("codigo", "")) for x in registros)
    ativos = codigos_ativos(site, cofre.raiz)
    avisos = []
    for item in registros:
        codigo = str(item.get("codigo", ""))
        linha = next((x for x in saida if x["codigo"] == codigo), None)
        if codigo not in ativos or linha is None or not linha.get("fichamento_confirmado"):
            continue
        ficha = cofre.raiz / "Fichamentos" / str(item.get("fichamento", ""))
        valido = (contagem[codigo] == 1 and item.get("confirmado") is True
                  and item.get("etapas_leitura") and item.get("resultados_leitura")
                  and len(item.get("transcript_sha256", "")) == 64
                  and ficha.parent == cofre.raiz / "Fichamentos" and ficha.is_file())
        if not valido or hashlib.sha256(ficha.read_bytes()).hexdigest() != item.get("fichamento_sha256"):
            avisos.append(f"{codigo}: evidência ausente, duplicada ou fichamento alterado")
            continue
        try:
            data = datetime.fromisoformat(item["data_registro"].replace("Z", "+00:00")).date().isoformat()
        except (KeyError, ValueError, TypeError):
            avisos.append(f"{codigo}: data do registro inválida")
            continue
        linha.update(ia_fichamento_confirmada=True, ia_fichamento_data_registro=data,
                     ia_fichamento_cobertura=item.get("paginas_declaradas") or "NÃO CONFIRMADO")
    return avisos
