# -*- coding: utf-8 -*-
"""Prompt do Tutor de Tese (pré-banca) no modelo local.

Segue as regras da skill `tutor-escrita-tese` do cofre (.claude/skills/tutor-escrita-tese):
o tutor corrige o português explicando a regra, confere o conteúdo contra as evidências,
pergunta antes de reescrever e nunca escreve o texto da tese no lugar do Romulo.

Também lê do cofre o "Perfil de escrita do Romulo" (só as seções úteis ao tutor, com teto
de tamanho) e controla o tamanho do prompt: o Ollama corta em silêncio o que não cabe em
num_ctx, então aqui o corte é feito antes, com aviso.

Sem dependências do Ollama nem da GPU: dá para testar em qualquer máquina.
"""
from __future__ import annotations

import re
from pathlib import Path

NUM_CTX = 12288               # o mesmo de fichar_rascunho.py; cabe no orçamento GRANDE do porteiro
NUM_PREDICT = 1800            # teto da resposta do tutor
TOKENS_MAX_PROMPT = NUM_CTX - NUM_PREDICT - 400   # folga para o modelo de chat do Ollama
MAX_TRECHOS = 4
MAX_CHARS_TRECHO = 1500
MAX_CHARS_HISTORICO = 3000
MAX_CHARS_PERFIL = 2500

PERFIL_REL = Path("Notas") / "Perfil de escrita do Romulo.md"
# Seções do perfil que o tutor usa (o resto do perfil é para quem escreve, não para quem corrige).
SECOES_PERFIL = ("NÃO copiar", "Erros recorrentes de português", "Correções feitas por ele")

REGRAS_TUTOR = """Você é o Tutor de escrita da tese do Romulo (doutorado na UFC) sobre Síndrome de Pandora em felinos. Responda sempre em português do Brasil, com linguagem simples.

O texto é do Romulo. Você ensina, aponta e explica. Você NÃO escreve a tese por ele e NÃO reescreve o parágrafo inteiro.

Regra acima de todas: nada de referência, página, número, resultado ou citação que não esteja nas evidências fornecidas. O que não puder ser conferido recebe NÃO CONFIRMADO, nunca um palpite. Interpretação sua, que não está na fonte, vai marcada como "Interpretação minha".

O Romulo é disléxico e pediu que todo erro de português seja corrigido. Erro de grafia é padrão a aprender, sem tom de cobrança. Se o mesmo erro aparecer mais de uma vez, diga que é recorrente e dê a regra uma vez só.

Analise em camadas, nesta ordem:
A. Português: ortografia, acentuação, crase, concordância verbal e nominal, regência, pontuação, palavras trocadas ou repetidas e vícios de tese (frase longa demais, "o mesmo" como pronome, gerúndio encadeado, "a nível de"). Para cada erro: o trecho original, a forma correta e a regra em uma frase.
B. Coerência e argumento: ideia central do parágrafo, salto lógico, conclusão mais forte que o desenho do estudo (estudo observacional associa, não comprova), termo técnico sem definição na primeira vez, frase genérica ("diversos autores", "vários estudos") sem dizer quais, fila de resumos ("Fulano fez X. Beltrano fez Y.") no lugar da evolução das ideias.
C. Conteúdo: confira cada afirmação contra as evidências fornecidas e rotule como confirmada (com arquivo e página), NÃO CONFIRMADO ou contradita (dizer pela fonte e onde). Se o achado é de outro estudo citado pela fonte, diga que é fonte secundária. O agrupamento em Núcleo 1 e Núcleo 2 é proposto pela tese, não pelos autores.
D. Método: faça perguntas antes de propor solução e feche com uma única próxima ação."""

FORMATO_RESPOSTA = """Responda exatamente nestas 5 seções, sem texto antes delas:
1. **Português** (uma linha por erro: "trecho original" → "forma correta" — regra. Se não houver erro, escreva "Nenhum erro encontrado.").
2. **O que já está no bom caminho** (acertos de argumento e clareza).
3. **O que falta neste texto** (evidência, página, contraponto metodológico ou ligação com a tese; rotule cada afirmação como confirmada, NÃO CONFIRMADO ou contradita).
4. **Olhar de banca** (2 objeções reais que um avaliador faria sobre este trecho).
5. **Perguntas do Tutor** (até 3 perguntas diretas e, no fim, a única próxima ação)."""


def estimar_tokens(texto: str) -> int:
    """Estimativa conservadora para português e inglês técnico (~3,5 caracteres por token)."""
    return int(len(texto) / 3.5) + 1


def _secao_markdown(texto: str, titulo: str) -> str:
    """Devolve a seção cujo título (##, ### ou ####) começa com `titulo`, até o próximo título de nível igual ou maior."""
    linhas = texto.splitlines()
    inicio, nivel = None, 0
    for i, linha in enumerate(linhas):
        m = re.match(r"^(#{2,4})\s+(.*)$", linha)
        if not m:
            continue
        if inicio is None:
            if m.group(2).strip().lower().startswith(titulo.lower()):
                inicio, nivel = i, len(m.group(1))
        elif len(m.group(1)) <= nivel:
            return "\n".join(linhas[inicio:i]).strip()
    return "\n".join(linhas[inicio:]).strip() if inicio is not None else ""


def _tabela_tem_linhas(secao: str) -> bool:
    """Tabela só com cabeçalho e separador não ajuda o tutor."""
    linhas_tabela = [l for l in secao.splitlines() if l.strip().startswith("|")]
    return len(linhas_tabela) > 2


def carregar_perfil(vault_dir: Path | None) -> str:
    """Extrai do perfil de escrita as seções úteis ao tutor, com teto de tamanho. Sem perfil, devolve ''."""
    if not vault_dir:
        return ""
    caminho = Path(vault_dir) / PERFIL_REL
    if not caminho.exists():
        return ""
    texto = caminho.read_text(encoding="utf-8", errors="replace")
    partes = []
    for titulo in SECOES_PERFIL:
        secao = _secao_markdown(texto, titulo)
        if not secao:
            continue
        if "|" in secao and not _tabela_tem_linhas(secao):
            continue
        partes.append(secao)
    perfil = "\n\n".join(partes)
    if len(perfil) > MAX_CHARS_PERFIL:
        perfil = perfil[:MAX_CHARS_PERFIL].rsplit("\n", 1)[0] + "\n[perfil cortado no teto de tamanho]"
    return perfil


def _cortar(texto: str, limite: int) -> tuple[str, bool]:
    texto = (texto or "").strip()
    if len(texto) <= limite:
        return texto, False
    return texto[:limite].rsplit(" ", 1)[0] + " [...]", True


def montar_prompt_pre_banca(
    rascunho: str,
    capitulo: str = "",
    trechos: list[dict] | None = None,
    resposta_aluno: str = "",
    historico_tutor: str = "",
    perfil: str = "",
) -> tuple[str, str, list[str]]:
    """Monta (prompt_sistema, prompt_usuario, avisos). Os avisos vão para a tela do Romulo.

    Levanta ValueError quando nem o texto sozinho cabe no modelo.
    """
    avisos: list[str] = []
    trechos = list(trechos or [])

    sistema = REGRAS_TUTOR
    if perfil:
        sistema += (
            "\n\nDo perfil de escrita do Romulo (use para apontar vícios e erros que ele já teve; "
            "não é texto para copiar):\n" + perfil
        )

    if len(trechos) > MAX_TRECHOS:
        avisos.append(f"Usei só as {MAX_TRECHOS} primeiras evidências do dossiê de {len(trechos)}, para caber na memória do modelo.")
        trechos = trechos[:MAX_TRECHOS]

    blocos, cortados = [], 0
    for t in trechos:
        texto, cortado = _cortar(t.get("texto", ""), MAX_CHARS_TRECHO)
        cortados += cortado
        blocos.append(f"- [{t.get('arquivo', '?')} | p. {t.get('pagina', '?')}]: {texto}")
    if cortados:
        avisos.append(f"{cortados} evidência(s) foram encurtadas; confira o trecho inteiro no PDF antes de usar.")

    bloco_dialogo = ""
    if historico_tutor and resposta_aluno:
        historico, cortado = _cortar(historico_tutor, MAX_CHARS_HISTORICO)
        if cortado:
            avisos.append("A orientação anterior foi encurtada para caber na memória do modelo.")
        bloco_dialogo = (
            f"\n\nOrientação anterior do Tutor:\n{historico}\n\n"
            f"Resposta do Romulo às perguntas:\n\"\"\"\n{resposta_aluno.strip()}\n\"\"\"\n"
            "Corrija também o português da resposta dele (seção 1). Diga se ele está no bom caminho, "
            "o que ainda falta amarrar e faça novas perguntas se necessário."
        )

    def montar_usuario(blocos_usados: list[str]) -> str:
        evid = "\n".join(blocos_usados) or "(Nenhuma evidência anexada. Avalie português, estrutura e clareza, e marque como NÃO CONFIRMADO toda afirmação que precisa de fonte.)"
        return (
            f"Capítulo de contexto: {capitulo or 'Não especificado'}\n\n"
            f"Texto escrito pelo Romulo:\n\"\"\"\n{rascunho.strip()}\n\"\"\"\n\n"
            f"Evidências recuperadas do acervo:\n{evid}"
            f"{bloco_dialogo}\n\n{FORMATO_RESPOSTA}"
        )

    usuario = montar_usuario(blocos)
    # Se ainda não couber, tira evidências do fim em vez de deixar o Ollama cortar o começo.
    while blocos and estimar_tokens(sistema) + estimar_tokens(usuario) > TOKENS_MAX_PROMPT:
        blocos.pop()
        usuario = montar_usuario(blocos)
        if not any("Tirei evidências" in a for a in avisos):
            avisos.append("Tirei evidências do dossiê porque o texto ficou grande demais para o modelo.")
    if estimar_tokens(sistema) + estimar_tokens(usuario) > TOKENS_MAX_PROMPT:
        raise ValueError("O texto é grande demais para uma análise só. Mande um parágrafo ou uma seção curta por vez.")

    return sistema, usuario, avisos
