"""Exportador da aba "Leitura" (apoio à leitura) a partir do cofre Obsidian.

Lê somente a nota ``Notas/Guia de leitura — qualificação e artigos.md`` do cofre
(sem alterá-la) e gera ``dados_leitura.js`` com ``window.DADOS_LEITURA = {...}``.

Regra de direitos autorais:
- ``dados_leitura.js`` (publicado no GitHub Pages) NUNCA contém os trechos de
  parágrafos dos artigos — apenas página do PDF, página impressa (se houver),
  temas e a marca ``resultado_numerico``.
- Os trechos iniciais dos parágrafos são servidos exclusivamente sob demanda
  pela rota local do Painel de Estudo (``/api/leitura/trechos``), lendo direto
  do cofre no computador do pesquisador.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import unicodedata
from datetime import datetime
from pathlib import Path

NOTA_RELATIVA = Path("Notas") / "Guia de leitura — qualificação e artigos.md"
CABECALHO = (
    "// Gerado pelo Painel de Estudo (painel_local/leitura_guiada.py) a partir de "
    "Notas\\Guia de leitura — qualificação e artigos.md do cofre.\n"
)


class ErroLeituraGuiada(ValueError):
    """Lançado quando a nota do guia não existe ou mudou de formato."""


def _slug_arquivo(caminho: str) -> str:
    nome = Path(caminho).stem
    norm = unicodedata.normalize("NFKD", nome).encode("ascii", "ignore").decode("ascii")
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", norm).strip("-").lower()
    return slug[:48] or "sem-codigo"


def _secao_h2(texto: str, prefixo: str) -> str:
    m = re.search(
        rf"(?ims)^##\s+{re.escape(prefixo)}[^\n]*\n(.*?)(?=^##\s+|\Z)",
        texto,
    )
    if not m:
        raise ErroLeituraGuiada(
            f"Formato inesperado na nota do guia: seção '## {prefixo}...' não encontrada."
        )
    return m.group(1).strip()


def _extrair_temas(texto: str) -> list[dict[str, str]]:
    m = re.search(r"(?m)^\*\*Temas:\*\*\s*(.+)$", texto)
    if not m:
        raise ErroLeituraGuiada("Linha '**Temas:**' não encontrada na nota do guia.")
    temas: list[dict[str, str]] = []
    for parte in m.group(1).split("·"):
        parte = parte.strip()
        achou = re.match(r"^(T\d+)\s+(.+)$", parte)
        if achou:
            temas.append({"id": achou.group(1), "nome": achou.group(2).strip()})
    if not temas:
        raise ErroLeituraGuiada("Nenhum tema (T1–T12) pôde ser extraído da nota do guia.")
    return temas


def _extrair_destinos(texto: str) -> list[dict[str, str]]:
    m = re.search(r"(?m)^\*\*Siglas dos destinos:\*\*\s*(.+)$", texto)
    if not m:
        raise ErroLeituraGuiada("Linha '**Siglas dos destinos:**' não encontrada na nota do guia.")
    destinos: list[dict[str, str]] = []
    for parte in m.group(1).rstrip(".").split(";"):
        parte = parte.strip()
        achou = re.match(r"^(Q|A\d+)\s*=\s*(.+)$", parte)
        if achou:
            destinos.append({"id": achou.group(1), "nome": achou.group(2).strip()})
    if not destinos:
        raise ErroLeituraGuiada("Nenhuma sigla de destino pôde ser extraída da nota do guia.")
    return destinos


def _linhas_tabela(secao: str) -> list[list[str]]:
    linhas: list[list[str]] = []
    for linha in secao.splitlines():
        s = linha.strip()
        if not s.startswith("|") or not s.endswith("|"):
            continue
        celulas = [c.strip() for c in s[1:-1].split("|")]
        if all(re.fullmatch(r":?-{2,}:?", c or "") for c in celulas):
            continue
        linhas.append(celulas)
    return linhas


def _norm_chave(texto: str) -> str:
    norm = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^a-z0-9]+", " ", norm.casefold()).strip()


def _extrair_ordem_grupo_a(secao2: str) -> tuple[dict[str, dict], dict[tuple[str, str], dict]]:
    """Lê a tabela da seção 2 e devolve mapas por fichamento e por (autor_ano, prefixo_titulo)."""
    linhas = _linhas_tabela(secao2)
    if len(linhas) < 2:
        raise ErroLeituraGuiada("Tabela da seção 2 ('Ler inteiro — ordem sugerida') vazia ou ausente.")
    cab = [c.casefold() for c in linhas[0]]
    if "ordem" not in cab[0]:
        raise ErroLeituraGuiada(f"Cabeçalho inesperado na seção 2: {linhas[0]}")
    por_fichamento: dict[str, dict] = {}
    por_artigo: dict[tuple[str, str], dict] = {}
    for celulas in linhas[1:]:
        if len(celulas) < 6:
            raise ErroLeituraGuiada(f"Linha incompleta na tabela da seção 2: {celulas}")
        try:
            ordem = int(celulas[0])
        except ValueError as exc:
            raise ErroLeituraGuiada(f"Ordem inválida na seção 2: {celulas[0]!r}") from exc
        destinos = [d.strip() for d in celulas[2].split(",") if d.strip() and d.strip() != "—"]
        motivo = celulas[3].strip()
        m_fich = re.search(r"\[\[([^\]]+)\]\]", celulas[5])
        fichamento = m_fich.group(1).strip() if m_fich else ""
        info = {
            "ordem": ordem,
            "destinos": destinos,
            "motivo": motivo,
        }
        if fichamento:
            por_fichamento[fichamento] = info
        m_art = re.match(r"^(.*?\((?:\d{4}|\?)\))\s+—\s+\*?(.+?)\*?\s*$", celulas[1])
        if m_art:
            autor_ano = _norm_chave(m_art.group(1))
            tit_norm = _norm_chave(m_art.group(2))[:40]
            por_artigo[(autor_ano, tit_norm)] = info
    return por_fichamento, por_artigo


def _parse_paginas_por_tema(valor: str) -> list[dict]:
    saida: list[dict] = []
    for bloco in valor.split(";"):
        bloco = bloco.strip()
        if not bloco:
            continue
        m = re.match(r"^(T\d+)\s+p\.\s*(.+)$", bloco)
        if not m:
            raise ErroLeituraGuiada(f"Formato inesperado em 'Páginas por tema': {bloco!r}")
        tema = m.group(1)
        paginas: list[dict] = []
        for item in m.group(2).split(","):
            item = item.strip()
            if not item:
                continue
            mp = re.match(r"^(\d+)(?:\s*\(impr\.\s*([^)]+)\))?$", item)
            if not mp:
                raise ErroLeituraGuiada(f"Página inválida em 'Páginas por tema': {item!r}")
            reg: dict = {"pdf": int(mp.group(1))}
            if mp.group(2):
                reg["impressa"] = mp.group(2).strip()
            paginas.append(reg)
        saida.append({"tema": tema, "paginas": paginas})
    return saida


_PAT_H4 = re.compile(r"^####\s+(.*?)\((\d{4}|\?)\)\s+—\s+(.*?)\s+\(([^()]+)\)\s*$")
_PAT_PARAGRAFO = re.compile(
    r"^\s{2,}-\s+p\.\s*(\d+)(?:\s*\(impr\.\s*([^)]+)\))?\s*\[([^\]]*)\]"
    r"(?:\s*·\s*(traz resultado numérico))?:\s*\u201c(.*)\u201d\s*$"
)


def _extrair_fichas(
    secao4: str,
    ordem_a_fich: dict[str, dict],
    ordem_a_art: dict[tuple[str, str], dict],
) -> tuple[list[dict], dict[str, list[dict]]]:
    """Extrai os 149 PDFs (sem texto de parágrafos) e separadamente os trechos locais."""
    pdfs: list[dict] = []
    trechos_por_chave: dict[str, list[dict]] = {}
    grupo_atual = ""
    grupos_vistos: set[str] = set()

    linhas = secao4.splitlines()
    i = 0
    while i < len(linhas):
        linha = linhas[i]
        m_g = re.match(r"^###\s+Grupo\s+([ABCD])\b", linha)
        if m_g:
            grupo_atual = m_g.group(1)
            grupos_vistos.add(grupo_atual)
            i += 1
            continue

        if linha.startswith("#### "):
            if not grupo_atual:
                raise ErroLeituraGuiada(f"Ficha encontrada antes de cabeçalho de grupo: {linha}")
            m_h4 = _PAT_H4.match(linha)
            if not m_h4:
                raise ErroLeituraGuiada(f"Cabeçalho de ficha fora do padrão esperado: {linha}")
            autor = m_h4.group(1).strip()
            ano = m_h4.group(2).strip()
            titulo = m_h4.group(3).strip()
            codigo_bruto = m_h4.group(4).strip()
            codigo = "" if codigo_bruto == "—" else codigo_bruto

            i += 1
            arquivo = ""
            paginas_pdf: int | None = None
            fichamento = ""
            motivo = ""
            destinos: list[str] = []
            paginas_por_tema: list[dict] = []
            paragrafos_pub: list[dict] = []
            paragrafos_loc: list[dict] = []
            aviso = ""
            citado_por: int | None = None

            while i < len(linhas) and not linhas[i].startswith(("#### ", "### ", "## ")):
                sub = linhas[i]
                if sub.startswith("- **Arquivo:**"):
                    m_arq = re.search(r"`([^`]+)`", sub)
                    if not m_arq:
                        raise ErroLeituraGuiada(f"Campo Arquivo sem caminho em crases: {sub}")
                    arquivo = m_arq.group(1).strip().replace("\\", "/")
                    m_pg = re.search(r"·\s*(\d+)\s*p\.\s*do\s*PDF", sub)
                    if m_pg:
                        paginas_pdf = int(m_pg.group(1))
                elif sub.startswith("- **Fichamento:**"):
                    m_f = re.search(r"\[\[([^\]]+)\]\]", sub)
                    if m_f:
                        fichamento = m_f.group(1).strip()
                elif sub.startswith("- **Citado por "):
                    m_c = re.match(r"- \*\*Citado por (\d+) PDFs? do acervo", sub)
                    if m_c:
                        citado_por = int(m_c.group(1))
                elif sub.startswith("- **Por que ler inteiro:**"):
                    motivo = sub.split(":**", 1)[1].strip()
                elif sub.startswith("- **Serve a:**"):
                    val = sub.split(":**", 1)[1].strip()
                    if val and val != "—":
                        destinos = [d.strip() for d in val.split(",") if d.strip() and d.strip() != "—"]
                elif sub.startswith("- **Páginas por tema:**"):
                    val = sub.split(":**", 1)[1].strip()
                    if val and val != "—":
                        paginas_por_tema = _parse_paginas_por_tema(val)
                elif sub.startswith("- ⚠️"):
                    aviso = sub[2:].strip()
                elif sub.startswith("    - p."):
                    m_p = _PAT_PARAGRAFO.match(sub)
                    if not m_p:
                        raise ErroLeituraGuiada(
                            f"Linha de parágrafo fora do padrão esperado em {codigo_bruto}: {sub[:100]}"
                        )
                    idx = len(paragrafos_pub)
                    pg_pdf = int(m_p.group(1))
                    pg_impr = m_p.group(2).strip() if m_p.group(2) else None
                    temas_p = [t.strip() for t in m_p.group(3).split(",") if t.strip()]
                    res_num = bool(m_p.group(4))
                    trecho = m_p.group(5).strip()

                    pub_item: dict = {
                        "indice": idx,
                        "pdf": pg_pdf,
                        "temas": temas_p,
                        "resultado_numerico": res_num,
                    }
                    if pg_impr is not None:
                        pub_item["impressa"] = pg_impr
                    paragrafos_pub.append(pub_item)

                    loc_item = dict(pub_item)
                    loc_item["trecho"] = trecho
                    paragrafos_loc.append(loc_item)
                i += 1

            if not arquivo:
                raise ErroLeituraGuiada(f"Ficha sem campo Arquivo: {linha}")

            chave = codigo if codigo else _slug_arquivo(arquivo)
            ordem: int | None = None
            if grupo_atual == "A":
                info_a = ordem_a_fich.get(fichamento) if fichamento else None
                if not info_a:
                    chave_art = (_norm_chave(f"{autor} ({ano})"), _norm_chave(titulo)[:40])
                    info_a = ordem_a_art.get(chave_art)
                if not info_a:
                    raise ErroLeituraGuiada(
                        f"Artigo do Grupo A ({codigo_bruto}, {autor} ({ano}), fichamento {fichamento!r}) "
                        "não encontrado na tabela da seção 2."
                    )
                ordem = info_a["ordem"]
                if not motivo:
                    motivo = info_a["motivo"]

            item: dict = {
                "codigo": codigo,
                "chave": chave,
                "autor": autor,
                "ano": ano,
                "titulo": titulo,
                "grupo": grupo_atual,
                "destinos": destinos,
                "arquivo": arquivo,
                "fichamento": fichamento,
                "paginas_por_tema": paginas_por_tema,
                "paragrafos": paragrafos_pub,
            }
            if paginas_pdf is not None:
                item["paginas_pdf"] = paginas_pdf
            if ordem is not None:
                item["ordem"] = ordem
            if motivo:
                item["motivo"] = motivo
            if aviso:
                item["aviso"] = aviso
            if citado_por is not None:
                item["citado_por"] = citado_por

            pdfs.append(item)
            if paragrafos_loc:
                trechos_por_chave[chave] = paragrafos_loc
            continue

        i += 1

    if grupos_vistos != {"A", "B", "C", "D"}:
        raise ErroLeituraGuiada(
            f"Grupos incompletos na seção 4 (esperado A, B, C, D; encontrado {sorted(grupos_vistos)})."
        )
    if not pdfs:
        raise ErroLeituraGuiada("Nenhum PDF encontrado na seção 4 da nota do guia.")

    qtd_a = sum(1 for p in pdfs if p["grupo"] == "A")
    esperado_a = max(len(ordem_a_fich), len(ordem_a_art))
    if qtd_a != esperado_a:
        raise ErroLeituraGuiada(
            f"Divergência no Grupo A: seção 2 tem {esperado_a} artigos e seção 4 tem {qtd_a}."
        )
    return pdfs, trechos_por_chave


def _extrair_referencias_faltantes(secao5: str) -> list[dict]:
    linhas = _linhas_tabela(secao5)
    if len(linhas) < 2:
        raise ErroLeituraGuiada("Tabela da seção 5 ('Referências que faltam') vazia ou ausente.")
    saida: list[dict] = []
    for celulas in linhas[1:]:
        if len(celulas) < 5:
            raise ErroLeituraGuiada(f"Linha incompleta na tabela da seção 5: {celulas}")
        try:
            citada_por = int(celulas[0])
        except ValueError as exc:
            raise ErroLeituraGuiada(f"Contagem inválida na seção 5: {celulas[0]!r}") from exc
        saida.append({
            "citada_por": citada_por,
            "referencia": celulas[1],
            "quem_cita": celulas[2],
            "uso_provavel": celulas[3],
            "obs": celulas[4],
        })
    return saida


def _extrair_lacunas(secao6: str) -> list[dict]:
    linhas = _linhas_tabela(secao6)
    if len(linhas) < 2:
        raise ErroLeituraGuiada("Tabela da seção 6 ('Lacunas') vazia ou ausente.")
    saida: list[dict] = []
    for celulas in linhas[1:]:
        if len(celulas) < 4:
            raise ErroLeituraGuiada(f"Linha incompleta na tabela da seção 6: {celulas}")
        string_busca = celulas[3].strip()
        if string_busca.startswith("`") and string_busca.endswith("`"):
            string_busca = string_busca[1:-1].strip()
        saida.append({
            "destino": celulas[0],
            "assunto": celulas[1],
            "situacao": celulas[2],
            "string_busca": string_busca,
        })
    return saida


_PAT_ARTIGO_DESTINO = re.compile(r"^(.*?)\s*\((\d{4}|\?)\)\s+—\s+\*(.*?)\*\s*\(([^()]+)\)\s*$")


def _extrair_por_destino(secao3: str, destinos: list[dict], pdfs: list[dict]) -> list[dict]:
    """Seção 3: uma tabela por destino (qualificação e artigos), com artigo, grupo e só os temas e
    páginas que servem àquele destino. Cada linha é ligada à ficha do PDF pelo código."""
    por_nome = {_norm_chave(d["nome"]): d["id"] for d in destinos}
    chaves = {p["codigo"]: p["chave"] for p in pdfs if p.get("codigo")}
    blocos = re.split(r"(?m)^###\s+", secao3)[1:]
    if not blocos:
        raise ErroLeituraGuiada("Seção 3 ('Por destino') sem subtítulos ### por destino.")
    saida: list[dict] = []
    for bloco in blocos:
        titulo, _, corpo = bloco.partition("\n")
        destino = por_nome.get(_norm_chave(titulo.strip()))
        if not destino:
            raise ErroLeituraGuiada(f"Destino da seção 3 não está nas siglas dos destinos: {titulo.strip()!r}")
        linhas = _linhas_tabela(corpo)
        if len(linhas) < 2 or [c.casefold() for c in linhas[0][:3]] != ["artigo", "grupo", "temas e páginas"]:
            raise ErroLeituraGuiada(f"Tabela da seção 3 vazia ou com cabeçalho inesperado em {titulo.strip()!r}.")
        itens: list[dict] = []
        for celulas in linhas[1:]:
            m = _PAT_ARTIGO_DESTINO.match(celulas[0])
            if not m or len(celulas) < 3:
                raise ErroLeituraGuiada(f"Linha fora do padrão na seção 3 ({titulo.strip()}): {celulas[0][:90]!r}")
            codigo = m.group(4).strip()
            temas: list[dict] = []
            for parte in celulas[2].split(";"):
                mt = re.match(r"^\s*(T\d+):\s*p\.\s*([\d,\s]+)$", parte)
                if not mt:
                    raise ErroLeituraGuiada(f"Temas fora do padrão na seção 3 ({codigo}): {parte!r}")
                temas.append({"tema": mt.group(1), "paginas": [int(x) for x in re.findall(r"\d+", mt.group(2))]})
            itens.append({
                "codigo": codigo, "chave": chaves.get(codigo, ""), "autor": m.group(1).strip(),
                "ano": m.group(2), "titulo": m.group(3).strip(), "grupo": celulas[1].strip(), "temas": temas,
            })
        saida.append({"destino": destino, "itens": itens})
    return saida


def _extrair_resumo(secao1: str) -> dict:
    linhas = _linhas_tabela(secao1)
    if len(linhas) < 2:
        raise ErroLeituraGuiada("Tabela da seção 1 ('Resumo') vazia ou ausente.")
    grupos = []
    for c in linhas[1:]:
        if len(c) < 3:
            raise ErroLeituraGuiada(f"Linha incompleta no Resumo: {c}")
        grupos.append({"grupo": c[0], "quantos": c[1], "o_que_fazer": c[2]})
    m = re.search(r"(?m)^\*\*Lacunas que o acervo não cobre[^*]*\*\*\s*(.+)$", secao1)
    return {"grupos": grupos, "lacunas": m.group(1).strip() if m else ""}


def analisar_guia(cofre_dir: Path) -> tuple[dict, dict[str, list[dict]]]:
    """Lê a nota do guia e devolve (dados_publicaveis, trechos_locais_por_chave)."""
    caminho = Path(cofre_dir) / NOTA_RELATIVA
    if not caminho.is_file():
        raise ErroLeituraGuiada(f"Nota do guia de leitura não encontrada em: {caminho}")
    texto = caminho.read_text(encoding="utf-8")
    if not texto.strip():
        raise ErroLeituraGuiada(f"Nota do guia de leitura está vazia: {caminho}")

    temas = _extrair_temas(texto)
    destinos = _extrair_destinos(texto)
    secao1 = _secao_h2(texto, "1. Resumo")
    secao2 = _secao_h2(texto, "2. Ler inteiro")
    secao3 = _secao_h2(texto, "3. Por destino")
    secao4 = _secao_h2(texto, "4. Ficha de leitura")
    secao5 = _secao_h2(texto, "5. Referências que faltam")
    secao6 = _secao_h2(texto, "6. Lacunas")

    ordem_a_fich, ordem_a_art = _extrair_ordem_grupo_a(secao2)
    pdfs, trechos_locais = _extrair_fichas(secao4, ordem_a_fich, ordem_a_art)
    referencias_faltantes = _extrair_referencias_faltantes(secao5)
    lacunas = _extrair_lacunas(secao6)
    por_destino = _extrair_por_destino(secao3, destinos, pdfs)
    resumo = _extrair_resumo(secao1)

    dados = {
        "atualizado": datetime.now().isoformat(timespec="minutes"),
        "temas": temas,
        "destinos": destinos,
        "resumo": resumo,
        "por_destino": por_destino,
        "pdfs": pdfs,
        "referencias_faltantes": referencias_faltantes,
        "lacunas": lacunas,
    }
    return dados, trechos_locais


def ler_trechos_paragrafos(cofre_dir: Path) -> dict[str, list[dict]]:
    """Devolve os trechos de parágrafos a partir da nota local do cofre (nunca publicados)."""
    _, trechos = analisar_guia(cofre_dir)
    return trechos


def formatar_js(dados: dict) -> str:
    return CABECALHO + "window.DADOS_LEITURA = " + json.dumps(dados, ensure_ascii=False, indent=1) + ";\n"


def _hash_curto(conteudo: str) -> str:
    return hashlib.sha256(conteudo.encode("utf-8")).hexdigest()[:10]


def _atualizar_versao_index(painel_dir: Path, conteudo_js: str) -> None:
    index_path = Path(painel_dir) / "index.html"
    if not index_path.is_file():
        return
    html = index_path.read_text(encoding="utf-8")
    versao = _hash_curto(conteudo_js)
    novo_html = re.sub(
        r'(<script\s+src="dados_leitura\.js)(?:\?v=[^"]*)?("\s*></script>)',
        rf"\1?v={versao}\2",
        html,
    )
    if novo_html != html:
        tmp = index_path.with_name(index_path.name + ".leitura.tmp")
        tmp.write_text(novo_html, encoding="utf-8")
        tmp.replace(index_path)


def exportar(cofre_dir: Path, painel_dir: Path, escrever: bool = True) -> dict:
    dados, _ = analisar_guia(cofre_dir)
    js_path = Path(painel_dir) / "dados_leitura.js"
    novo = formatar_js(dados)

    if not escrever:
        return dados

    antigo = js_path.read_text(encoding="utf-8") if js_path.exists() else ""
    sem_data_novo = re.sub(r'"atualizado":\s*"[^"]*"', "", novo)
    sem_data_antigo = re.sub(r'"atualizado":\s*"[^"]*"', "", antigo)
    if sem_data_novo != sem_data_antigo:
        tmp = js_path.with_name(js_path.name + ".painel.tmp")
        tmp.write_text(novo, encoding="utf-8")
        tmp.replace(js_path)
        _atualizar_versao_index(painel_dir, novo)
    else:
        _atualizar_versao_index(painel_dir, antigo)
    return dados


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Exporta a nota de guia de leitura para dados_leitura.js")
    parser.add_argument("--cofre", required=True, type=Path, help="Raiz do cofre Obsidian")
    parser.add_argument(
        "--painel",
        type=Path,
        default=Path(__file__).resolve().parents[1],
        help="Raiz do repositório do painel",
    )
    parser.add_argument("--check", action="store_true", help="Valida sem escrever arquivos")
    args = parser.parse_args(argv)
    try:
        dados = exportar(args.cofre, args.painel, escrever=not args.check)
    except ErroLeituraGuiada as exc:
        print(f"ERRO [leitura_guiada]: {exc}")
        return 1
    grupos = {g: sum(1 for p in dados["pdfs"] if p["grupo"] == g) for g in ("A", "B", "C", "D")}
    modo = "conferencia" if args.check else "exportacao"
    print(
        f"Leitura guiada ({modo}): {len(dados['pdfs'])} PDFs "
        f"(A={grupos['A']}, B={grupos['B']}, C={grupos['C']}, D={grupos['D']}) | "
        f"{len(dados['referencias_faltantes'])} refs faltantes | "
        f"{len(dados['lacunas'])} lacunas"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
