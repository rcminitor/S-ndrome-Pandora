# -*- coding: utf-8 -*-
"""Tradução em lote dos PDFs do cofre para português, na GPU (Ollama).

Uso:
  python traduzir_lote.py                      # todos os PDFs ainda não traduzidos
  python traduzir_lote.py --pasta Relevantes   # só uma subpasta de PDF/
  python traduzir_lote.py --limite 3           # só os 3 primeiros pendentes (teste)
  python traduzir_lote.py "caminho\\artigo.pdf"  # um arquivo

Saída: <cofre>\\Traducoes_GPU\\<nome-do-pdf>.md, uma seção "## Página N" por página do
arquivo PDF (não a página impressa). Se for interrompido, ao rodar de novo continua
da próxima página não traduzida.

A tradução é automática: serve para LER. Nada dela vai para a tese sem conferir no PDF.
"""
import argparse
import re
import sys
import time
from pathlib import Path

import requests

from porteiro_gpu import GRANDE, reservar
from pos_traducao import corrigir
from config import IGNORAR_PASTAS, OLLAMA_URL, PASTAS_PDF, VAULT_DIR
from indexar import extrair_paginas_pdf

import os

MODELO = os.environ.get("PANDORA_TRAD_MODEL", "qwen3:14b")
SAIDA = VAULT_DIR / "Traducoes_GPU"
GLOSSARIO = Path(__file__).resolve().parent.parent / "scripts_gpu" / "glossario_traducao.txt"
PASTAS_FORA = IGNORAR_PASTAS | {"_Lixeira_Duplicatas", "_Recuperados_do_site"}
AVISO = "> Tradução automática (modelo local). Para leitura. Confira no PDF antes de citar.\n"

_EN = frozenset("the of and to in is that for with as are was were be by on this which from or an at not have has had it its their these those between than also may can".split())
_PT = frozenset("de da do das dos que para com não uma um em os as por mais como foi são ao aos pela pelo seu sua entre também mas ou se na no nas nos".split())


def ja_em_portugues(texto: str) -> bool:
    palavras = re.findall(r"[a-zçãõáéíóúâêô]+", texto.lower())
    if len(palavras) < 20:
        return False
    en = sum(p in _EN for p in palavras) / len(palavras)
    pt = sum(p in _PT for p in palavras) / len(palavras)
    return pt > 0.12 and pt > en * 3


def ler_glossario() -> str:
    if not GLOSSARIO.exists():
        return ""
    linhas = [l.strip() for l in GLOSSARIO.read_text(encoding="utf-8").splitlines()]
    termos = [l for l in linhas if l and not l.startswith(("#", "!"))]
    return "\n".join(termos)


def montar_sistema(glossario: str) -> str:
    s = (
        "Tradutor científico veterinário rigoroso. Traduza para PORTUGUÊS DO BRASIL correto e claro. "
        "NÃO invente, NÃO resuma, NÃO comente. Preserve números, siglas, porcentagens, "
        "citações (Autor, ano) e nomes próprios exatamente como no original. "
        "Responda apenas com a tradução."
    )
    if glossario:
        s += "\n\nUse sempre estes termos (origem = destino):\n" + glossario
    return s


NUM_CTX = 8192
LIMITE_CTX = 0.85  # acima disso o Ollama pode cortar o início do prompt (instruções/glossário)


class ErroModelo(RuntimeError):
    """Falha do Ollama ou da GPU: vale descarregar e recarregar o modelo."""


class ErroSaida(RuntimeError):
    """Resposta ruim (cortada, vazia, curta ou em inglês): basta tentar de novo, sem recarregar.

    `saida` guarda o texto recusado, para quem chamou decidir se usa com alerta."""

    def __init__(self, motivo: str, saida: str = ""):
        super().__init__(motivo)
        self.saida = saida


def ainda_em_ingles(texto: str) -> bool:
    palavras = re.findall(r"[a-zçãõáéíóúâêô]+", texto.lower())
    if len(palavras) < 30:
        return False
    en = sum(p in _EN for p in palavras) / len(palavras)
    pt = sum(p in _PT for p in palavras) / len(palavras)
    return en > 0.08 and en > pt


def validar_saida(original: str, saida: str, dados: dict) -> None:
    """Levanta ErroSaida se a resposta não serve; avisa se o contexto está perto do limite."""
    if dados.get("done_reason") == "length":
        raise ErroSaida("tradução cortada no limite de tokens (done_reason=length)", saida)
    usado = dados.get("prompt_eval_count") or 0
    if usado > NUM_CTX * LIMITE_CTX:
        print(f"    aviso: prompt usou {usado}/{NUM_CTX} tokens de contexto; "
              "o glossário pode estar sendo cortado", flush=True)
    if not saida:
        raise ErroSaida("resposta vazia do modelo")
    if len(original) >= 200 and len(saida) < 0.5 * len(original):
        raise ErroSaida(f"tradução curta demais ({len(saida)} de {len(original)} caracteres)", saida)
    if ainda_em_ingles(saida):
        raise ErroSaida("a resposta continua em inglês", saida)


def traduzir_pagina(texto: str, sistema: str, seed: int = 42) -> str:
    with reservar("tradução em lote", GRANDE):
        try:
            resp = _chamar(texto, sistema, seed)
            resp.raise_for_status()
            dados = resp.json()
        except requests.Timeout as exc:
            raise ErroSaida(f"tempo esgotado: {exc}") from exc
        except (requests.RequestException, ValueError) as exc:
            raise ErroModelo(str(exc)) from exc
    saida = corrigir(dados.get("message", {}).get("content", "").strip())
    validar_saida(texto, saida, dados)
    return saida


def _chamar(texto: str, sistema: str, seed: int = 42):
    return requests.post(
        f"{OLLAMA_URL}/api/chat",
        json={
            "model": MODELO,
            "stream": False,
            "think": False,
            "keep_alive": "30m",
            "messages": [
                {"role": "system", "content": sistema},
                {"role": "user", "content": texto},
            ],
            "options": {
                "temperature": 0.05,
                "num_ctx": NUM_CTX,
                # português sai ~1,3x mais longo; folga para não cortar, teto para não entrar em loop.
                # Tabela gasta mais tokens por caractere (números e '|'): teto maior, senão sai cortada.
                "num_predict": max(512, int(len(texto) * (1.0 if texto.count("|") >= 10 else 2 / 3))),
                "seed": seed,
            },
        },
        timeout=600,
    )


def reiniciar_modelo() -> None:
    """Descarrega o modelo da VRAM (keep_alive 0); a próxima chamada recarrega limpo."""
    try:
        requests.post(f"{OLLAMA_URL}/api/generate", json={"model": MODELO, "keep_alive": 0}, timeout=60)
    except Exception:
        pass
    time.sleep(10)


def traduzir_pagina_com_reset(texto: str, sistema: str, tentativas: int = 3) -> str:
    """Tenta de novo com outro seed. Só recarrega o modelo em falha do Ollama/GPU.

    Se todas as respostas forem recusadas, levanta ErroSaida com a última resposta não vazia:
    quem chama usa esse texto com alerta, em vez de parar o documento inteiro."""
    recusada = ""
    for t in range(1, tentativas + 1):
        try:
            return traduzir_pagina(texto, sistema, seed=42 + t)
        except ErroModelo as exc:
            if t == tentativas:
                raise
            print(f"    falha do modelo ({exc}); reiniciando e tentando de novo ({t}/{tentativas - 1})", flush=True)
            reiniciar_modelo()
        except ErroSaida as exc:
            recusada = exc.saida or recusada
            if t == tentativas:
                raise ErroSaida(str(exc), recusada) from exc
            print(f"    resposta recusada ({exc}); tentando de novo ({t}/{tentativas - 1})", flush=True)
            time.sleep(2)


def paginas_feitas(arquivo: Path) -> set[int]:
    if not arquivo.exists():
        return set()
    return {int(n) for n in re.findall(r"^## Página (\d+)\s*$", arquivo.read_text(encoding="utf-8"), re.M)}


def traduzir_pdf(pdf: Path, sistema: str) -> str:
    destino = SAIDA / f"{pdf.stem}.md"
    paginas = extrair_paginas_pdf(pdf)
    if not paginas:
        return "sem texto (PDF escaneado? precisa de OCR)"
    if ja_em_portugues(" ".join(t for _, t in paginas[:3])):
        return "já está em português"

    feitas = paginas_feitas(destino)
    if not destino.exists():
        destino.write_text(f"# {pdf.stem}\n\n{AVISO}\nOrigem: `{pdf.name}`\n", encoding="utf-8")
    novas = 0
    for n, texto in paginas:
        if n in feitas:
            continue
        try:
            trad = traduzir_pagina_com_reset(texto, sistema)
        except ErroSaida as exc:  # a página entra, mas marcada: não para o PDF inteiro
            trad = (f"> [!warning] Tradução recusada pela checagem ({exc}). "
                    f"Abaixo, {'a última resposta do modelo' if exc.saida else 'o texto original'}.\n\n"
                    + (exc.saida or texto))
        except Exception as exc:
            return f"parou na página {n}: {exc} (rode de novo para continuar)"
        with destino.open("a", encoding="utf-8") as f:
            f.write(f"\n## Página {n}\n\n{trad}\n")
        novas += 1
    return f"ok, {novas} páginas novas ({len(paginas)} no total)"


def listar(args) -> list[Path]:
    if args.arquivo:
        return [Path(a) for a in args.arquivo]
    achados = []
    for raiz in PASTAS_PDF:
        base = raiz / args.pasta if args.pasta else raiz  # caminho absoluto também funciona
        if not base.is_dir():
            continue
        for p in sorted(base.rglob("*.pdf")):
            if not (set(p.relative_to(base).parts[:-1]) & PASTAS_FORA):
                achados.append(p)
    return achados


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("arquivo", nargs="*")
    ap.add_argument("--pasta", help="subpasta de PDF/ (ex.: Relevantes) ou caminho completo de uma pasta")
    ap.add_argument("--limite", type=int, help="máximo de PDFs nesta rodada")
    args = ap.parse_args()

    try:
        requests.get(f"{OLLAMA_URL}/api/tags", timeout=5).raise_for_status()
    except Exception:
        print("Ollama offline. Abra o Ollama e rode de novo.")
        return 1

    SAIDA.mkdir(exist_ok=True)
    sistema = montar_sistema(ler_glossario())
    fila = listar(args)
    if args.limite:
        fila = fila[: args.limite]
    for i, pdf in enumerate(fila, 1):
        t0 = time.time()
        print(f"[{i}/{len(fila)}] {pdf.name} ...", flush=True)
        print(f"    {traduzir_pdf(pdf, sistema)} ({time.time() - t0:.0f}s)", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
