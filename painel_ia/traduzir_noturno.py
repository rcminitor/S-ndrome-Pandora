# -*- coding: utf-8 -*-
"""Pré-tradução noturna dos trechos de PDF do índice, para o "Traduzir PT" do painel responder na hora.

Enche o mesmo cache do painel (cache_traducao.py). Retoma de onde parou (o cache é o estado),
traduz um trecho por vez com a vez dada pelo porteiro da GPU (uma tarefa grande por vez; o Tutor
ou o painel entram entre um trecho e outro) e para sozinho no horário limite.

Uso:
  python traduzir_noturno.py                 # até 06:30
  python traduzir_noturno.py --ate 05:00
  python traduzir_noturno.py --max 3         # teste curto
  python traduzir_noturno.py --situacao      # quantos já estão no cache
"""

import argparse
import datetime as dt
import sqlite3
import sys
import time

import psutil

import cache_traducao
from config import BASE_DIR, DB_PATH
from indexar import limpar_texto_pdf
from porteiro_gpu import GpuOcupada
from traduzir_lote import ja_em_portugues

LOG = BASE_DIR / "traduzir_noturno.log"
# Primeiro o que mais se lê na tese
PRIORIDADE = ["Primordiais", "Relevantes", "Primeiras Leituras"]


def artigo_em_traducao() -> bool:
    """O Traduzir_Noite.bat (traduzir_artigo.py) está rodando? Ele segura a placa por horas e
    só consegue a vez se esta tarefa não pegar a GPU de novo logo após cada trecho."""
    for proc in psutil.process_iter(["cmdline"]):
        try:
            cmd = " ".join(proc.info["cmdline"] or [])
        except (psutil.Error, TypeError):
            continue
        if "traduzir_artigo.py" in cmd and "--aplicar" not in cmd and "--montar" not in cmd:
            return True
    return False


def trechos() -> list[str]:
    con = sqlite3.connect(DB_PATH)
    linhas = con.execute(
        "select d.caminho_relativo, k.pagina, k.indice_chunk, k.texto from chunks k "
        "join documentos d on d.id = k.doc_id where d.categoria = 'PDF'").fetchall()
    con.close()

    def peso(caminho: str) -> int:
        return next((i for i, p in enumerate(PRIORIDADE) if p.lower() in caminho.lower()), len(PRIORIDADE))

    linhas.sort(key=lambda r: (peso(r[0]), r[0], r[1], r[2]))
    vistos, saida = set(), []
    for *_, texto in linhas:
        t = limpar_texto_pdf(texto)  # o mesmo texto que o painel manda, para a chave bater
        if t and t not in vistos and not ja_em_portugues(t):
            vistos.add(t)
            saida.append(t)
    return saida


def log(msg: str) -> None:
    linha = f"{dt.datetime.now():%Y-%m-%d %H:%M:%S} {msg}"
    print(linha, flush=True)
    with LOG.open("a", encoding="utf-8") as f:
        f.write(linha + "\n")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ate", default="06:30", help="hora limite HH:MM")
    ap.add_argument("--max", type=int, default=0, help="no máximo N trechos (teste)")
    ap.add_argument("--situacao", action="store_true")
    a = ap.parse_args()

    todos = trechos()
    cache = cache_traducao.ler_cache()
    faltam = [t for t in todos if cache_traducao.chave(t) not in cache]
    if a.situacao:
        print(f"{len(todos) - len(faltam)}/{len(todos)} trechos já traduzidos; faltam {len(faltam)}.")
        return 0

    agora = dt.datetime.now()
    hh, mm = map(int, a.ate.split(":"))
    fim = agora.replace(hour=hh, minute=mm, second=0, microsecond=0)
    if fim <= agora:
        fim += dt.timedelta(days=1)
    log(f"início: faltam {len(faltam)} de {len(todos)}; para às {fim:%H:%M}")

    feitos = alertas = 0
    for t in faltam:
        if dt.datetime.now() >= fim or (a.max and feitos >= a.max):
            break
        if artigo_em_traducao():
            log("tradução de artigos em andamento; cedo a placa por 5 min")
            time.sleep(300)
            continue
        try:
            _, al, _ = cache_traducao.traduzir(t)
        except GpuOcupada as exc:
            log(f"GPU ocupada, espero 5 min: {exc}")
            time.sleep(300)
            continue
        except Exception as exc:  # um trecho ruim não derruba a noite
            log(f"erro num trecho, sigo: {exc}")
            continue
        feitos += 1
        alertas += bool(al)
    log(f"fim: {feitos} traduzidos ({alertas} com alerta); faltam {len(faltam) - feitos}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
