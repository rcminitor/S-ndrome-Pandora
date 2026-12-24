#!/usr/bin/env python
"""Histórico comum dos agentes (Claude Code, Codex, Antigravity, outros).

Comandos:
  ler        mostra parada global, responsável, autorização vigente e os últimos eventos.
  registrar  acrescenta UMA linha ao histórico (e, com --cofre, ao Registro de uso de IA).

Regras que evitam atrapalhar os outros agentes:
- só acrescenta (modo "a"); nunca reescreve, nunca apaga;
- não usa responsavel.lock nem escreve em estado.json (esse protocolo é de quem
  assume o acervo; ver CONTINUIDADE_AGENTES.md);
- uma linha por chamada, gravada de uma vez, então duas sessões ao mesmo tempo não se misturam;
- não grava texto de artigo, tradução, credencial nem raciocínio interno.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from trava_sessao import CONTROLE as CONT  # noqa: E402  (pasta principal, mesmo num worktree)

HISTORICO = CONT / "historico.jsonl"
COFRE = Path(r"C:\Users\rcmin\OneDrive - IFCE\Síndrome de Pandora")
REGISTRO_IA = COFRE / "Notas" / "Registro de uso de IA.md"
MAX_CAMPO = 600


def _lerjson(caminho: Path) -> dict:
    try:
        return json.loads(caminho.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def ler(n: int) -> int:
    parada = CONT / "PARAR_TODOS"
    print(f"PARAR_TODOS: {'PRESENTE — pare e não limpe' if parada.exists() else 'ausente'}")
    lock = CONT / "responsavel.lock"
    print(f"responsavel.lock: {lock.read_text(encoding='utf-8').strip() if lock.exists() else 'ausente'}")
    est = _lerjson(CONT / "estado.json")
    aut = est.get("autorizacao", {})
    print(f"fase: {est.get('fase')} | revisão: {est.get('revisao')} | tarefa: {est.get('tarefa')}")
    print(f"instrução vigente: {aut.get('instrucao_vigente')}")
    print(f"próxima ação: {est.get('proxima_acao')}")
    print(f"\nÚltimos {n} eventos de {HISTORICO.name}:")
    if not HISTORICO.exists():
        print("  (histórico ainda vazio)")
        return 0
    linhas = HISTORICO.read_text(encoding="utf-8").splitlines()[-n:]
    for linha in linhas:
        try:
            e = json.loads(linha)
        except ValueError:
            print(f"  [linha ilegível] {linha[:120]}")
            continue
        pend = f" | PENDENTE: {e['pendente']}" if e.get("pendente") else ""
        print(f"  {e.get('data_utc','?')[:16]} {e.get('agente')} ({e.get('modelo')}): "
              f"{e.get('tarefa')} → {e.get('alvo')} | {e.get('resultado')}{pend}")
    return 0


def _curto(texto: str | None) -> str:
    texto = " ".join((texto or "").split())
    return texto if len(texto) <= MAX_CAMPO else texto[: MAX_CAMPO - 1] + "…"


def registrar(a: argparse.Namespace) -> int:
    agora = datetime.now(timezone.utc)
    evento = {
        "data_utc": agora.isoformat(timespec="seconds"),
        "agente": a.agente,
        "modelo": a.modelo,
        "tarefa": _curto(a.tarefa),
        "alvo": _curto(a.alvo),
        "resultado": _curto(a.resultado),
        "pendente": _curto(a.pendente),
        "autorizado_por": _curto(a.autorizado_por),
    }
    CONT.mkdir(parents=True, exist_ok=True)
    with HISTORICO.open("a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(evento, ensure_ascii=False) + "\n")
    print(f"registrado em {HISTORICO}")
    if a.cofre:
        if not REGISTRO_IA.exists():
            print("aviso: Registro de uso de IA.md não encontrado; só o histórico local foi gravado", file=sys.stderr)
            return 1
        data = agora.astimezone().strftime("%d/%m/%Y")
        cel = lambda s: _curto(s).replace("|", "/")  # noqa: E731
        linha = (f"| {data} | {cel(a.agente)} ({cel(a.modelo)}) | {cel(a.categoria or a.tarefa)} | "
                 f"{cel(a.alvo)} | {cel(a.resultado)} | {cel(a.autorizado_por)} | "
                 f"{cel(a.pendente) or 'Sem pendência registrada'} |\n")
        with REGISTRO_IA.open("a", encoding="utf-8", newline="") as f:
            f.write("\n" + linha)
        print("linha acrescentada em Notas/Registro de uso de IA.md (sem commit no cofre)")
    return 0


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("ler")
    s.add_argument("-n", type=int, default=15)
    r = sub.add_parser("registrar")
    for campo in ("agente", "modelo", "tarefa", "alvo", "resultado"):
        r.add_argument(f"--{campo}", required=True)
    r.add_argument("--pendente", default="")
    r.add_argument("--autorizado-por", default="Pedido do pesquisador")
    r.add_argument("--categoria", default="")
    r.add_argument("--cofre", action="store_true", help="também acrescenta ao Registro de uso de IA do cofre")
    a = p.parse_args()
    return ler(a.n) if a.cmd == "ler" else registrar(a)


if __name__ == "__main__":
    sys.exit(main())
