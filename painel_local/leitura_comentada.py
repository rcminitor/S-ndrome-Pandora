"""
Leitura comentada pela IA — a IA leu o PDF inteiro de cada artigo do acervo e deixou, em
Leitura\\Leitura comentada IA\\<codigo>.json do cofre, a impressão, os pontos principais com
página, como usar e onde usar (destino Q/A1/A2/A3 e seção). Este módulo:

- confere cada JSON (campos obrigatórios, destinos e seções válidos, páginas dentro do PDF);
- escreve dados_leitura_comentada.js, que o passo 1 da aba Estudo lê;
- escreve ao lado de cada JSON uma nota .md legível no Obsidian.

É material de preparação: nenhum campo traz texto da qualificação, da tese ou dos artigos.
O guia de leitura (leitura_guiada.py, dados_leitura.js) não é tocado; daqui só se lê dele o
grupo, o arquivo e o número de páginas de cada PDF. Artigo que entrou no acervo depois do guia
sai sem grupo, com arquivo, autor e ano tirados do inventário (dados_inventario.js).
"""
from __future__ import annotations

import json
import re
import sys
from datetime import datetime
from pathlib import Path

CABECALHO = (
    "// Gerado pelo Painel de Estudo (painel_local/leitura_comentada.py) a partir de "
    "Leitura\\Leitura comentada IA\\ do cofre.\n"
)
PASTA = Path("Leitura") / "Leitura comentada IA"
DESTINOS = {"Q", "A1", "A2", "A3"}
SECOES = ["Introdução", "Revisão de literatura", "Metodologia", "Resultados", "Discussão", "Conclusão"]
RELEVANCIAS = {"alta", "média", "baixa"}
VALE_LER = {"inteiro", "partes", "agora não"}        # opcional: o que o SOS "Não sei se vale ler" diz fora do guia
# Nomes que a leitura feita na nuvem (N150–N176) usou para as mesmas seções.
SINONIMOS_SECAO = {"Método": "Metodologia", "Métodos": "Metodologia",
                   "Fundamentação": "Revisão de literatura", "Trabalhos relacionados": "Revisão de literatura"}
LISTAS = ("pontos_principais", "como_usar", "onde_usar", "cuidados", "dialoga_com",
          "divergencias_fichamento", "nao_confirmado")
DESTINO_NOME = {"Q": "Qualificação", "A1": "Artigo 1", "A2": "Artigo 2", "A3": "Artigo 3"}


class ErroLeituraComentada(ValueError):
    pass


def _carregar_js(arq: Path) -> dict:
    texto = arq.read_text(encoding="utf-8")
    return json.loads(texto[texto.index("{"): texto.rindex("}") + 1])


def _pagina_ok(p, total: int) -> bool:
    return isinstance(p, int) and 1 <= p <= max(total, 1)


def validar(item: dict, guia: dict | None) -> list[str]:
    """Problemas de um JSON. Lista vazia = pode publicar."""
    erros = []
    for campo in ("codigo", "referencia_curta", "titulo", "impressao", "relevancia"):
        if not str(item.get(campo, "")).strip():
            erros.append(f"campo vazio: {campo}")
    for campo in LISTAS:
        if not isinstance(item.get(campo, []), list):
            erros.append(f"{campo} não é lista")
    if item.get("relevancia") not in RELEVANCIAS:
        erros.append(f"relevância inválida: {item.get('relevancia')!r}")
    vale = item.get("vale_ler")
    if vale is not None and (not isinstance(vale, dict) or vale.get("decisao") not in VALE_LER):
        erros.append(f"vale_ler inválido: {vale!r}")
    total = int((guia or {}).get("paginas_pdf") or item.get("paginas_pdf") or 0)
    if not item.get("pontos_principais"):
        erros.append("sem pontos principais")
    for pt in item.get("pontos_principais", []):
        if not isinstance(pt, dict) or not str(pt.get("ponto", "")).strip():
            erros.append("ponto principal sem texto")
        elif pt.get("pagina_pdf") is not None and not _pagina_ok(pt.get("pagina_pdf"), total):
            erros.append(f"página fora do PDF: {pt.get('pagina_pdf')!r}")
    if not item.get("onde_usar") and item.get("relevancia") != "baixa":
        erros.append("sem onde usar")
    for uso in item.get("onde_usar", []):
        if not isinstance(uso, dict):
            erros.append("onde_usar com item inválido")
            continue
        if uso.get("destino") not in DESTINOS:
            erros.append(f"destino inválido: {uso.get('destino')!r}")
        if uso.get("secao") not in SECOES:
            erros.append(f"seção inválida: {uso.get('secao')!r}")
        for p in uso.get("paginas_pdf", []) or []:
            if not _pagina_ok(p, total):
                erros.append(f"página fora do PDF: {p!r}")
    return erros


def fora_do_guia(inventario: Path) -> dict[str, dict]:
    """Fichas do inventário com PDF, por código: reserva para o que o guia ainda não lista."""
    if not inventario.exists():
        return {}
    texto = inventario.read_text(encoding="utf-8")
    registros = json.loads(texto[texto.index("["): texto.rindex("]") + 1])
    return {str(r.get("codigo")): {"arquivo": r["arquivo"], "ano": r.get("ano", "")}
            for r in registros if r.get("arquivo")}


def normalizar(item: dict) -> None:
    """Acerta nomes de seção e relevância seguida de justificativa (que vai para as observações)."""
    for uso in item.get("onde_usar") or []:
        if isinstance(uso, dict) and uso.get("secao") in SINONIMOS_SECAO:
            uso["secao"] = SINONIMOS_SECAO[uso["secao"]]
    nivel, virgula, motivo = str(item.get("relevancia", "")).partition(", ")
    if virgula and nivel in RELEVANCIAS:
        item["relevancia"] = nivel
        item["observacoes"] = f"{item.get('observacoes', '')} Relevância {nivel}: {motivo}.".strip()


def ler_comentarios(cofre_dir: Path, guia: dict, reserva: dict | None = None) -> tuple[list[dict], list[str]]:
    """(itens válidos, avisos). Itens com problema ficam fora do site e entram nos avisos."""
    pasta = Path(cofre_dir) / PASTA
    por_codigo = {str(p.get("codigo")): p for p in guia.get("pdfs", [])}
    itens, avisos = [], []
    for arq in sorted(pasta.glob("*.json")):
        try:
            item = json.loads(arq.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            avisos.append(f"{arq.name}: JSON ilegível ({exc})")
            continue
        codigo = str(item.get("codigo", ""))
        g = por_codigo.get(codigo)
        if g is None and codigo in (reserva or {}):
            autor = re.sub(r"\s*\(\d{4}\w?\)\s*$", "", str(item.get("referencia_curta", "")))
            g = {**reserva[codigo], "autor": autor}
        if g is None:
            avisos.append(f"{arq.name}: código {item.get('codigo')!r} não está no guia de leitura nem no inventário")
            continue
        normalizar(item)
        erros = validar(item, g)
        if erros:
            avisos.append(f"{arq.name}: " + "; ".join(erros))
            continue
        for campo in LISTAS:
            item.setdefault(campo, [])
        item["grupo"] = g.get("grupo", "")
        item["arquivo"] = g.get("arquivo", "")
        item["paginas_pdf"] = g.get("paginas_pdf") or item.get("paginas_pdf")
        item["autor"], item["ano"] = g.get("autor", ""), g.get("ano", "")
        itens.append(item)
    return itens, avisos


def data_br(iso) -> str:
    """'2026-12-19' -> '19/12/2026'; vazio se não for uma data ISO."""
    m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", str(iso or ""))
    return f"{m[3]}/{m[2]}/{m[1]}" if m else ""


def nota_md(item: dict) -> str:
    """Nota legível no Obsidian, gerada do JSON (o JSON é a fonte)."""
    linhas = [
        "---", "tags: [leitura/comentada-ia]", f'codigo: "{item["codigo"]}"', "---", "",
        f"# Leitura comentada pela IA — {item['referencia_curta']}", "",
        f"**{item['titulo']}**", "",
        f"{'Grupo ' + item['grupo'] if item.get('grupo') else 'Fora do guia'} · relevância {item['relevancia']} · {item.get('tipo_estudo', '')} · "
        f"{item.get('paginas_pdf', '')} páginas · {item.get('mapa_paginas', '')}", "",
        "> [!info] Preparação, não texto da tese",
        "> Leitura feita pela IA. Antes de citar, confira no PDF. Os exemplos descrevem o uso; o texto é do Romulo.",
    ]
    if item.get("lido_por_ia"):
        linhas.append(f"> Lido por IA em {data_br(item['lido_por_ia'].get('data'))} · {item['lido_por_ia'].get('agente', '')}")
    linhas += ["", "## Impressão", "", item["impressao"]]
    if item.get("vale_ler"):
        linhas += ["", f"**Vale ler:** {item['vale_ler']['decisao']} ({item['vale_ler'].get('trechos', '')})."]
    linhas += ["", "## Pontos principais", ""]
    for pt in item["pontos_principais"]:
        ref = ""
        if pt.get("pagina_pdf"):
            imp = f", p. {pt['pagina_impressa']} impressa" if pt.get("pagina_impressa") else ""
            ref = f" (p. {pt['pagina_pdf']} do PDF{imp})"
        linhas.append(f"- {pt['ponto']}{ref}")
    linhas += ["", "## Como usar", ""] + [f"- {c}" for c in item["como_usar"]]
    linhas += ["", "## Onde usar", "", "| Destino | Seção | Para quê | Exemplo de uso | Páginas do PDF |",
               "|---|---|---|---|---|"]
    for u in item["onde_usar"]:
        pags = ", ".join(str(p) for p in u.get("paginas_pdf", []) or [])
        celulas = [DESTINO_NOME.get(u["destino"], u["destino"]), u["secao"], u.get("para_que", ""),
                   u.get("exemplo", ""), pags]
        linhas.append("| " + " | ".join(str(c).replace("|", "/").replace("\n", " ") for c in celulas) + " |")
    cv = item.get("conferencia_visual")
    if cv:
        linhas += ["", f"## Conferência visual ({data_br(cv.get('data'))}, {cv.get('agente', '')})", "",
                   f"Páginas examinadas: {cv.get('paginas_pdf_examinadas', '')}. Elementos: {'; '.join(cv.get('elementos', []))}.", ""]
        linhas += [f"- {a}" for a in cv.get("achados", [])]
        if cv.get("nao_examinado"):
            linhas.append(f"- NÃO EXAMINADO: {cv['nao_examinado']}")
    for titulo, campo in (("Cuidados", "cuidados"), ("Dialoga com", "dialoga_com"),
                          ("Divergências com o fichamento", "divergencias_fichamento"),
                          ("NÃO CONFIRMADO", "nao_confirmado")):
        if item.get(campo):
            linhas += ["", f"## {titulo}", ""] + [f"- {c}" for c in item[campo]]
    if item.get("observacoes"):
        linhas += ["", "## Observações", "", item["observacoes"]]
    return "\n".join(linhas) + "\n"


class LeituraComentada:
    def __init__(self, raiz_site: Path, cofre_dir: Path | None):
        self.raiz = Path(raiz_site)
        self.js = self.raiz / "dados_leitura_comentada.js"
        self.cofre_dir = cofre_dir
        self.avisos: list[str] = []

    def escrever_site(self) -> None:
        if not self.cofre_dir or not (Path(self.cofre_dir) / PASTA).exists():
            return
        guia = _carregar_js(self.raiz / "dados_leitura.js")
        itens, self.avisos = ler_comentarios(
            Path(self.cofre_dir), guia, fora_do_guia(self.raiz / "dados_inventario.js"))
        pasta = Path(self.cofre_dir) / PASTA
        for item in itens:
            nome = re.sub(r"[^\w-]", "_", str(item["codigo"])) + ".md"
            alvo = pasta / nome
            novo = nota_md(item)
            if not alvo.exists() or alvo.read_text(encoding="utf-8") != novo:
                alvo.write_text(novo, encoding="utf-8")
        dados = {
            "atualizado": datetime.now().strftime("%Y-%m-%dT%H:%M"),
            "total_acervo": len({str(p.get("codigo")) for p in guia.get("pdfs", [])}
                                | {str(i["codigo"]) for i in itens}),
            "secoes": SECOES,
            "itens": itens,
        }
        corpo = "window.DADOS_LEITURA_COMENTADA = " + json.dumps(dados, ensure_ascii=False, indent=1) + ";\n"
        self.js.write_text(CABECALHO + corpo, encoding="utf-8")


if __name__ == "__main__":
    COFRE = Path(r"C:\Users\rcmin\OneDrive - IFCE\Síndrome de Pandora")
    lc = LeituraComentada(Path(__file__).resolve().parent.parent, COFRE)
    lc.escrever_site()
    for a in lc.avisos:
        print("AVISO:", a)
    n = len(_carregar_js(lc.js)["itens"]) if lc.js.exists() else 0
    print(f"{n} leituras comentadas publicadas em {lc.js.name}")
    sys.exit(1 if lc.avisos else 0)
