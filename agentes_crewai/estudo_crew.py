"""
Equipe CrewAI de estudo — Síndrome de Pandora
=============================================

Três agentes que ajudam a aprender um tema da tese usando SÓ o que já está
no acervo (inventário + fichamentos), com gasto mínimo de tokens:

  1. Tutor      — explica o tema em dois níveis (acadêmico e simples).
  2. Examinador — transforma a explicação em flashcards (vão para o site).
  3. Revisor    — aponta afirmações sem fonte do acervo (regra da tese).

Como economiza tokens
---------------------
  * Contexto compacto: nunca manda PDF. Monta "cartões" curtos a partir de
    dados_inventario.js (+ trecho opcional de um fichamento), com teto de
    caracteres (CONTEXTO_MAX_CHARS).
  * Modelo por agente: só o Tutor usa o modelo mais forte; Examinador e
    Revisor usam o modelo barato.
  * Teto de saída por agente (max_tokens) e temperatura baixa.
  * Cada tarefa recebe apenas o que precisa (o Examinador confere as siglas no trecho da fonte).
  * Sem memória de longo prazo, sem delegação, no máximo 2 iterações.
  * Cache em disco: a mesma pergunta com o mesmo contexto custa zero.
  * Relatório de tokens em saidas/uso_tokens.csv a cada execução.

Uso
---
    cd agentes_crewai
    pip install -r requirements.txt
    copy .env.exemplo .env      (e preencha a chave NO .env desta pasta)
    python estudo_crew.py "eixo HHA e adrenais"
    python estudo_crew.py "eixo HHA" --codigos 50,51 --fichamento "..\\..\\Fichamentos\\51 — Fichamento — From FUS to Pandora syndrome.md"
    python estudo_crew.py "enriquecimento ambiental" --simular   (mostra o contexto e a estimativa de tokens, sem chamar o modelo)
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import re
import sys
import unicodedata
from datetime import datetime
from pathlib import Path
from typing import Literal

from dotenv import dotenv_values
from pydantic import BaseModel, Field

import contexto_cofre
import ia

AQUI = Path(__file__).resolve().parent
RAIZ = AQUI.parent
CACHE = AQUI / ".cache"
SAIDAS = AQUI / "saidas"
INVENTARIO = RAIZ / "dados_inventario.js"
FLASHCARDS_JS = RAIZ / "dados_flashcards.js"

# Configuração lida SÓ do .env desta pasta (nada de variável global).
CFG = {
    "MODELO_TUTOR": "anthropic/claude-sonnet-5",
    "MODELO_BARATO": "anthropic/claude-haiku-4-5-20251001",
    "LLM_BASE_URL": "",
    "LLM_API_KEY": "",
    "RESERVA_API_KEY": "",
    "CONTEXTO_MAX_CHARS": "6000",
    "MAX_TOKENS_TUTOR": "900",
    "MAX_TOKENS_BARATO": "600",
    "MAX_CARTOES": "5",
    **{k: v for k, v in dotenv_values(AQUI / ".env").items() if v is not None},
}

REGRAS = (
    "Regras da tese: use APENAS os cartões fornecidos. Não invente autor, ano, "
    "página, número, amostra ou resultado. O que não estiver nos cartões recebe "
    "'NÃO CONFIRMADO'. Cite o código da fonte entre colchetes, ex.: [50]. "
    "Diferencie o que o artigo afirma de interpretação sua. Responda em português."
)


# ------------------------------------------------------------ contexto
def sem_acento(t: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", t.lower()) if unicodedata.category(c) != "Mn")


def carregar_inventario() -> list[dict]:
    txt = INVENTARIO.read_text(encoding="utf-8-sig")
    return json.loads(txt[txt.index("["): txt.rindex("]") + 1])


def escolher_fontes(inv: list[dict], tema: str, codigos: list[str], limite: int) -> list[dict]:
    if codigos:
        return [a for a in inv if a["codigo"] in codigos][:limite]
    termos = [t for t in re.findall(r"\w{3,}", sem_acento(tema))]
    def pontos(a: dict) -> int:
        alvo = sem_acento(" ".join(a.get(k, "") for k in ("titulo", "grupo", "porQueLer", "comoUsar")))
        bonus = 2 if "fichamento concluido" in a.get("status", "") else 0
        return sum(alvo.count(t) for t in termos) + (bonus if termos else 0)
    ranqueadas = sorted(inv, key=pontos, reverse=True)
    return [a for a in ranqueadas if pontos(a) > 0][:limite]


def cartao(a: dict) -> str:
    corta = lambda t, n: (t or "").strip()[:n]
    return (
        f"[{a['codigo']}] {corta(a['titulo'], 140)} ({a['ano']}) — {a['status']}\n"
        f"  por que ler: {corta(a.get('porQueLer'), 260)}\n"
        f"  como usar: {corta(a.get('comoUsar'), 220)}\n"
        f"  tipo de estudo: {corta(a.get('tipoEstudo'), 160)}\n"
        f"  procedência da referência: {corta(a.get('procedencia'), 80)}"
    )


def montar_contexto(tema: str, codigos: list[str], fichamento: str | None) -> tuple[str, list[str]]:
    teto = int(CFG["CONTEXTO_MAX_CHARS"])
    fontes = escolher_fontes(carregar_inventario(), tema, codigos, int(CFG["MAX_CARTOES"]))
    status_cofre = {f["codigo"]: f["status"] for f in contexto_cofre.fontes()}
    for a in fontes:                                   # o status que vale é o da nota no cofre
        a["status"] = status_cofre.get(a["codigo"], a["status"])
    partes = [cartao(a) for a in fontes]
    if fichamento:
        texto = Path(fichamento).read_text(encoding="utf-8")
        texto = re.sub(r"\n{3,}", "\n\n", re.sub(r"^---.*?---", "", texto, flags=re.S))  # tira frontmatter
        partes.append("TRECHO DE FICHAMENTO (conferido pelo pesquisador):\n" + texto)
    ctx = "\n\n".join(partes)
    if len(ctx) > teto:
        ctx = ctx[:teto] + "\n[contexto cortado no teto de caracteres]"
    fich = contexto_cofre.fichamentos(tema, codigos=[a["codigo"] for a in fontes])
    if fich:                                           # fichamentos do cofre: lidos no PDF, com página
        ctx += "\n\nFICHAMENTOS DO COFRE (conferidos no PDF — prefira-os aos cartões):\n" + fich
    return ctx, [a["codigo"] for a in fontes]


# ------------------------------------------------------------ saídas
class Flashcard(BaseModel):
    pergunta: str
    resposta: str = Field(description="curta, até 2 frases")
    fonte: str = Field(description="código entre colchetes, ex. [50], ou NÃO CONFIRMADO")


class Baralho(BaseModel):
    cards: list[Flashcard]


def gravar_flashcards(tema: str, cards: list[dict]) -> None:
    atuais = []
    if FLASHCARDS_JS.exists():
        t = FLASHCARDS_JS.read_text(encoding="utf-8")
        atuais = json.loads(t[t.index("["): t.rindex("]") + 1])
    vistos = {c["pergunta"] for c in atuais}
    hoje = datetime.now().date().isoformat()
    atuais += [{**c, "tema": tema, "data": hoje} for c in cards if c["pergunta"] not in vistos]
    FLASHCARDS_JS.write_text(
        "// Gerado por agentes_crewai/estudo_crew.py — revise antes de usar na tese.\n"
        "window.DADOS_FLASHCARDS = " + json.dumps(atuais, ensure_ascii=False, indent=1) + ";\n",
        encoding="utf-8",
    )


def registrar_uso(tema: str, uso: dict, do_cache: bool) -> None:
    SAIDAS.mkdir(exist_ok=True)
    arq = SAIDAS / "uso_tokens.csv"
    novo = not arq.exists()
    with arq.open("a", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        if novo:
            w.writerow(["data", "tema", "prompt_tokens", "completion_tokens", "total_tokens", "cache"])
        w.writerow([datetime.now().isoformat(timespec="seconds"), tema,
                    uso.get("prompt_tokens", 0), uso.get("completion_tokens", 0),
                    uso.get("total_tokens", 0), "sim" if do_cache else "não"])


# ------------------------------------------------------------ equipe
def criar_llm(papel: str, max_tokens: int):
    return ia.criar_llm(CFG, papel, max_tokens)


REGRA_SIGLAS = (
    "Quando o trecho da fonte usar apenas uma sigla, copie somente a sigla, inclusive na versão "
    "simples e nas perguntas e respostas. Só escreva o nome por extenso se a própria fonte "
    "o associar explicitamente à sigla. Nesse caso, copie a expressão como aparece no trecho. "
    "Não complete de memória, não traduza a expansão nem troque uma sigla por outra.")
TUTOR = "Professor de fisiologia felina e comportamento. " + REGRAS + " " + REGRA_SIGLAS
EXAMINADOR = "Faz perguntas curtas de revisão ativa. " + REGRAS + " " + REGRA_SIGLAS
REVISOR = "Confere cada frase contra os cartões. " + REGRAS
PEDIDO_EXPLICAR = (
    "Tema: {tema}\n\nCARTÕES DO ACERVO:\n{contexto}\n\n"
    "Explique o tema em até 250 palavras (nível acadêmico) e depois em até 100 palavras "
    "para um leigo. Termine com 'O que ainda falta ler:' listando códigos relevantes.")
FORMATO_EXPLICAR = "Markdown com as seções: Explicação acadêmica · Versão simples · O que ainda falta ler"
PEDIDO_CARTOES = (
    "Crie 5 flashcards de revisão ativa sobre a explicação. Confira a grafia de cada sigla "
    "no trecho abaixo. Se a explicação trouxer uma expansão ausente do trecho, use apenas "
    "a sigla no flashcard. Pergunte pelos achados do artigo; evite perguntas de definição "
    "ou de identificação de siglas.\n\nTRECHO DA FONTE:\n{contexto}")


LUTS_FONTE = "sinais do trato urinário inferior"
LUTS_TROCA = "distúrbios do trato urinário inferior"


def fonte_define_luts(contexto: str) -> bool:
    texto = re.sub(r"[*_`]", "", contexto).casefold()
    return bool(re.search(rf"\b{LUTS_FONTE}\s*\(LUTS\)|\bLUTS\s*\(\s*{LUTS_FONTE}\s*\)", texto, re.I))


def pedido_tutor(tema: str, contexto: str) -> str:
    pedido = PEDIDO_EXPLICAR.format(tema=tema, contexto=contexto)
    pedido += ("\nAo mencionar FIC ou FUS, escreva apenas FIC ou FUS, inclusive na versão simples. "
               "Evite tanto 'nome por extenso (sigla)' quanto 'sigla (nome por extenso)'.")
    if fonte_define_luts(contexto):
        pedido += f"\nNa primeira menção, copie literalmente «{LUTS_FONTE} (LUTS)». Depois use LUTS."
    return pedido


def conferir_siglas_tutor(texto: str, contexto: str) -> str:
    limpo = re.sub(r"[*_`]", "", texto)
    if re.search(r"\(\s*(?:FIC|FUS)\s*\)|\b(?:FIC|FUS)\s*(?:\(\s*[A-Za-zÀ-ÿ]|significa\b|por extenso\b)", limpo, re.I):
        return "Reescreva a explicação mantendo FIC e FUS apenas como siglas, sem acrescentar seus nomes."
    primeira = re.search(r"\bLUTS\b", limpo)
    if primeira and fonte_define_luts(contexto):
        if (not limpo[:primeira.start()].endswith(LUTS_FONTE + " (")
                or not limpo[primeira.end():].startswith(")")
                or re.search(rf"\b{LUTS_TROCA}\s*\(LUTS\)|\bLUTS\s*\(\s*{LUTS_TROCA}", limpo, re.I)):
            return f"Na primeira menção, escreva exatamente «{LUTS_FONTE} (LUTS)». Depois use apenas LUTS."
    return ""


def preservar_siglas(texto: str, contexto: str) -> str:
    """Retira a glosa em SIGLA (nome por extenso) quando o par não aparece na fonte."""
    fonte = re.sub(r"[*_`]", "", contexto)
    palavra = r"[^\W\d_]+(?:-[^\W\d_]+)*"
    par = rf"(?P<sigla>\b[A-Z][A-Z0-9-]{{1,11}})(?P<marca>\*\*|__|`)?[ \t]*\((?P<nome>{palavra}(?:[ \t]+{palavra}){{1,11}})\)"

    def abreviar(m: re.Match) -> str:
        sigla = re.escape(m["sigla"])
        nome = r"\s+".join(map(re.escape, m["nome"].split()))
        if re.search(rf"\b{nome}\s*\({sigla}\)|\b{sigla}\s*[(—–:]\s*{nome}\b", fonte, re.I):
            return m[0]
        return m["sigla"] + (m["marca"] or "")

    return re.sub(par, abreviar, texto)


class Pendencia(BaseModel):
    trecho: str
    motivo: Literal["afirmação sem apoio", "generalização", "expansão sem apoio", "código incorreto"]


class Parecer(BaseModel):
    pendencias: list[Pendencia]


PEDIDO_REVISAR = (
    "FONTES PARA CONFERÊNCIA:\n{contexto}\n\nRevise a explicação e cada pergunta e resposta dos "
    "flashcards. Use exclusivamente as fontes acima como evidência. Liste cada afirmação sem apoio "
    "ou com código errado. Para cada sigla escrita por extenso (também em traduções e perguntas), "
    "confira se a fonte citada associa essa sigla à expressão exata. Trocar o substantivo da "
    "definição, inclusive 'sinais' por 'distúrbios', exige apontar a divergência e citar a redação da fonte. "
    "A simples ocorrência da sigla ou de um código de fonte não sustenta a expansão. Quando faltar "
    "apoio, identifique o item, cite a sigla e a expansão usada e marque NÃO CONFIRMADO. Só proponha "
    "uma correção se a fonte fornecida trouxer a forma por extenso. FIC e FUS isoladas dispensam "
    "comentário. Não acrescente definições. Confira o grupo observado, o diagnóstico e o alcance "
    "de afirmações de frequência. Retorne pendencias com trecho literal do material revisado e motivo. "
    "Inclua só erros ou afirmações sem apoio. Se tudo tiver apoio, devolva pendencias vazia.")


def formatar_parecer(parecer: Parecer, explicacao: str, cards: list[dict]) -> str:
    # O modelo seleciona um trecho e uma categoria; nunca escreve prosa no parecer publicado.
    itens = [explicacao, *(c[k] for c in cards for k in ("pergunta", "resposta"))]
    def normalizar(s: str) -> str:
        return " ".join(re.sub(r"[*_`]", "", s).split())
    textos = [normalizar(t) for t in itens]
    linhas = []
    for p in parecer.pendencias:
        trecho = normalizar(p.trecho)
        if trecho and any(trecho in t for t in textos):
            linhas.append(f"- {p.motivo.capitalize()} — «{trecho}».")
        else:
            linhas.append("- O revisor propôs uma pendência sem localizar o trecho. Requer conferência.")
    return "\n".join(dict.fromkeys(linhas)) or "Sem problemas."


def revisar_local(contexto: str, explicacao: str, baralho: Baralho) -> tuple[str, int]:
    pedido = (PEDIDO_REVISAR.format(contexto=contexto) + f"\n\nEXPLICAÇÃO:\n{explicacao}"
              + "\n\nFLASHCARDS PARA REVISÃO:\n" + baralho.model_dump_json())
    parecer, tokens = ia.pedir_json(CFG, "barato", max(1200, int(CFG["MAX_TOKENS_BARATO"])),
                                    REVISOR, pedido, Parecer)
    return formatar_parecer(parecer, explicacao, [c.model_dump() for c in baralho.cards]), tokens


def conferir_expansoes(contexto: str, resultado: dict) -> None:
    """Exige evidência textual para pares explícitos. Uma tradução pode exigir revisão humana."""
    sigla = r"[A-Z][A-Z0-9-]{1,11}"
    palavra = r"[^\W\d_]+(?:-[^\W\d_]+)*"
    fontes = re.sub(r"[*_`]", "", contexto)

    def consta(forma: str, abreviatura: str) -> bool:
        nome = re.escape(forma)
        sig = re.escape(abreviatura)
        return bool(re.search(rf"\b{nome}\s*\({sig}\)|\b{sig}\s*(?:\(\s*|[—–:]\s*){nome}\b",
                              fontes, re.I))

    itens = [("Explicação", resultado["explicacao"])]
    for i, card in enumerate(resultado["cards"], 1):
        itens.extend((f"Flashcard {i}, {campo}", card[campo]) for campo in ("pergunta", "resposta"))
    avisos = []
    luts_definida = fonte_define_luts(contexto)
    for item, texto in itens:
        texto = re.sub(r"[*_`]", "", texto)
        if "Banfield" in fontes and '"cystitis"' in fontes:
            for frase in re.split(r"(?<=[.!?])\s+|\n", texto):
                frequencia = r"(?:um|o)\s+diagnóstico\s+(?:mais\s+)?(?:comum|frequente)"
                if re.search(rf"\bFIC\s+(?:ainda\s+)?(?:é|seja|era|foi|seria)\s+{frequencia}\b"
                             rf"|\b{frequencia}\s+(?:em\s+clínicas(?:\s+veterinárias)?\s+)?(?:é|era|foi)\s+(?:a\s+)?FIC\b",
                             frase, re.I):
                    avisos.append(f"- {item} — Generalização sem apoio: «{frase.strip()}». "
                                  "O trecho de Banfield situa ‘cystitis’ entre os diagnósticos mais comuns "
                                  "e restringe o primeiro lugar aos distúrbios urinários desse grupo.")
        if luts_definida and re.search(
                rf"\b{LUTS_TROCA}\s*\(LUTS\)|\bLUTS\s*(?:\(|significa\s+|[—–:]\s*){LUTS_TROCA}\b",
                texto, re.I):
            avisos.append(f"- {item} — LUTS: «{LUTS_TROCA}» troca «sinais» por «distúrbios». "
                          f"A fonte traz «{LUTS_FONTE}».")
        for m in re.finditer(rf"\(({sigla})\)", texto):
            # O início da expressão pode estar no meio de uma frase. Compare os sufixos
            # anteriores à sigla, preservando palavras de ligação como 'do' e 'de'.
            antes = re.search(rf"{palavra}(?:[ \t]+{palavra}){{0,11}}[ \t]*$", texto[:m.start()])
            if not antes:
                continue
            termos = antes.group().split()
            if not any(consta(" ".join(termos[j:]), m[1]) for j in range(max(1, len(termos) - 1))):
                avisos.append(f"- {item} — «{antes.group().strip()} ({m[1]})»: NÃO CONFIRMADO no trecho fornecido.")
        for m in re.finditer(rf"\b({sigla})\s*\(({palavra}(?:\s+{palavra}){{1,11}})\)", texto):
            if not consta(m[2], m[1]):
                avisos.append(f"- {item} — «{m[0]}»: NÃO CONFIRMADO no trecho fornecido.")
    if avisos:
        resultado["revisao_modelo"] = resultado["revisao"]
        parecer = resultado["revisao"]
        if parecer.startswith("- "):
            avisos.append(parecer)
        resultado["revisao"] = "**Revisão pendente.**\n\n" + "\n".join(avisos)


def rodar_local(tema: str, contexto: str) -> dict:
    """A mesma equipe na GPU, sem o CrewAI: cada passo espera a vez no porteiro, com o contexto certo.
    Se só um dos papéis for local, o outro continua na nuvem (quem escolhe é o ia.py)."""
    pedido = pedido_tutor(tema, contexto) + "\n\nFormato: " + FORMATO_EXPLICAR
    mensagens = [{"role": "system", "content": TUTOR}, {"role": "user", "content": pedido}]
    t1 = 0
    for _ in range(3):
        explicacao, tokens = ia.conversar(CFG, "forte", int(CFG["MAX_TOKENS_TUTOR"]), mensagens, 0.2)
        t1 += tokens
        erro = conferir_siglas_tutor(explicacao, contexto)
        if not erro:
            break
        mensagens = [*mensagens[:2], {"role": "assistant", "content": explicacao},
                     {"role": "user", "content": erro + " Entregue novamente o texto completo."}]
    else:
        raise ValueError("Explicação do Tutor reprovada na conferência de siglas: " + erro)
    explicacao = preservar_siglas(explicacao, contexto)
    baralho, t2 = ia.pedir_json(
        CFG, "barato", max(1200, int(CFG["MAX_TOKENS_BARATO"])), EXAMINADOR,
        f"EXPLICAÇÃO:\n{explicacao}\n\n{PEDIDO_CARTOES.format(contexto=contexto)}\n\nEm 'fonte', o código entre colchetes, ex. [50], ou NÃO "
        'CONFIRMADO. Formato: {"cards": [{"pergunta": "...", "resposta": "...", "fonte": "[50]"}]}', Baralho)
    for card in baralho.cards:
        card.pergunta = preservar_siglas(card.pergunta, contexto)
        card.resposta = preservar_siglas(card.resposta, contexto)
    revisao, t3 = revisar_local(contexto, explicacao, baralho)
    return {"explicacao": explicacao, "cards": [c.model_dump() for c in baralho.cards], "revisao": revisao,
            "uso": {"total_tokens": t1 + t2 + t3}}


def rodar(tema: str, contexto: str) -> dict:
    if any(ia.modelo_local(CFG, papel) for papel in ("forte", "barato")):
        return rodar_local(tema, contexto)
    from crewai import Agent, Crew, Process, Task

    forte = criar_llm("forte", int(CFG["MAX_TOKENS_TUTOR"]))
    barato = criar_llm("barato", int(CFG["MAX_TOKENS_BARATO"]))
    comum = dict(allow_delegation=False, max_iter=2, memory=False, verbose=False, respect_context_window=True)

    tutor = Agent(role="Tutor", goal="Ensinar o tema com precisão e clareza",
                  backstory=TUTOR, llm=forte, **comum)
    examinador = Agent(role="Examinador", goal="Criar flashcards fiéis à explicação",
                       backstory=EXAMINADOR, llm=barato, **comum)
    revisor = Agent(role="Revisor de rastreabilidade", goal="Achar afirmações sem fonte",
                    backstory=REVISOR, llm=barato, **comum)

    def validar_tutor(saida):
        erro = conferir_siglas_tutor(saida.raw, contexto)
        return (False, erro) if erro else (True, saida.raw)

    t_explicar = Task(
        description=pedido_tutor(tema, contexto),
        expected_output=FORMATO_EXPLICAR,
        guardrail=validar_tutor,
        agent=tutor,
    )
    t_cards = Task(
        description=PEDIDO_CARTOES.format(contexto=contexto),
        expected_output="JSON com a lista 'cards' (pergunta, resposta, fonte)",
        agent=examinador, context=[t_explicar], output_pydantic=Baralho,
    )
    t_revisar = Task(
        description=PEDIDO_REVISAR.format(contexto=contexto),
        expected_output="Pendências com trechos literais e motivo.",
        output_pydantic=Parecer,
        agent=revisor, context=[t_explicar, t_cards],
    )

    crew = Crew(agents=[tutor, examinador, revisor], tasks=[t_explicar, t_cards, t_revisar],
                process=Process.sequential, cache=True, memory=False)
    crew.kickoff()
    m = crew.usage_metrics
    cards = [c.model_dump() for c in t_cards.output.pydantic.cards] if t_cards.output.pydantic else []
    parecer = t_revisar.output.pydantic or Parecer.model_validate_json(t_revisar.output.raw)
    return {
        "explicacao": t_explicar.output.raw,
        "cards": cards,
        "revisao": formatar_parecer(parecer, t_explicar.output.raw, cards),
        "uso": {"prompt_tokens": m.prompt_tokens, "completion_tokens": m.completion_tokens, "total_tokens": m.total_tokens},
    }


# ------------------------------------------------------------ principal
def main() -> None:
    ap = argparse.ArgumentParser(description="Equipe de estudo CrewAI — Síndrome de Pandora")
    ap.add_argument("tema")
    ap.add_argument("--codigos", default="", help="códigos do inventário separados por vírgula (ex.: 50,51)")
    ap.add_argument("--fichamento", help="caminho de um fichamento .md para incluir (resumido)")
    ap.add_argument("--simular", action="store_true", help="mostra o contexto e a estimativa de tokens, sem chamar o modelo")
    ap.add_argument("--sem-cache", action="store_true")
    a = ap.parse_args()

    codigos = [c.strip() for c in a.codigos.split(",") if c.strip()]
    contexto, usados = montar_contexto(a.tema, codigos, a.fichamento)
    if not usados and not a.fichamento:
        sys.exit("Nenhuma fonte do inventário casou com o tema. Use --codigos ou outras palavras.")

    estimativa = len(contexto) // 4  # ~4 caracteres por token
    print(f"Fontes usadas: {', '.join(usados) or '—'} · contexto ≈ {estimativa} tokens")
    if a.simular:
        print("\n" + contexto)
        print(f"\nEstimativa da execução completa: ≈ {estimativa * 3 + 900} tokens de entrada "
              f"(o contexto vai para os três agentes) + até {int(CFG['MAX_TOKENS_TUTOR']) + 2 * int(CFG['MAX_TOKENS_BARATO'])} de saída.")
        return

    chave = hashlib.sha256(json.dumps([a.tema, contexto, CFG["MODELO_TUTOR"], CFG["MODELO_BARATO"],
                                       REGRA_SIGLAS, PEDIDO_CARTOES, PEDIDO_REVISAR, "revisao-frequencia-v2"]).encode()).hexdigest()[:16]
    arq_cache = CACHE / f"{chave}.json"
    do_cache = arq_cache.exists() and not a.sem_cache
    if do_cache:
        res = json.loads(arq_cache.read_text(encoding="utf-8"))
        res["uso"] = {}
        print("(resposta do cache — 0 tokens)")
    else:
        res = ia.com_reserva(CFG, lambda: rodar(a.tema, contexto), "equipe de estudo")
        conferir_expansoes(contexto, res)
        CACHE.mkdir(exist_ok=True)
        arq_cache.write_text(json.dumps(res, ensure_ascii=False), encoding="utf-8")

    SAIDAS.mkdir(exist_ok=True)
    slug = re.sub(r"[^a-z0-9]+", "-", sem_acento(a.tema)).strip("-")[:50]
    saida = SAIDAS / f"{datetime.now():%Y-%m-%d}_{slug}.md"
    cards_md = "\n".join(f"- **{c['pergunta']}** — {c['resposta']} {c['fonte']}" for c in res["cards"])
    saida.write_text(
        f"# {a.tema}\n\nFontes do acervo usadas: {', '.join(usados)}\n\n{res['explicacao']}\n\n"
        f"## Flashcards\n{cards_md}\n\n## Revisão de rastreabilidade\n{res['revisao']}\n\n"
        "> Texto gerado por IA a partir dos cartões do inventário. Confira no PDF antes de usar na tese.\n",
        encoding="utf-8",
    )
    gravar_flashcards(a.tema, res["cards"])
    registrar_uso(a.tema, res["uso"], do_cache)
    print(f"Gravado: {saida.relative_to(AQUI)} · {len(res['cards'])} flashcards · tokens: {res['uso'].get('total_tokens', 0)}")


if __name__ == "__main__":
    main()
