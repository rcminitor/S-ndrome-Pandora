# -*- coding: utf-8 -*-
"""Rascunho de fichamento por artigo, gerado no modelo local (Ollama na RTX 5060 Ti).

Lê todos os PDFs de uma pasta e grava um .md por artigo com: referência, objetivo,
método, achados, limites e uso na tese. Tudo sai marcado "a conferir no original":
é um ponto de partida para a leitura, nunca um fichamento pronto para o cofre.

Uso:
    python painel_ia/fichar_rascunho.py "<pasta com PDFs>" [--saida <pasta>] [--refazer] [--modelo qwen3:14b]

Por padrão os rascunhos vão para <pasta>/_rascunhos_fichamento/ (fora deste repositório,
que é público). Um PDF que já tem rascunho é pulado, salvo com --refazer.
"""
from __future__ import annotations

import argparse
import subprocess
import sys
import time
from pathlib import Path

import pymupdf
import requests

sys.path.insert(0, str(Path(__file__).resolve().parent))
from config import LLM_MODEL_ENV, OLLAMA_URL  # noqa: E402
import gpu_segura as gs  # noqa: E402
import porteiro_gpu  # noqa: E402
from porteiro_gpu import GRANDE, reservar  # noqa: E402

REPO = Path(__file__).resolve().parent.parent
NUM_CTX = 12288          # cabe com o modelo de 14b dentro do orçamento GRANDE do porteiro
MAX_CHARS_INICIO = 26000  # ~7 mil tokens: resumo, introdução, método e resultados
MAX_CHARS_FIM = 7000      # discussão/conclusão (antes das referências)
AVISO = "> ⚠️ **RASCUNHO GERADO POR IA LOCAL — a conferir no original.** Nada aqui entra na tese sem conferência no PDF; páginas, números e citações são NÃO CONFIRMADOS."

PROMPT = """Você é um assistente de pesquisa de doutorado. Leia o artigo abaixo e escreva, em português do Brasil, um rascunho de fichamento em Markdown, com exatamente estas seções:

## Referência
(autores, ano, título, periódico, DOI — só o que aparece no texto; o que faltar escreva "não identificado")

## Objetivo

## Método
(desenho, amostra, instrumentos, análise)

## Principais achados
(em tópicos; números apenas se estiverem no texto)

## Limites
(os declarados pelos autores e, separados com "Observação do rascunho:", os que você notar)

## Uso na tese
(como o artigo pode servir a uma tese sobre a Síndrome de Pandora em gatos: estresse, ambiente, doença do trato urinário inferior felino, manejo; diga se o uso é direto ou indireto)

Regras: não invente nada que não esteja no texto; quando não souber, escreva "não identificado no trecho lido". Não use frases de efeito. Não copie parágrafos inteiros.

ARTIGO:
"""


FATORES_TEXTO = (1.0, 0.6, 0.4)  # fração do trecho do artigo enviada a cada tentativa


def extrair_texto(pdf: Path, fator: float = 1.0) -> tuple[str, int]:
    with pymupdf.open(pdf) as doc:
        paginas = [p.get_text() for p in doc]
    texto = "\n".join(paginas)
    # PDF com camada de texto ilegível (Stephens 2000): usa o OCR guardado ao lado, <nome>.ocr.txt
    ocr = pdf.with_suffix(".ocr.txt")
    if ocr.exists():
        texto = ocr.read_text(encoding="utf-8")
    # corta as referências finais, que só gastam contexto
    for marca in ("\nReferences\n", "\nREFERENCES\n", "\nReferências\n", "\nREFERÊNCIAS\n", "\nBibliography\n"):
        i = texto.rfind(marca)
        if i > len(texto) * 0.5:
            texto = texto[:i]
            break
    inicio, fim = int(MAX_CHARS_INICIO * fator), int(MAX_CHARS_FIM * fator)
    if len(texto) > inicio + fim:
        texto = texto[:inicio] + "\n[...trecho do meio omitido...]\n" + texto[-fim:]
    return texto, len(paginas)


def foi_cortado(dados: dict) -> bool:
    """O Ollama corta em silêncio o prompt que não cabe em num_ctx e fica só com a metade final
    (6146 tokens com num_ctx 12288): some o começo do artigo, com a referência e as instruções.
    Visto em 13/12/2026 em textos em português e cheios de fórmulas (lima2018, Stephens 2000)."""
    return abs(dados.get("prompt_eval_count", 0) - NUM_CTX // 2) <= 8


SECOES = ("## Referência", "## Objetivo", "## Método", "## Principais achados", "## Limites", "## Uso na tese")


def _descarregar_outros(modelo: str) -> None:
    """Dois modelos de 14b não cabem juntos nos 16 GB: tira da placa o que não for o escolhido."""
    for m in requests.get(f"{OLLAMA_URL}/api/ps", timeout=10).json().get("models", []):
        if m["name"] != modelo:
            requests.post(f"{OLLAMA_URL}/api/generate", json={"model": m["name"], "keep_alive": 0}, timeout=60)


LEMBRETE = """

FIM DO ARTIGO. Agora escreva o rascunho de fichamento em português do Brasil, com exatamente as seis seções pedidas no início (## Referência, ## Objetivo, ## Método, ## Principais achados, ## Limites, ## Uso na tese), seguindo as regras dadas. Não acrescente outras seções nem ofereça ajuda no final."""

PAUSA_S = 20
LIMITE_POTENCIA_W = 150  # mínimo aceito pela RTX 5060 Ti (padrão de fábrica: 180 W)


def avisar_potencia() -> None:
    """Só avisa: baixar o limite pede administrador (nvidia-smi -pl 150)."""
    try:
        saida = subprocess.run(["nvidia-smi", "--query-gpu=power.limit", "--format=csv,noheader,nounits"],
                               capture_output=True, text=True, timeout=15).stdout
        limite = float(saida.strip().splitlines()[0])
    except (OSError, ValueError, IndexError, subprocess.TimeoutExpired):
        return
    if limite > LIMITE_POTENCIA_W + 1:
        print(f"AVISO: a placa está limitada a {limite:.0f} W; para lotes, o recomendado é {LIMITE_POTENCIA_W} W "
              f"(como administrador: nvidia-smi -pl {LIMITE_POTENCIA_W}).")


def gerar(texto: str, modelo: str) -> tuple[str, dict]:
    corpo = {
        "model": modelo,
        # as instruções se repetem depois do artigo: num texto longo (sobretudo em português) o modelo
        # perdia as seções pedidas e fazia um resumo livre (lima2018, 13/12/2026)
        "prompt": PROMPT + texto + LEMBRETE,
        "stream": False,
        "think": False,  # o qwen3 pensaria antes de responder: lento e verboso
        # teto e penalidade de repetição: nas fórmulas do Stephens 2000 o modelo entrava em laço
        # até estourar o tempo (11/12 e 13/12/2026); um rascunho normal tem 600 a 1.800 tokens
        "options": {"num_ctx": NUM_CTX, "temperature": 0.2, "num_predict": 2500, "repeat_penalty": 1.15},
    }
    with reservar("rascunho de fichamento", GRANDE):
        _descarregar_outros(modelo)
        r = requests.post(f"{OLLAMA_URL}/api/generate", json=corpo, timeout=900)
    r.raise_for_status()
    dados = r.json()
    return dados["response"].strip(), dados


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("pasta", type=Path)
    ap.add_argument("--saida", type=Path)
    ap.add_argument("--refazer", action="store_true")
    ap.add_argument("--modelo", default=LLM_MODEL_ENV, help=f"modelo do Ollama (padrão: {LLM_MODEL_ENV})")
    a = ap.parse_args()
    porteiro_gpu.MODELO_GRANDE = a.modelo  # o modelo já carregado não conta de novo no orçamento de VRAM

    saida = a.saida or a.pasta / "_rascunhos_fichamento"
    if saida.resolve().is_relative_to(REPO):
        sys.exit("A saída não pode ficar dentro do repositório do painel (ele é público).")
    pdfs = sorted(a.pasta.glob("*.pdf"))
    if not pdfs:
        sys.exit(f"Nenhum PDF em {a.pasta}")
    saida.mkdir(parents=True, exist_ok=True)
    avisar_potencia()

    gerados = 0
    for pdf in pdfs:
        destino = saida / f"{pdf.stem}.md"
        if destino.exists() and not a.refazer:
            print(f"pulado (já existe): {pdf.name}")
            continue
        texto, n_pag = extrair_texto(pdf)
        if len(texto.strip()) < 500:
            print(f"SEM TEXTO (PDF escaneado? precisa de OCR): {pdf.name}")
            continue
        t0 = time.time()
        corpo = None
        for fator in FATORES_TEXTO:  # se o Ollama cortar o texto, tenta de novo com um trecho menor
            if gerados:
                time.sleep(PAUSA_S)  # a placa esfria e os picos de consumo não se encadeiam
            gerados += 1
            texto, _ = extrair_texto(pdf, fator)
            try:
                corpo, dados = gerar(texto, a.modelo)
            except gs.GpuInsegura as e:  # placa fora do ar: insistir não adianta e pode piorar
                print(f"LOTE INTERROMPIDO em {pdf.name}: {e}")
                return 1
            except Exception as e:  # um artigo com problema não para o lote
                print(f"ERRO em {pdf.name}: {e}")
                corpo = None
                break
            if not foi_cortado(dados):
                break
        if corpo is None:
            continue
        seg = time.time() - t0
        tok_in, tok_out = dados.get("prompt_eval_count", 0), dados.get("eval_count", 0)
        alertas = []
        if foi_cortado(dados):
            alertas.append("> ⛔ **O Ollama cortou o começo do artigo** mesmo com o trecho reduzido: referência e "
                           "objetivo podem estar inventados. Refazer com outro modelo ou fichar à mão.")
        elif fator < 1:
            alertas.append(f"> ℹ️ Artigo longo: o modelo leu {fator:.0%} do trecho habitual (início e fim do texto).")
        faltam = [s for s in SECOES if s not in corpo]
        if faltam:
            alertas.append("> ⛔ **Formato fora do pedido**: faltam " + ", ".join(faltam) + ". Rascunho pouco confiável.")
        destino.write_text(
            f"# Rascunho de fichamento — {pdf.stem}\n\n{AVISO}\n\n" + "".join(x + "\n\n" for x in alertas) +
            f"*Arquivo:* `{pdf.name}` · {n_pag} p. · modelo `{a.modelo}` · "
            f"{time.strftime('%d/%m/%Y %H:%M')} · {seg:.0f} s\n\n{corpo}\n",
            encoding="utf-8")
        if alertas:
            print(f"ATENÇÃO {pdf.name}: " + " | ".join(x.split("**")[1] if "**" in x else "texto reduzido" for x in alertas))
        print(f"ok {pdf.name}: {seg:.0f} s, {tok_in} tokens lidos, {tok_out} gerados ({tok_out / max(seg, 1):.1f} tok/s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
