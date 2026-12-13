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


def extrair_texto(pdf: Path) -> tuple[str, int]:
    with pymupdf.open(pdf) as doc:
        paginas = [p.get_text() for p in doc]
    texto = "\n".join(paginas)
    # corta as referências finais, que só gastam contexto
    for marca in ("\nReferences\n", "\nREFERENCES\n", "\nReferências\n", "\nREFERÊNCIAS\n", "\nBibliography\n"):
        i = texto.rfind(marca)
        if i > len(texto) * 0.5:
            texto = texto[:i]
            break
    if len(texto) > MAX_CHARS_INICIO + MAX_CHARS_FIM:
        texto = texto[:MAX_CHARS_INICIO] + "\n[...trecho do meio omitido...]\n" + texto[-MAX_CHARS_FIM:]
    return texto, len(paginas)


def _descarregar_outros(modelo: str) -> None:
    """Dois modelos de 14b não cabem juntos nos 16 GB: tira da placa o que não for o escolhido."""
    for m in requests.get(f"{OLLAMA_URL}/api/ps", timeout=10).json().get("models", []):
        if m["name"] != modelo:
            requests.post(f"{OLLAMA_URL}/api/generate", json={"model": m["name"], "keep_alive": 0}, timeout=60)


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
        "prompt": PROMPT + texto,
        "stream": False,
        "think": False,  # o qwen3 pensaria antes de responder: lento e verboso
        "options": {"num_ctx": NUM_CTX, "temperature": 0.2},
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
        if gerados:
            time.sleep(PAUSA_S)  # a placa esfria e os picos de consumo não se encadeiam
        gerados += 1
        t0 = time.time()
        try:
            corpo, dados = gerar(texto, a.modelo)
        except gs.GpuInsegura as e:  # placa fora do ar: insistir não adianta e pode piorar
            print(f"LOTE INTERROMPIDO em {pdf.name}: {e}")
            return 1
        except Exception as e:  # um artigo com problema não para o lote
            print(f"ERRO em {pdf.name}: {e}")
            continue
        seg = time.time() - t0
        tok_in, tok_out = dados.get("prompt_eval_count", 0), dados.get("eval_count", 0)
        destino.write_text(
            f"# Rascunho de fichamento — {pdf.stem}\n\n{AVISO}\n\n"
            f"*Arquivo:* `{pdf.name}` · {n_pag} p. · modelo `{a.modelo}` · "
            f"{time.strftime('%d/%m/%Y %H:%M')} · {seg:.0f} s\n\n{corpo}\n",
            encoding="utf-8")
        print(f"ok {pdf.name}: {seg:.0f} s, {tok_in} tokens lidos, {tok_out} gerados ({tok_out / max(seg, 1):.1f} tok/s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
