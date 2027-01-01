"""Recuperação local por afirmação. Encontrar um trecho não confirma o achado."""
from __future__ import annotations

import re
import sqlite3
from pathlib import Path, PurePosixPath
from urllib.parse import quote

import numpy as np
import checagens_texto as ct
from checagens_texto import outra_obra

MAX_EVIDENCIAS = 12
MAX_AFIRMACOES = 12


def normalizar(texto):
    return ct._sem_acento(str(texto)).casefold().strip()


def caminho(texto):
    return str(texto or "").replace("\\", "/").split("|")[0].strip()


def _parece_referencias(texto: str) -> bool:
    """Detecta páginas/trechos que são apenas lista de referências bibliográficas."""
    t = (texto or "").strip()
    if not t:
        return False
    if re.match(r"^(references|refer[êe]ncias|bibliography)\b", t, re.I):
        return True
    anos = len(re.findall(r"\b(?:19|20)\d{2}[a-z]?\b", t))
    dois_ou_pags = len(re.findall(r"\b(?:doi:|pp?\.\s*\d+|\d+\s*:\s*\d+[–-]\d+|et\s+al\.)", t, re.I))
    return anos >= 4 and dois_ou_pags >= 3


def url_pdf(item):
    """Só páginas físicas recuperadas de PDF; nunca a página sintética do Markdown."""
    rel = caminho(item.get("caminho_relativo"))
    partes = PurePosixPath(rel).parts
    pagina = item.get("pagina")
    if (not partes or partes[0] != "PDF" or ".." in partes or ":" in rel
            or not rel.lower().endswith(".pdf") or not isinstance(pagina, int) or pagina < 1):
        return ""
    return "http://127.0.0.1:8765/pdf?id=" + quote("acervo:" + rel[4:], safe="") + f"#page={pagina}"


# Código do inventário: #51, N92, S1, M4. Letra solta só vale com N, S ou M e sem hífen antes (Cortex-M4 não é fonte).
RE_CODIGO = re.compile(r"#\s*([NSM]?\d+)\b|(?<![\w-])([NSM]\d+)\b", re.I)


def codigos(texto):
    return {(m[0] or m[1]).upper() for m in RE_CODIGO.findall(texto or "")}


def citacoes(texto):
    # Grupos parentéticos, inclusive várias obras separadas por ponto e vírgula.
    pares = []
    for bloco in re.findall(r"\(([^()]+)\)", texto):
        for m in re.finditer(r"(?:^|;)\s*([^,\d]+),\s*((?:19|20)\d{2})([a-z]?)", bloco, re.I):
            autor = re.split(r";|\s+(?:et\s+al\.?|e|and|&)\s*", m[1], maxsplit=1, flags=re.I)[0]
            pares.append((autor.strip(), m[2] + m[3]))
    # "Segundo Lima (2026)": a palavra que abre a frase não é o autor.
    for m in re.finditer(r"\b(?!(?:Segundo|Conforme|Consoante|Para|Como|Já|Em|No|Na|Por|Assim|Enquanto|Também)\s)([A-ZÀ-Ý][A-Za-zÀ-ÿ'’-]+)(?:\s+et\s+al\.?|(?:,?\s+(?:e\s+|and\s+|&\s+)?[A-ZÀ-Ý][A-Za-zÀ-ÿ'’-]+)*)?\s*\(((?:19|20)\d{2}[a-z]?)(?:,\s*pp?\.\s*[\d–\-, ]+)?\)", texto):
        pares.append((m[1], m[2]))
    return list(dict.fromkeys(pares))


RE_OURO = re.compile(r"^\s*- \[[ xX]\]\s*\*\*\d+\.\s*`#?([NSM]?\d+)`", re.M)
# Empurrão na ordem, somado à semelhança (bge-m3: o primeiro lugar e o décimo ficam a uns 0,08 um do outro).
BONUS_LIDA, BONUS_OURO = 0.06, 0.04
FOLGA = 0.07                  # abaixo disso do melhor trecho, a fonte já é de outro assunto


def lista_ouro(vault_dir) -> set[str]:
    """Códigos da nota "Lista Ouro" do cofre, a leitura prioritária da qualificação. Sem a nota, conjunto vazio."""
    notas = sorted((Path(vault_dir) / "Notas").glob("Lista Ouro*.md"))
    return {c.upper() for n in notas for c in RE_OURO.findall(n.read_text(encoding="utf-8", errors="replace"))}


def codigo_da_traducao(arquivo, mapa) -> str:
    """Código da fonte de um "… — tradução.pdf" (o nome pode vir cortado); "" se não for tradução ou houver dúvida."""
    nome, sufixo, _ = str(arquivo).lower().rpartition(" — tradução.pdf")
    if not sufixo:
        return ""
    achados = [mapa[nome + ".pdf"]] if nome + ".pdf" in mapa else [f for k, f in mapa.items() if k.startswith(nome.strip())]
    return str(achados[0]["codigo"]) if len(achados) == 1 else ""


def melhores_fontes(trechos, lidas, ouro, limite, melhor):
    """Uma página por fonte, na ordem de quem ajuda mais: o assunto primeiro, com empurrão para a fonte que ele
    já leu e para a Lista Ouro. `trechos` vem do mais ao menos parecido; `melhor` é a semelhança do primeiro da
    busca toda. O trecho com `traducao` só conta para a semelhança: a pergunta é em português, mas a página que
    ele pode citar é a do original. Cada fonte sai com a `situacao` escrita."""
    semelhanca, fontes = {}, {}
    for t in trechos:
        cod = str(t.get("codigo") or "").upper()
        if not cod or _parece_referencias(t["texto"]):
            continue
        semelhanca.setdefault(cod, t["score"])
        if cod not in fontes and not t.get("traducao"):
            situacao = [f"fonte #{cod}, {t.get('titulo_artigo') or t.get('abnt') or 'sem título'}"]
            fontes[cod] = dict(t, lida=cod in lidas, situacao="; ".join(situacao + ["Lista Ouro"] * (cod in ouro)))
    ordem = sorted(((semelhanca[c] + BONUS_LIDA * (c in lidas) + BONUS_OURO * (c in ouro), c)
                    for c in fontes if semelhanca[c] >= melhor - FOLGA), reverse=True)
    return [fontes[c] for _, c in ordem[:limite]]


def recuperar(texto, anexados, db_path, fontes, embedding, limite=MAX_EVIDENCIAS, obras=None):
    """`obras`: citações do capítulo com o título do .bib; evita trazer outra obra de mesmo autor e ano."""
    avisos = []
    if not Path(db_path).is_file():
        return list(anexados), ["Busca automática indisponível: índice ausente; conteúdo sem evidência permanece NÃO CONFIRMADO."]
    try:
        conn = sqlite3.connect(Path(db_path).resolve().as_uri() + "?mode=ro", uri=True)
        try:
            rows = conn.execute("""SELECT c.id, d.arquivo, d.caminho_relativo, d.categoria,
                c.pagina, c.texto, c.embedding FROM chunks c JOIN documentos d ON d.id=c.doc_id
                WHERE d.categoria IN ('PDF', 'Fichamento') ORDER BY c.id""").fetchall()
        finally:
            conn.close()
    except sqlite3.Error:
        return list(anexados), ["Busca automática indisponível: erro ao ler índice; conteúdo sem evidência permanece NÃO CONFIRMADO."]

    por_pdf = {caminho(f.get("pdf_rel")).casefold(): f for f in fontes.values() if f.get("pdf_rel")}
    itens, vetores = [], []
    for ident, arquivo, rel, cat, pag, conteudo, blob in rows:
        cod = re.match(r"^([NSM]?\d+)\s", arquivo, re.I)
        fonte = por_pdf.get(caminho(rel).casefold(), {}) if cat == "PDF" else fontes.get(cod[1].upper(), {}) if cod else {}
        itens.append(dict(id=ident, arquivo=arquivo, caminho_relativo=caminho(rel), categoria=cat,
                          pagina=pag, texto=conteudo, codigo=fonte.get("codigo", cod[1].upper() if cod else ""),
                          titulo_artigo=fonte.get("titulo", ""), procedencia=fonte.get("procedencia", "")))
        vetores.append(blob)

    termos_itens = [ct._termos(item['texto']) for item in itens]
    # Vetoriza os embeddings uma única vez por dimensão para evitar 12k loops Python por frase.
    blocos_np: dict[int, tuple[list[int], np.ndarray]] = {}
    por_dim: dict[int, tuple[list[int], list[np.ndarray]]] = {}
    for i, blob in enumerate(vetores):
        if blob:
            v = np.frombuffer(blob, dtype=np.float32)
            dim = int(v.shape[0])
            if dim not in por_dim:
                por_dim[dim] = ([], [])
            por_dim[dim][0].append(i)
            por_dim[dim][1].append(v)
    for dim, (idxs, vecs) in por_dim.items():
        blocos_np[dim] = (idxs, np.vstack(vecs))

    unidades = [f for _, f in ct.frases(texto)] or [texto]
    if len(unidades) > MAX_AFIRMACOES:
        avisos.append(f"Busca limitada às primeiras {MAX_AFIRMACOES} afirmações; divida o texto para conferir o restante.")
    grupos = []
    falha_semantica = False
    for frase in unidades[:MAX_AFIRMACOES]:
        citados = codigos(frase)
        for autor, ano in citacoes(frase):
            candidatos = [f for f in fontes.values()
                          if normalizar(re.split(r"[,;]", f.get("abnt", ""))[0]) == normalizar(autor)
                          and str(f.get("ano", "")) == ano]
            outras = [f for f in candidatos if outra_obra(autor, ano, f, obras)]
            if outras:
                candidatos = [f for f in candidatos if f not in outras]
                avisos.append(f"Citação {autor}, {ano}: não é " + ", ".join(f"#{f['codigo']}" for f in outras)
                              + "; mesmo autor e ano, mas o título no .bib é outro.")
            if not candidatos:
                avisos.append(f"Citação {autor}, {ano}: correspondência exata ausente; NÃO CONFIRMADO.")
            if len(candidatos) > 1:
                avisos.append(f"Citação {autor}, {ano}: mais de uma obra candidata; confira qual foi citada.")
            citados.update(str(f["codigo"]).upper() for f in candidatos)
        termos = ct._termos(frase)
        scores = [0.0] * len(itens)
        if not falha_semantica:
            try:
                q = np.asarray(embedding(frase), dtype=np.float32)
                par = blocos_np.get(int(q.shape[0]))
                if par:
                    idxs, matriz = par
                    prod = matriz @ q
                    for pos, val in zip(idxs, prod.tolist()):
                        scores[pos] = float(val)
            except Exception:
                falha_semantica = True
                avisos.append("Busca semântica bge-m3 indisponível; usei correspondências exatas e termos-chave. Recuperação parcial.")
        def selecionar(codigo=None):
            candidatos = []
            for i, item in enumerate(itens):
                if codigo and str(item["codigo"]).upper() != codigo:
                    continue
                comuns = len(termos & termos_itens[i])
                if not comuns and scores[i] < 0.35:
                    continue
                # Prioriza o PDF original (página física citável) sobre nota derivada (fichamento).
                fonte = fontes.get(str(item["codigo"]).upper(), {})
                if fonte.get("nao_citar") and not codigo:   # só aparece se ele mesmo citar, nunca como sugestão
                    continue
                conferido =(item["categoria"] == "Fichamento" and item["procedencia"] == "✔️"
                             and fonte.get("status") == "fichamento concluido")
                prioridade = 2 if item["categoria"] == "PDF" else 1 if conferido else 0
                penalidade_ref = 0.35 if (item["categoria"] == "PDF" and _parece_referencias(item["texto"])) else 0.0
                candidatos.append((prioridade, scores[i] + min(comuns, 10) / 50 - penalidade_ref, i))
            candidatos.sort(reverse=True)
            # Uma página original e um fichamento por obra/afirmação, quando disponíveis.
            selecionados, categorias = [], set()
            for _, score, i in candidatos:
                cat = itens[i]["categoria"]
                if cat in categorias:
                    continue
                categorias.add(cat)
                selecionados.append(dict(itens[i], score=score))
            return selecionados[:2]
        if citados:
            for codigo in sorted(citados):
                grupo = selecionar(codigo)
                if not grupo:
                    avisos.append(f"#{codigo}: nenhum trecho pertinente recuperado; NÃO CONFIRMADO.")
                grupos.append(grupo)
        else:
            grupos.append(selecionar())

    # Intercala obras/afirmações para que a primeira não consuma todo o orçamento.
    candidatos = [g[n] for n in range(2) for g in grupos if len(g) > n]
    # Preserva anexos, mas reserva espaço para fontes novas mesmo com dossiê cheio.
    candidatos = list(anexados[:4]) + candidatos + list(anexados[4:])
    resultado, vistos = [], set()
    for item in candidatos:
        chave = (caminho(item.get("caminho_relativo") or item.get("arquivo")).casefold(),
                 item.get("pagina"), item.get("texto"))
        if chave not in vistos:
            vistos.add(chave)
            resultado.append(item)
    if len(resultado) > limite:
        avisos.append(f"Recuperação limitada a {limite} trechos; outras evidências ficaram fora desta análise.")
    resultado = resultado[:limite]
    avisos.append("Busca automática recupera candidatos; só o conteúdo sustentado pelas evidências pode ser confirmado.")
    return resultado, list(dict.fromkeys(avisos))
