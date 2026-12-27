# -*- coding: utf-8 -*-
"""Como escrever e como verificar, sem modelo (0 GPU).

As perguntas de cada capítulo, o ciclo de escrita, o que conta como plágio e a conferência final são lidos do
"Plano mestre da tese" do cofre, na hora: quando o Romulo muda o plano, a orientação muda junto.
Nada aqui é texto da tese. São perguntas e passos; quem escreve é ele.
"""
from __future__ import annotations

import re
from pathlib import Path

from tutor_prompt import _secao_markdown

# Etapa do cronograma -> capítulos do Plano mestre que ele escreve nela.
CAPITULOS = {"crono-q1": "123", "crono-q2": "46", "crono-q3a": "7", "crono-q3": "5"}

# Perguntas que montam um parágrafo (regras da skill tutor-escrita-tese do cofre).
PARAGRAFO = {
    "ideias": (
        ("Abertura", "Qual é a única ideia deste parágrafo? Diga em uma frase."),
        ("Conceito", "Que termo o leitor precisa entender antes de seguir?"),
        ("Evidência", "Que estudo mostra isso? Em que página?"),
        ("Comparação", "Outro autor concorda ou discorda? O que explica a diferença?"),
        ("Fechamento", "O que isso muda para a sua pesquisa? Como leva ao próximo parágrafo?"),
    ),
    "metodo": (
        ("Decisão", "Qual escolha este parágrafo explica?"),
        ("Dados", "Que dados você usou, de onde vieram e quantos são?"),
        ("Passos", "Como foi feito? Outra pessoa conseguiria repetir?"),
        ("Motivo", "Por que desse jeito, e não de outro? Que fonte apoia?"),
        ("Limite", "Como você conferiu que deu certo? O que não dá para concluir?"),
    ),
}

# O que nenhum programa daqui faz por ele. `pedido` é copiado junto com o texto dele, para colar no Claude.
FALTA_VOCE = (
    {"nome": "Sentido de cada citação", "como": "Abra o PDF pelos botões acima. O código confere se a obra, a página e a "
     "citação direta existem. Se o autor disse mesmo aquilo, só a sua leitura mostra."},
    {"nome": "scite e PubMed", "como": "Pelos botões acima, veja se outros estudos contestam a fonte e se o artigo foi "
     "corrigido ou retirado."},
    {"nome": "Auditoria de citações, no Claude", "pedido": "Use a skill auditoria-de-citacoes no texto abaixo, que eu escrevi. "
     "Confira cada afirmação na fonte e na página do PDF do cofre. Aponte o que está sem apoio. Não reescreva."},
    {"nome": "Português e ABNT, no Claude", "pedido": "Use a skill revisao-portugues-abnt no texto abaixo, que eu escrevi. "
     "Aponte cada erro com a regra. Não reescreva."},
    {"nome": "Fatos e números, no Claude", "pedido": "Use a skill verificacao-de-fatos no texto abaixo, que eu escrevi. "
     "Liste cada fato e cada número com a fonte que confirma ou contradiz. Não reescreva."},
    {"nome": "Turnitin", "como": "Antes de entregar: relatório de similaridade, lido trecho a trecho com o orientador."},
)


def _limpo(texto: str) -> str:
    """Tira as marcas do Obsidian: [[nota|nome]] vira nome; negrito, itálico e crase somem."""
    texto = re.sub(r"\[\[([^\]|\\]+)(?:\\?\|([^\]]+))?\]\]", lambda m: m.group(2) or m.group(1), texto)
    return re.sub(r"\*\*|`|(?<!\w)\*(?=\w)|(?<=\w)\*(?!\w)", "", texto).strip()


def _secao(texto: str, nome: str) -> str:
    m = re.search(rf"^#{{2,4}}\s+((?:\d+\.\s*)?{re.escape(nome)}.*)$", texto, re.M | re.I)
    return _secao_markdown(texto, m.group(1).strip()) if m else ""


def _tabela(secao: str) -> list[list[str]]:
    linhas = [l.strip() for l in secao.splitlines() if l.strip().startswith("|")]
    return [[_limpo(c) for c in re.split(r"(?<!\\)\|", l.strip("|"))] for l in linhas[2:]]


def _capitulos(texto: str, numeros: str) -> list[dict]:
    saida = []
    for linha in _tabela(_secao(texto, "Estrutura proposta")):
        m = re.match(r"(\d+)\.\s*(.+)", linha[0])
        if not m or m.group(1) not in numeros or len(linha) < 4:
            continue
        saida.append({
            "numero": m.group(1), "titulo": m.group(2),
            "perguntas": [p.strip() for p in re.findall(r"[^?]+\?", linha[1])] or [linha[1]],
            "material": linha[2], "proposta": "proposta" in linha[3].lower(),
            "paragrafo": [{"nome": n, "pergunta": p} for n, p in PARAGRAFO["metodo" if m.group(1) in "4567" else "ideias"]],
        })
    return saida


def como_escrever(vault_dir: Path, datas: list[dict], dia: str) -> dict:
    """Perguntas da parte que ele escreve agora (ou da próxima), o ciclo de cada seção e a conferência final."""
    notas = sorted((Path(vault_dir) / "Notas").glob("Plano mestre*.md"))
    texto = notas[0].read_text(encoding="utf-8", errors="replace") if notas else ""
    pendentes = [e for e in datas if not e["concluido"] and e["id"] in CAPITULOS]
    etapa = (next((e for e in pendentes if e["inicio"] <= dia <= e["prazo"]), None)
             or min((e for e in pendentes if e["inicio"] > dia), key=lambda e: e["inicio"], default=None))
    ciclo = re.findall(r"^\d+\.\s+\*\*(.+?)\*\*\s*(.+)$", _secao(texto, "O ciclo de cada seção"), re.M)
    lacunas = re.search(r"\*\*Lacunas do acervo:\*\*\s*(.+)", texto)
    return {
        "etapa": etapa and {k: etapa[k] for k in ("id", "nome", "inicio", "prazo")},
        "agora": bool(etapa and etapa["inicio"] <= dia),
        "capitulos": _capitulos(texto, CAPITULOS[etapa["id"]]) if etapa else [],
        "ciclo": [{"nome": n.rstrip("."), "texto": _limpo(t)} for n, t in ciclo],
        "plagio": [{"situacao": l[0], "fazer": l[1]} for l in _tabela(_secao(texto, "O que conta como plágio")) if len(l) > 1],
        "conferir": [_limpo(t) for t in re.findall(r"^- \[[ x]\]\s+(.+)$", _secao(texto, "Conferência antes de entregar"), re.M)],
        "lacunas": _limpo(lacunas.group(1)) if lacunas else "",
        "aviso": "" if texto else "Não achei o Plano mestre em Notas, no cofre. As perguntas de cada capítulo vêm dele.",
    }


def perguntas_em_texto(guia: dict) -> str:
    """As perguntas da parte da vez, em uma linha, para o modo Meu plano do Tutor."""
    if not guia["capitulos"]:
        return ""
    quando = "agora" if guia["agora"] else "em seguida"
    partes = [f"{c['titulo']}: {' '.join(c['perguntas'])}" for c in guia["capitulos"]]
    return f"- Perguntas da parte que ele escreve {quando}, do Plano mestre: " + " | ".join(partes)


def _fontes_citadas(citacoes: list[dict], fontes: dict[str, dict]) -> list[dict]:
    saida: dict[str, dict] = {}
    for c in citacoes:
        f = fontes.get(str(c.get("codigo", "")).upper())
        if not f:
            continue
        doi = re.search(r"\b10\.\d{4,9}/[^\s\"<>]+", f.get("abnt", ""))
        item = saida.setdefault(f["codigo"], {
            "codigo": f["codigo"], "referencia": _limpo(f.get("abnt") or f.get("titulo", "")), "linhas": [],
            "confirmada": f.get("procedencia") == "✔️", "pdf": f.get("pdf_rel", ""),
            "doi": doi.group(0).rstrip(".,;)") if doi else ""})
        if c["linha"] not in item["linhas"]:
            item["linhas"].append(c["linha"])
    return list(saida.values())


def verificar(achados: dict, integridade: list[str], fontes: dict[str, dict]) -> dict:
    """Junta num relatório só tudo o que o código confere no texto dele. Aponta; não corrige nem reescreve."""
    def item(titulo: str, linhas: list[str], certo: str) -> dict:
        return {"titulo": titulo, "linhas": linhas, "certo": certo}

    portugues = [f"Linha {p['linha']}: “{p['original']}”" + (f" → “{p['correcao']}”" if p["correcao"] is not None else "")
                 + f". {p['regra']}" for p in achados["portugues"]]
    citacoes = [f"Linha {c['linha']}, ({c['citacao']}): {c['detalhe']}." for c in achados["citacoes"]
                if c["situacao"] not in ("confere", "no_acervo")]
    sem_fonte = []
    for f in achados["sem_fonte"]:
        sugestoes = "; ".join(f"{s['titulo'][:70]} (#{s['codigo']})" for s in f["sugestoes"])
        sem_fonte.append(f"Linha {f['linha']}: “{f['frase']}”. " + (f"Para conferir no acervo: {sugestoes}." if sugestoes
                                                                   else "Não achei fonte no acervo."))
    causal = [f"Linha {c['linha']}: “{c['frase']}” ({', '.join(c['marcas'])}). O desenho do estudo sustenta a causa?"
              for c in achados["causal"]]
    estilo = [(f"Linha {e['linha']}: " if e["linha"] else "") + f"{e['tipo']}. {e['explicacao']}" for e in achados["estilo"]]
    citadas = _fontes_citadas(achados["citacoes"], fontes)
    itens = [
        item("Integridade e dados pessoais", [a.split(": ", 1)[-1] for a in integridade], "Nenhum conteúdo oculto e nenhum dado pessoal."),
        item("Português", portugues, "Nenhum erro das regras fixas. Concordância e pontuação ficam com o Tutor."),
        item("Citações", citacoes, "Todas as obras citadas estão no acervo." if citadas else "O texto não tem citação."),
        item("Afirmação sem fonte", sem_fonte, "Nenhuma generalização sem citação. Números e porcentagens, confira você."),
        item("Causa ou associação", causal, "Nenhuma frase afirma causa sem cautela."),
        item("Estilo", estilo, "Nenhuma marca de estilo a rever."),
    ]
    return {"itens": itens, "total": sum(len(i["linhas"]) for i in itens), "fontes": citadas, "falta": list(FALTA_VOCE)}
