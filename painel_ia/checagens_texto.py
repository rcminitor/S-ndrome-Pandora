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
import sys
import unicodedata
from pathlib import Path
from typing import Callable

import conferir_fichamento as cf
import revisao_portugues as rp
import tutor_prompt as tp

sys.path.append(str(Path(__file__).resolve().parent.parent / "painel_local"))
from contar_escrita import outra_obra  # noqa: E402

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
# "Buffington, Westropp e Chew (2014)": os nomes que vêm antes do que RE_CITACAO_TEXTO pega. Exige o "e" no fim da
# lista. Em "No Brasil, Lima e Souza (2026)" e "Assim, Lima e Souza (2026)", o que vem antes não é autor.
RE_AUTORES_ANTES = re.compile(r"(?<!\bNo )(?<!\bNa )(?<!\bEm )(?<!\bNos )(?<!\bNas )\b(?!(?:Assim|Hoje|Porém|Contudo|Entretanto|Portanto|"
                              r"Depois|Antes|Recentemente|Também|Já|Aqui|Além|Por|Ainda|Atualmente|Posteriormente)\b)"
                              r"([A-ZÀ-Ý][A-Za-zÀ-ÿ'\-]+),\s+(?:[A-ZÀ-Ý][A-Za-zÀ-ÿ'\-]+,\s+)*$")
RE_OUTRA_CITACAO = re.compile(r"#\s*[SNM]?\d+\b|\[\d+(?:[,–-]\s*\d+)*\]|\bapud\b|\(pp?\.\s*\d", re.IGNORECASE)
MARCAS_FORTES = (
    "todos", "todas", "sempre", "nunca", "jamais", "nenhum", "nenhuma", "comprova", "comprovam",
    "comprovado", "comprovada", "comprovadamente", "certamente", "indiscutivelmente", "é consenso",
    "sabe-se", "é sabido", "é amplamente", "amplamente reconhecido", "a maioria",
    "a principal", "o principal", "principal causa", "diversos autores", "vários autores",
    "muitos autores", "diversos estudos", "vários estudos", "muitos estudos", "estudos mostram",
    "a literatura mostra", "a literatura aponta", "está bem estabelecido", "bem estabelecida",
    "a literatura demonstra", "a literatura indica", "a literatura evidencia", "estudos demonstram",
    "estudos indicam", "pesquisas mostram", "pesquisas indicam",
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
        if f.get("nao_citar"):
            continue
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
                sugestoes = [s for s in buscar(f) if s.get("codigo")
                             and not (fontes or {}).get(str(s["codigo"]).upper(), {}).get("nao_citar")][:3]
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
            antes = RE_AUTORES_ANTES.search(f[:m.start()]) if m.group(4) and re.search(r"\se\s", m.group(0)) else None
            autor = antes.group(1) if antes else autor
            saida.append({"linha": n, "frase": f, "autor": autor.split(";")[0].split()[0] if autor else "",
                          "ano": ano[:4], "paginas": cf.expandir_paginas(pag) if pag else []})
    return saida


def localizar_fonte(autor: str, ano: str, fontes: dict[str, dict], obras: list[dict] | None = None) -> dict | None:
    """Fonte do acervo cujo primeiro autor (na referência ABNT) e ano batem, e o título do .bib não é de outra obra."""
    alvo = _sem_acento(autor).upper()
    for f in fontes.values():
        abnt = _sem_acento(f.get("abnt", "")).upper()
        primeiro = re.split(r"[,;]", abnt, maxsplit=1)[0].strip()
        if primeiro.startswith(alvo) and (f.get("ano", "") == ano or ano in abnt) and not outra_obra(autor, ano, f, obras):
            return f
    return None


def conferir_citacoes_texto(texto: str, fontes: dict[str, dict],
                            paginas_da_fonte: Callable[[dict], tuple[dict[int, str], int | None]] | None = None,
                            obras: list[dict] | None = None) -> list[dict]:
    """Para cada citação: está no acervo? Referência confirmada? Citação direta bate com o PDF?

    paginas_da_fonte(fonte) -> ({página do PDF: texto}, deslocamento do fichamento ou None).
    obras: citações do capítulo com o título do .bib, para não trocar uma obra por outra de mesmo autor e ano.
    """
    # Marca deixada pela leitura do Overleaf (contar_escrita.py) quando a chave do \\cite não está no .bib.
    resultado = [{"linha": n, "citacao": m.group(1), "paginas": [], "situacao": "fora_do_acervo",
                  "detalhe": "esta citação não tem referência no arquivo .bib do Overleaf"}
                 for n, linha in enumerate((texto or "").splitlines(), start=1)
                 for m in re.finditer(r"\[([^\[\]]+): sem referência na lista\]", linha)]
    for c in citacoes_do_texto(texto):
        item = {"linha": c["linha"], "citacao": f"{c['autor']}, {c['ano']}", "paginas": c["paginas"],
                "situacao": "", "detalhe": ""}
        fonte = localizar_fonte(c["autor"], c["ano"], fontes, obras)
        if not fonte:
            item.update(situacao="fora_do_acervo",
                        detalhe="não achei esta obra em Fontes/; fica NÃO CONFIRMADO até conferir a referência")
            resultado.append(item)
            continue
        item["codigo"] = fonte.get("codigo", "")
        if fonte.get("nao_citar"):
            item.update(situacao="nao_citar", detalhe=f"o fichamento de #{fonte.get('codigo')} diz para não citar esta fonte")
            resultado.append(item)
            continue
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


# ---------------------------------------------------------------- 4. linguagem causal

# Verbos que afirmam causa ou efeito. O código só aponta a frase; se o desenho do estudo sustenta
# a causa (ensaio controlado) ou só a associação (observacional) é julgamento do Tutor.
VERBOS_CAUSAIS = (
    "causa", "causam", "causou", "causaram", "provoca", "provocam", "provocou", "provocaram",
    "leva a", "levam a", "levou a", "resulta em", "resultam em", "resultou em", "gera", "geram", "gerou",
    "faz com que", "fazem com que", "desencadeia", "desencadeiam", "desencadeou", "induz", "induzem",
    "determina", "determinam", "reduz", "reduzem", "aumenta", "aumentam", "previne", "previnem",
    "é responsável por", "são responsáveis por", "devido ao", "devido à", "devido aos", "devido às",
)
# Frase já cautelosa: associação, hipótese ou possibilidade. Não é o caso que mais pesa.
CAUTELAS = ("associ", "correla", "relacionad", "sugere", "sugerem", "possivelmente", "hipótese", "hipotese",
            " pode ", " podem ", " podem-se ", "talvez")


def linguagem_causal(texto: str) -> list[dict]:
    """Frases que afirmam causa ou efeito sem cautela: {linha, frase, marcas}."""
    achados = []
    for n, f in frases(texto):
        baixa = f" {f.lower()} "
        if any(c in baixa for c in CAUTELAS):
            continue
        marcas = [v for v in VERBOS_CAUSAIS if re.search(rf"(?<!\w){re.escape(v)}(?!\w)", baixa)]
        if marcas:
            achados.append({"linha": n, "frase": _curto(f, 140), "marcas": marcas})
    return achados


# ---------------------------------------------------------------- 5. português por regra fixa

def correcoes_portugues(texto: str) -> list[dict]:
    """Erros sem ambiguidade (crase, 'a nível de', 'houveram', palavra repetida...), sem modelo."""
    return [c.como_dict(texto) for c in rp.correcoes_fixas(texto)]


# ---------------------------------------------------------------- tudo junto

def _curto(texto: str, limite: int = 90) -> str:
    t = " ".join(texto.split())
    return t if len(t) <= limite else t[:limite].rsplit(" ", 1)[0] + "..."


def avisos_para_tela(estilo: list[dict], sem_fonte: list[dict], citacoes: list[dict],
                     portugues: list[dict] | None = None, causal: list[dict] | None = None) -> list[str]:
    """Linhas curtas para a lista de avisos do Tutor, na ordem do que mais pesa."""
    linhas = []
    for c in citacoes:
        if c["situacao"] not in ("confere", "no_acervo"):
            linhas.append(f"Citação: linha {c['linha']}, ({c['citacao']}): {c['detalhe']}.")
    for p in portugues or []:
        if p["correcao"] is None:
            linhas.append(f"Português (aviso): linha {p['linha']}, \"{p['original']}\". {p['regra']}")
        else:
            linhas.append(f"Português (regra fixa): linha {p['linha']}, \"{p['original']}\" → \"{p['correcao']}\". {p['regra']}")
    for c in causal or []:
        linhas.append(f"Causalidade: linha {c['linha']}, \"{c['frase']}\" ({', '.join(c['marcas'])}). "
                      "Confira se o desenho do estudo sustenta a causa; estudo observacional associa, não comprova.")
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
                 paginas_da_fonte: Callable[[dict], tuple[dict[int, str], int | None]] | None = None,
                 obras: list[dict] | None = None) -> dict:
    fontes = fontes or {}
    estilo = marcas_de_estilo(texto, perfil)
    sem_fonte = frases_sem_fonte(texto, fontes, buscar)
    citacoes = conferir_citacoes_texto(texto, fontes, paginas_da_fonte, obras) if fontes else []
    portugues = correcoes_portugues(texto)
    causal = linguagem_causal(texto)
    return {"estilo": estilo, "sem_fonte": sem_fonte, "citacoes": citacoes,
            "portugues": portugues, "causal": causal,
            "avisos": avisos_para_tela(estilo, sem_fonte, citacoes, portugues, causal)}


# ---------------------------------------------------------------- o que vai para o modelo

MAX_CHARS_ACHADOS = 2600   # teto do bloco; o que sobrar do orçamento de tokens do prompt também limita
MAX_POR_CATEGORIA = 6

INSTRUCAO_DIVISAO = (
    "Divisão de trabalho: o código já conferiu o que está acima; não conteste esses fatos nem procure outros do "
    "mesmo tipo. Na seção 1, ponha cada item de português acima com a regra e procure só o que regra fixa não pega "
    "(concordância, regência, pontuação, acento em palavra que existe). Gaste o resto do esforço em ensinar a regra, "
    "no argumento (camada B), na conferência do conteúdo (camada C) e nas perguntas. Mantenha exatamente as seções "
    "do formato pedido."
)
SEM_ACHADOS = (
    "O código não achou erro de regra fixa, citação fora do acervo, linguagem causal nem afirmação sem fonte neste "
    "texto. Isso não prova que o texto está certo: avalie concordância, coerência e conteúdo você mesmo."
)


def _linhas_do_modelo(achados: dict) -> tuple[list[str], list[str]]:
    """(linhas do bloco, categorias sem achado), na ordem do que mais pesa. Cada categoria tem o seu título."""
    blocos: list[tuple[str, list[str]]] = []
    port = [f"- linha {p['linha']}: \"{p['original']}\" → \"{p['correcao']}\". {p['regra']}" if p["correcao"] is not None
            else f"- linha {p['linha']}: \"{p['original']}\" (só aviso). {p['regra']}" for p in achados.get("portugues", [])]
    blocos.append(("Português por regra fixa (seção 1):", port))
    cit = []
    for c in achados.get("citacoes", []):
        if c["situacao"] in ("confere", "no_acervo"):
            cit.append(f"- linha {c['linha']}: ({c['citacao']}): a obra está no acervo (#{c.get('codigo', '?')}). "
                       "Isso não confirma o conteúdo da frase; ele depende do PDF e das evidências.")
        else:
            cit.append(f"- linha {c['linha']}: ({c['citacao']}): {c['detalhe']}.")
    blocos.append(("Citações do texto, conferidas no acervo (seção 3; obra fora do acervo é NÃO CONFIRMADO):", cit))
    blocos.append(("Linguagem causal (seção 3 e olhar de banca: o desenho do estudo sustenta a causa? "
                   "estudo observacional associa, não comprova):",
                   [f"- linha {c['linha']}: \"{c['frase']}\" ({', '.join(c['marcas'])})" for c in achados.get("causal", [])]))
    blocos.append(("Afirmações fortes ou genéricas sem citação (seção 4, itens 2 e 4):",
                   [f"- linha {s['linha']}: \"{s['frase']}\" ({', '.join(s['marcas'])})" for s in achados.get("sem_fonte", [])]))
    blocos.append(("Estilo (seção 4, item 1; aviso, nunca prova de uso de IA):",
                   [f"- {('linha ' + str(e['linha']) + ': ') if e['linha'] else ''}{e['tipo']}: {e['trecho']}"
                    for e in achados.get("estilo", [])]))
    linhas: list[str] = []
    for titulo, itens in blocos:
        if itens:
            linhas += [titulo] + itens[:MAX_POR_CATEGORIA]
            if len(itens) > MAX_POR_CATEGORIA:
                linhas.append(f"- (+{len(itens) - MAX_POR_CATEGORIA} do mesmo tipo)")
    vazios = [titulo.split(" (")[0].split(":")[0].lower() for titulo, itens in blocos if not itens]
    return linhas, vazios


def bloco_para_modelo(achados: dict, max_chars: int = MAX_CHARS_ACHADOS) -> str:
    """Texto que o Tutor recebe com tudo que o código já conferiu. '' quando não cabe nem o mínimo."""
    linhas, vazios = _linhas_do_modelo(achados)
    if vazios and linhas:
        linhas.append("Sem achado do código em: " + "; ".join(vazios) + ". Isso não prova que o texto está certo.")
    if not linhas:
        return "\n\nConferido pelo código, sem modelo:\n" + SEM_ACHADOS if max_chars >= len(SEM_ACHADOS) + 60 else ""
    cabeca = "\n\nConferido pelo código, sem modelo (fatos do texto e do acervo):\n"
    corpo, usados = "", 0
    for l in linhas:
        if len(cabeca) + len(corpo) + len(l) + 1 + len(INSTRUCAO_DIVISAO) + 2 > max_chars:
            break
        corpo += l + "\n"
        usados += 1
    if not usados:
        return ""
    omitidos = len(linhas) - usados
    nota = f"(+{omitidos} linhas omitidas por falta de espaço no prompt)\n" if omitidos else ""
    return cabeca + corpo + nota + INSTRUCAO_DIVISAO


def anexar_ao_prompt(sistema: str, usuario: str, achados: dict) -> str:
    """Acrescenta ao prompt do usuário o bloco do código, dentro do que ainda cabe em num_ctx.

    O prompt de montar_prompt_pre_banca já foi medido sem este bloco; aqui o bloco recebe só a folga
    que sobrou, para o Ollama não cortar o começo do prompt em silêncio.
    """
    folga_tokens = tp.TOKENS_MAX_PROMPT - tp.estimar_tokens(sistema) - tp.estimar_tokens(usuario)
    limite = min(MAX_CHARS_ACHADOS, int(folga_tokens * 3.5))
    return usuario + bloco_para_modelo(achados, limite) if limite > 0 else usuario
