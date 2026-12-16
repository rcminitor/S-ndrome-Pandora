# -*- coding: utf-8 -*-
"""Checagens no código, sem modelo, para o texto do Romulo (tese, artigo ou fichamento).

1. Estilo: marcas que costumam aparecer em texto de IA e vícios que o perfil de escrita dele
   manda evitar (travessão, palavra de ênfase, conectivo repetido, frase longa). É aviso de
   estilo, nunca prova de uso de IA (Portaria CAPES nº 494/2026, art. 17).
2. Frase sem fonte: afirmação forte ou genérica sem citação, com sugestão de fontes do acervo
   para ele conferir. A sugestão não confirma nada.
3. Citações do texto: cada (AUTOR, ano) é procurada no acervo; citação direta com página é
   conferida no PDF pela mesma rotina dos fichamentos.

Só aponta. Quem escreve e corrige é ele.
"""
from __future__ import annotations

import re
import unicodedata
from typing import Callable

import conferir_fichamento as cf

# ---------------------------------------------------------------- 1. estilo

PALAVRAS_ENFASE = (
    "crucial", "cruciais", "fundamental", "fundamentais", "fundamentalmente", "notavelmente",
    "vale ressaltar", "vale destacar", "cabe destacar", "cabe ressaltar", "é importante ressaltar",
    "é importante destacar", "é importante notar", "desempenha um papel", "desempenham um papel",
    "papel crucial", "papel fundamental", "robusto", "robusta", "abrangente", "multifacetado",
    "multifacetada", "intrincado", "intrincada", "no cenário atual", "em suma", "em última análise",
    "salienta-se", "destaca-se que", "nesse ínterim", "outrossim", "inegavelmente", "indubitavelmente",
)
CONECTIVOS = (
    "além disso", "dessa forma", "desse modo", "nesse contexto", "nesse sentido", "ademais",
    "portanto", "assim", "por fim", "diante disso", "por outro lado", "sendo assim", "logo",
)
MAX_PALAVRAS_FRASE = 45
RE_TRAVESSAO = re.compile(r"\s[—–]\s|[A-Za-zÀ-ÿ]—[A-Za-zÀ-ÿ]")


def _sem_acento(t: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", t) if unicodedata.category(c) != "Mn")


def frases(texto: str) -> list[tuple[int, str]]:
    """(linha, frase) de cada frase do texto, sem títulos, tabelas e blocos de citação."""
    saida: list[tuple[int, str]] = []
    for n, linha in enumerate((texto or "").splitlines(), start=1):
        l = linha.strip()
        if not l or l.startswith(("#", "|", ">", "---", "```")) or re.match(r"^\w+:\s", l):
            continue
        l = re.sub(r"^[-*+]\s+|^\d+[.)]\s+", "", l)
        # Não quebrar em "p. 12", "et al.", "v. 3", "n. 4", "Fig. 2", iniciais "B."
        protegido = re.sub(r"\b(p|pp|v|n|et al|fig|vol|no|ed|Dr|Dra|Prof)\.\s", lambda m: m.group(0).replace(". ", "§ "), l,
                           flags=re.IGNORECASE)
        protegido = re.sub(r"\b([A-Z])\.\s", r"\1§ ", protegido)
        for f in re.split(r"(?<=[.!?])\s+(?=[A-ZÀ-Ý\"“(])", protegido):
            f = f.replace("§ ", ". ").strip()
            if len(f.split()) >= 3:
                saida.append((n, f))
    return saida


def vicios_do_perfil(perfil: str) -> list[str]:
    """Expressões entre aspas da seção 'NÃO copiar' do perfil de escrita (sem exemplos de citação)."""
    m = re.search(r"^#{2,4}\s+N[ÃA]O copiar.*?$(.*?)(?=^#{2,4}\s|\Z)", perfil or "", re.MULTILINE | re.DOTALL | re.IGNORECASE)
    bloco = (m.group(1) if m else "").replace("“", '"').replace("”", '"')
    vistos = []
    for e in re.findall(r'"([^"\n]+)"', bloco):
        e = " ".join(e.replace("*", "").split()).strip(" .").lower()
        if 3 <= len(e) <= 40 and not re.search(r"[\d()]", e) and e not in vistos:
            vistos.append(e)
    return vistos


def _padrao_vicio(vicio: str) -> str:
    """'não apenas… mas também' vira as duas partes na mesma frase."""
    partes = [re.escape(x.strip()) for x in re.split(r"…|\.\.\.", vicio) if x.strip()]
    return r"(?<!\w)" + r"\b[^.!?]{0,120}?\b".join(partes) + r"(?!\w)"


def marcas_de_estilo(texto: str, perfil: str = "") -> list[dict]:
    """Avisos de estilo: {linha, trecho, tipo, explicacao}."""
    avisos: list[dict] = []
    lista = frases(texto)
    texto_min = " ".join(f for _, f in lista).lower()

    for n, f in lista:
        if RE_TRAVESSAO.search(f):
            avisos.append({"linha": n, "trecho": _curto(f), "tipo": "travessão",
                           "explicacao": "Travessão no meio da frase é marca comum de texto de IA e foge do seu jeito; "
                                         "use vírgula, dois-pontos ou ponto."})
        baixa = f.lower()
        for p in PALAVRAS_ENFASE:
            if re.search(rf"(?<!\w){re.escape(p)}(?!\w)", baixa):
                avisos.append({"linha": n, "trecho": p, "tipo": "ênfase",
                               "explicacao": f"\"{p}\" é palavra de ênfase vazia; diga o fato que a justifica, com fonte."})
        if len(f.split()) > MAX_PALAVRAS_FRASE:
            avisos.append({"linha": n, "trecho": _curto(f), "tipo": "frase longa",
                           "explicacao": f"Frase com {len(f.split())} palavras; frases longas cansam a banca. "
                                         "Veja se dá para dividir em duas."})

    for c in CONECTIVOS:
        inicios = [n for n, f in lista if re.match(rf"{re.escape(c)}\b", f.lower())]
        if len(inicios) >= 2:
            avisos.append({"linha": inicios[1], "trecho": c.capitalize(), "tipo": "conectivo repetido",
                           "explicacao": f"\"{c.capitalize()}\" abre {len(inicios)} frases (linhas "
                                         f"{', '.join(map(str, inicios))}); varie ou corte o conectivo."})

    for v in vicios_do_perfil(perfil):
        if v in CONECTIVOS:  # já coberto pelo aviso de conectivo repetido
            continue
        qtd = len(re.findall(_padrao_vicio(v), texto_min))
        if qtd:
            avisos.append({"linha": 0, "trecho": v, "tipo": "vício do seu perfil",
                           "explicacao": f"\"{v}\" aparece {qtd} vez(es); seu perfil de escrita lista como vício a evitar."})
    return avisos


# ---------------------------------------------------------------- 2. frase sem fonte

RE_CITACAO_TEXTO = re.compile(
    r"\(([A-ZÀ-Ý][A-Za-zÀ-ÿ'\- ]+?)(?:\s+et\s+al\.?)?(?:\s*;\s*[A-ZÀ-Ý][A-Za-zÀ-ÿ'\- ]+?(?:\s+et\s+al\.?)?)*,\s*(\d{4}[a-z]?)"
    r"(?:,\s*pp?\.\s*([\d–\-, ]+))?\)"
    r"|\b([A-ZÀ-Ý][a-zà-ÿ'\-]+)(?:\s+(?:et\s+al\.?|e\s+[A-ZÀ-Ý][a-zà-ÿ'\-]+))?\s+\((\d{4}[a-z]?)(?:,\s*pp?\.\s*([\d–\-, ]+))?\)"
)
RE_OUTRA_CITACAO = re.compile(r"#\s*[SN]?\d+\b|\[\d+(?:[,–-]\s*\d+)*\]|\bapud\b|\(pp?\.\s*\d", re.IGNORECASE)
MARCAS_FORTES = (
    "todos", "todas", "sempre", "nunca", "jamais", "nenhum", "nenhuma", "comprova", "comprovam",
    "comprovado", "comprovada", "comprovadamente", "certamente", "indiscutivelmente", "é consenso",
    "sabe-se", "é sabido", "é amplamente", "amplamente reconhecido", "a maioria",
    "a principal", "o principal", "principal causa", "diversos autores", "vários autores",
    "muitos autores", "diversos estudos", "vários estudos", "muitos estudos", "estudos mostram",
    "a literatura mostra", "a literatura aponta", "está bem estabelecido", "bem estabelecida",
    "evidente", "evidentemente", "inquestionável", "garante", "garantem", "elimina",
)


def tem_citacao(frase: str) -> bool:
    return bool(RE_CITACAO_TEXTO.search(frase) or RE_OUTRA_CITACAO.search(frase))


def marcas_fortes(frase: str) -> list[str]:
    baixa = frase.lower()
    return [m for m in MARCAS_FORTES if re.search(rf"(?<!\w){re.escape(m)}(?!\w)", baixa)]


PALAVRAS_VAZIAS = set("""a o as os um uma de do da dos das em no na nos nas por para com sem que se e é
são foi foram ser como mais menos muito muitos muitas entre sobre ao aos à às pelo pela pelos pelas
este esta esse essa isso isto seu sua seus suas também já não ou mas quando onde todos todas sempre
nunca estudo estudos autores literatura gatos gato felinos animais the of and in to with for""".split())


# O texto é em português e os títulos do acervo quase sempre em inglês: termos centrais da tese
# ganham o equivalente em inglês para a sugestão por termos (a busca semântica bge-m3 já é multilíngue).
EQUIVALENTES_EN = {
    "estresse": "stress", "enriquecimento": "enrichment", "ambiental": "environmental", "ambiente": "environment",
    "cistite": "cystitis", "idiopatica": "idiopathic", "felina": "feline", "felino": "feline",
    "urinario": "urinary", "urinaria": "urinary", "bexiga": "bladder", "dieta": "diet", "comportamento": "behavior",
    "comportamentos": "behaviors", "doenca": "disease", "recidiva": "recurrence", "recorrente": "recurrent",
    "manejo": "management", "dor": "pain", "ansiedade": "anxiety", "tutores": "owners", "tutor": "owner",
    "monitoramento": "monitoring", "sensores": "sensors", "aprendizado": "learning", "inteligencia": "intelligence",
    "artificial": "artificial", "diagnostico": "diagnosis", "eixo": "axis", "hipotalamo": "hypothalamic",
}


def _termos(texto: str) -> set[str]:
    palavras = re.findall(r"[a-z0-9]{3,}", _sem_acento(texto.lower()))
    termos = {p for p in palavras if p not in PALAVRAS_VAZIAS and (len(p) >= 4 or p in ("cif", "fic", "hpa", "iot"))}
    return termos | {EQUIVALENTES_EN[p] for p in termos if p in EQUIVALENTES_EN}


def sugerir_por_termos(frase: str, fontes: dict[str, dict], limite: int = 3) -> list[dict]:
    """Fontes do acervo cujo título divide termos com a frase (siglas e termos técnicos)."""
    alvo = _termos(frase)
    pontos = []
    for f in fontes.values():
        comuns = alvo & _termos(f"{f.get('titulo', '')} {f.get('abnt', '')}")
        if comuns:
            pontos.append((len(comuns), f))
    pontos.sort(key=lambda x: -x[0])
    return [_sugestao(f) for _, f in pontos[:limite]]


def _sugestao(f: dict) -> dict:
    return {"codigo": f.get("codigo", ""), "titulo": f.get("titulo", ""),
            "procedencia": f.get("procedencia", ""), "tem_fichamento": bool(f.get("tem_fichamento"))}


def frases_sem_fonte(texto: str, fontes: dict[str, dict] | None = None,
                     buscar: Callable[[str], list[dict]] | None = None, limite: int = 8) -> list[dict]:
    """Afirmações fortes ou genéricas sem citação, com sugestões do acervo para conferir.

    buscar(frase) -> [{codigo, titulo, ...}] é a busca semântica do Painel IA (bge-m3), quando houver;
    sem ela, a sugestão vem dos termos em comum com o título das fontes.
    """
    achados: list[dict] = []
    for n, f in frases(texto):
        if tem_citacao(f):
            continue
        marcas = marcas_fortes(f)
        if not marcas:
            continue
        sugestoes: list[dict] = []
        if buscar:
            try:
                sugestoes = [s for s in buscar(f) if s.get("codigo")][:3]
            except Exception:  # a busca semântica é opcional; sem Ollama, fica a busca por termos
                sugestoes = []
        if not sugestoes and fontes:
            sugestoes = sugerir_por_termos(f, fontes)
        achados.append({"linha": n, "frase": _curto(f, 140), "marcas": marcas, "sugestoes": sugestoes})
        if len(achados) >= limite:
            break
    return achados


# ---------------------------------------------------------------- 3. citações do texto

def citacoes_do_texto(texto: str) -> list[dict]:
    """Cada citação autor-data do texto, com a frase em que aparece e a página, se houver."""
    saida = []
    for n, f in frases(texto):
        for m in RE_CITACAO_TEXTO.finditer(f):
            autor = (m.group(1) or m.group(4) or "").strip()
            ano = m.group(2) or m.group(5) or ""
            pag = m.group(3) or m.group(6) or ""
            saida.append({"linha": n, "frase": f, "autor": autor.split(";")[0].split()[0] if autor else "",
                          "ano": ano[:4], "paginas": cf.expandir_paginas(pag) if pag else []})
    return saida


def localizar_fonte(autor: str, ano: str, fontes: dict[str, dict]) -> dict | None:
    """Fonte do acervo cujo primeiro autor (na referência ABNT) e ano batem."""
    alvo = _sem_acento(autor).upper()
    for f in fontes.values():
        abnt = _sem_acento(f.get("abnt", "")).upper()
        primeiro = re.split(r"[,;]", abnt, maxsplit=1)[0].strip()
        if primeiro.startswith(alvo) and (f.get("ano", "") == ano or ano in abnt):
            return f
    return None


def conferir_citacoes_texto(texto: str, fontes: dict[str, dict],
                            paginas_da_fonte: Callable[[dict], tuple[dict[int, str], int | None]] | None = None) -> list[dict]:
    """Para cada citação: está no acervo? Referência confirmada? Citação direta bate com o PDF?

    paginas_da_fonte(fonte) -> ({página do PDF: texto}, deslocamento do fichamento ou None).
    """
    resultado = []
    for c in citacoes_do_texto(texto):
        item = {"linha": c["linha"], "citacao": f"{c['autor']}, {c['ano']}", "paginas": c["paginas"],
                "situacao": "", "detalhe": ""}
        fonte = localizar_fonte(c["autor"], c["ano"], fontes)
        if not fonte:
            item.update(situacao="fora_do_acervo",
                        detalhe="não achei esta obra em Fontes/; fica NÃO CONFIRMADO até conferir a referência")
            resultado.append(item)
            continue
        item["codigo"] = fonte.get("codigo", "")
        if fonte.get("procedencia") != "✔️":
            item.update(situacao="referencia_pendente",
                        detalhe=f"a referência de #{fonte.get('codigo')} ainda está {fonte.get('procedencia')}; confira no PDF")
        diretas = [m.group(1) for m in cf.RE_CITACAO.finditer(c["frase"])]
        if diretas and paginas_da_fonte:
            paginas_pdf, desloc = paginas_da_fonte(fonte)
            if not paginas_pdf:
                item.update(situacao=item["situacao"] or "sem_pdf", detalhe=item["detalhe"] or "não consegui ler o PDF desta fonte")
            else:
                itens = [cf.Item("citacao", d, c["linha"], c["paginas"]) for d in diretas]
                if desloc is None:
                    desloc = cf.deduzir_deslocamento(itens, paginas_pdf) or 0
                for r in cf.conferir(itens, paginas_pdf, desloc):
                    if r.situacao != "confere":
                        achou = f"; achei em p. {', '.join(map(str, r.paginas_achadas))}" if r.paginas_achadas else ""
                        item.update(situacao=r.situacao, detalhe=f"{cf.ROTULOS[r.situacao]}{achou}")
                        break
                else:
                    item["situacao"] = item["situacao"] or "confere"
        item["situacao"] = item["situacao"] or "no_acervo"
        resultado.append(item)
    return resultado


# ---------------------------------------------------------------- tudo junto

def _curto(texto: str, limite: int = 90) -> str:
    t = " ".join(texto.split())
    return t if len(t) <= limite else t[:limite].rsplit(" ", 1)[0] + "..."


def avisos_para_tela(estilo: list[dict], sem_fonte: list[dict], citacoes: list[dict]) -> list[str]:
    """Linhas curtas para a lista de avisos do Tutor (e para o modelo explicar)."""
    linhas = []
    for c in citacoes:
        if c["situacao"] not in ("confere", "no_acervo"):
            linhas.append(f"Citação: linha {c['linha']}, ({c['citacao']}): {c['detalhe']}.")
    for s in sem_fonte:
        sug = "; ".join(f"#{x['codigo']} {x['titulo'][:50]}" for x in s["sugestoes"]) or "nenhuma no acervo"
        linhas.append(f"Sem fonte: linha {s['linha']}, \"{s['frase']}\" ({', '.join(s['marcas'])}). "
                      f"Para conferir: {sug}.")
    for e in estilo:
        onde = f"linha {e['linha']}, " if e["linha"] else ""
        linhas.append(f"Estilo ({e['tipo']}): {onde}{e['explicacao']}")
    return linhas


def checar_texto(texto: str, fontes: dict[str, dict] | None = None, perfil: str = "",
                 buscar: Callable[[str], list[dict]] | None = None,
                 paginas_da_fonte: Callable[[dict], tuple[dict[int, str], int | None]] | None = None) -> dict:
    fontes = fontes or {}
    estilo = marcas_de_estilo(texto, perfil)
    sem_fonte = frases_sem_fonte(texto, fontes, buscar)
    citacoes = conferir_citacoes_texto(texto, fontes, paginas_da_fonte) if fontes else []
    return {"estilo": estilo, "sem_fonte": sem_fonte, "citacoes": citacoes,
            "avisos": avisos_para_tela(estilo, sem_fonte, citacoes)}
