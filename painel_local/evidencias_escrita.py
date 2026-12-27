"""Notas privadas do caderno de escrita, com backlinks para a fonte e para a seção."""
import hashlib
import json
import re
import threading
from pathlib import Path
from uuid import UUID

from flask import Blueprint, jsonify, request

DESTINOS = ("Artigo 3", "Artigo 1", "Artigo 2", "Qualificação", "Tese")
TRAVA = threading.Lock()


def resumo(dados):
    return hashlib.sha256(dados).hexdigest()


def chave_secao(manuscrito, secao):
    chave = json.dumps([manuscrito.casefold(), secao.casefold()], ensure_ascii=False)
    nome = re.sub(r"[^\w -]+", " ", secao).strip()[:42] or "Seção"
    return nome + " - " + resumo(chave.encode())[:12]


def salvar(cofre, dados):
    if not isinstance(dados, dict):
        raise ValueError("Informe uma evidência.")
    try:
        identificador = str(UUID(dados["id"]))
    except (KeyError, TypeError, AttributeError, ValueError):
        raise ValueError("Identificador de evidência inválido.") from None
    campos = {}
    for campo in ("codigo", "destino", "secao", "manuscrito", "afirmacao", "local", "limite"):
        valor = dados.get(campo, "")
        if not isinstance(valor, str) or len(valor) > 20000 or (campo != "manuscrito" and not valor.strip()):
            raise ValueError("Confira o campo " + campo + ".")
        campos[campo] = valor.strip()
    destino, secao, manuscrito = (campos[k] for k in ("destino", "secao", "manuscrito"))
    if destino not in DESTINOS:
        raise ValueError("Entrega desconhecida.")
    if not cofre.ativo:
        raise OSError("Cofre indisponível.")
    fontes = [f for f in cofre.todas() if f["codigo"] == campos["codigo"]]
    if len(fontes) != 1:
        raise ValueError("O código precisa identificar uma única nota em Fontes no cofre.")
    fonte = fontes[0]["nota"].relative_to(cofre.raiz).with_suffix("").as_posix()
    pasta = cofre.notas / "Caderno de escrita"
    indice = pasta / destino / (chave_secao(manuscrito, secao) + ".md")
    arquivo = pasta / "Evidências" / (identificador + ".md")
    link_secao = indice.relative_to(cofre.raiz).with_suffix("").as_posix()
    meta = {k: campos[k] for k in ("codigo", "destino", "manuscrito", "secao")}
    nota = "---\n" + "".join(k + ": " + json.dumps(v, ensure_ascii=False) + "\n" for k,v in meta.items()) + "---\n"
    nota += f"\nFonte: [[{fonte}]]\n\nSeção do manuscrito: [[{link_secao}]]\n"
    for campo, titulo in (("afirmacao","Afirmação"), ("local","Página, tabela ou figura"), ("limite","Limite da evidência")):
        nota += f"\n## {titulo}\n\n{campos[campo]}\n"
    conteudo = nota.encode("utf-8")
    with TRAVA:
        atual = arquivo.read_bytes() if arquivo.exists() else None
        if atual != conteudo and dados.get("versao", "") != (resumo(atual) if atual is not None else ""):
            raise FileExistsError("A nota mudou no cofre. Confira as duas versões antes de editar.")
        indice.parent.mkdir(parents=True, exist_ok=True)
        if not indice.exists():
            temporario = indice.with_suffix(".tmp")
            temporario.write_text(f"# {secao}\n\n{destino} · {manuscrito or destino}\n\nConsulte os backlinks desta nota para ver as evidências vinculadas.\n", encoding="utf-8")
            temporario.replace(indice)
        if atual != conteudo:
            arquivo.parent.mkdir(parents=True, exist_ok=True)
            temporario = arquivo.with_suffix(".tmp")
            temporario.write_bytes(conteudo)
            temporario.replace(arquivo)
    return {"ok": True, "versao": resumo(conteudo), "nota": arquivo.relative_to(cofre.raiz).as_posix()}


def rotas(cofre):
    bp = Blueprint("evidencias_escrita", __name__)

    @bp.get("/api/escrita/evidencia")
    def disponibilidade():
        return jsonify({"disponivel": cofre.ativo})

    @bp.post("/api/escrita/evidencia")
    def gravar():
        try:
            return jsonify(salvar(cofre, request.get_json()))
        except FileExistsError as erro:
            return jsonify(erro=str(erro)), 409
        except ValueError as erro:
            return jsonify(erro=str(erro)), 400
        except OSError:
            return jsonify(erro="Não foi possível gravar no cofre."), 503

    return bp
