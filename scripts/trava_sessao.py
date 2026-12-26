#!/usr/bin/env python
"""Pasta única de continuidade e trava entre sessões.

Todo controle (histórico, parada global, trava) fica em `_local/continuidade/` da pasta
principal do repositório, mesmo quando o script roda dentro de um worktree.

Comandos:
  verificar  mostra parada global, trava, outras sessões do Claude Code e cópias sem commit.
             Sai com 1 se esta sessão não puder gravar.
  assumir    cria a trava responsavel.lock. Recusa com parada global, trava de outra sessão
             ou outra sessão ativa ainda não conferida.
  liberar    apaga a trava, só se for desta sessão.
  commit     usado pelos ganchos do Git: recusa o commit de uma sessão que não pode gravar ali.
  gancho     usado pelo Claude Code antes de editar um arquivo (PreToolUse em ~/.claude/settings.json).

O que a trava protege: a pasta principal do painel e o cofre. Cada worktree é da sessão que o usa e
continua livre. A parada global (PARAR_TODOS) vale em todos esses lugares.

A trava nunca vence por tempo (ver CONTINUIDADE_AGENTES.md). Se a sessão dona não existir mais,
só o Romulo autoriza apagar o arquivo.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ATIVA_S = 15 * 60      # conversa gravada há menos que isto conta como sessão ativa


def raiz_principal(raiz: Path | None = None) -> Path:
    """Pasta principal do repositório. Num worktree, `.git` é um arquivo que aponta para ela."""
    raiz = Path(raiz or Path(__file__).resolve().parents[1])
    git = raiz / ".git"
    if not git.is_file():
        return raiz
    destino = git.read_text(encoding="utf-8").partition("gitdir:")[2].strip()
    gitdir = (raiz / destino).resolve()                 # <principal>/.git/worktrees/<nome>
    principal = gitdir.parents[2]
    if gitdir.parent.name != "worktrees" or not (principal / ".git").is_dir():
        raise RuntimeError(f"Não achei a pasta principal a partir de {git}")
    return principal


RAIZ = Path(__file__).resolve().parents[1]
PRINCIPAL = raiz_principal(RAIZ)
CONTROLE = PRINCIPAL / "_local" / "continuidade"
TRAVA = CONTROLE / "responsavel.lock"
WORKTREES = PRINCIPAL / ".claude" / "worktrees"
COFRE = Path(os.environ.get("PANDORA_COFRE") or r"C:\Users\rcmin\OneDrive - IFCE\Síndrome de Pandora")


def parado() -> bool:
    return (CONTROLE / "PARAR_TODOS").exists()


def dono_da_trava() -> dict | None:
    """None sem trava. Trava ilegível também vale: devolve um dono desconhecido."""
    try:
        dono = json.loads(TRAVA.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, ValueError):
        dono = None
    return dono if isinstance(dono, dict) else {"sessao": "", "agente": "desconhecido (trava ilegível)"}


def _descrever(dono: dict) -> str:
    return (f"{dono.get('agente')} · sessão {dono.get('sessao') or '?'} · "
            f"{dono.get('tarefa') or 'tarefa não informada'} · desde {dono.get('desde_utc') or '?'}")


def _dentro(alvo: Path, pasta: Path) -> bool:
    # normcase: no Windows, C:\\Users e c:\\users são a mesma pasta
    a, p = (os.path.normcase(os.path.realpath(x)) for x in (alvo, pasta))
    return a == p or a.startswith(p.rstrip(os.sep) + os.sep)


def impedimento(sessao: str, alvo: Path) -> str:
    """Por que `sessao` não pode gravar em `alvo`. Texto vazio: pode."""
    no_worktree = _dentro(alvo, WORKTREES) or (RAIZ != PRINCIPAL and _dentro(alvo, RAIZ))
    if not (no_worktree or _dentro(alvo, PRINCIPAL) or _dentro(alvo, COFRE)):
        return ""
    if parado():
        return ("parada global ativa (PARAR_TODOS). Pare o trabalho; só o Romulo autoriza retomar "
                "e retirar o marcador.")
    dono = dono_da_trava()
    if no_worktree or dono is None or (sessao and dono.get("sessao") == sessao):
        return ""
    return (f"a trava é de outra sessão: {_descrever(dono)}. Espere ela liberar ou trabalhe em um "
            "worktree próprio. Não apague a trava sem autorização do Romulo.")


def _ultima_gravacao(sessao: str) -> str:
    """Ajuda o Romulo a decidir sobre uma trava esquecida. Não libera nada."""
    if not sessao:
        return "sessão dona não identificada"
    marcas = [arq.stat().st_mtime for arq in _pasta_das_conversas().glob(f"*/{sessao}.jsonl")]
    if not marcas:
        return "conversa da dona não encontrada no Claude Code (pode ser Codex ou Antigravity)"
    minutos = int((time.time() - max(marcas)) // 60)
    return f"conversa da dona gravada há {minutos // 60} h {minutos % 60:02d} min"


def _pasta_das_conversas() -> Path:
    return Path(os.environ.get("PANDORA_SESSOES_CLAUDE") or Path.home() / ".claude" / "projects")


def outras_sessoes(sessao: str) -> list[str]:
    """Conversas do Claude Code neste projeto com gravação recente. Não enxerga Codex nem Antigravity."""
    base = _pasta_das_conversas()
    slug = re.sub(r"[^A-Za-z0-9]", "-", str(PRINCIPAL))
    ativas = []
    for pasta in base.glob(slug + "*"):
        if pasta.name != slug and not pasta.name.startswith(slug + "--claude-worktrees-"):
            continue
        for arq in pasta.glob("*.jsonl"):
            idade = time.time() - arq.stat().st_mtime
            if arq.stem != sessao and idade < ATIVA_S:
                onde = pasta.name.removeprefix(slug).removeprefix("--claude-worktrees-") or "pasta principal"
                ativas.append(f"{arq.stem} ({onde}, há {int(idade // 60)} min)")
    return sorted(ativas)


def _git(pasta: Path, *args: str) -> str:
    r = subprocess.run(["git", "-C", str(pasta), *args], capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=60)
    if r.returncode:
        raise RuntimeError(f"git {args[0]} em {pasta}: {r.stderr.strip()}")
    return r.stdout


def copias_sem_commit(pasta: Path) -> tuple[int, list[str], list[str]]:
    """(commits atrás da main, arquivos sem commit iguais aos da main, arquivos sem commit só daqui)."""
    atras = int(_git(pasta, "rev-list", "--count", "HEAD..main"))
    iguais, daqui = [], []
    campos = iter(_git(pasta, "status", "--porcelain", "-z", "--untracked-files=all").split("\0"))
    for campo in campos:
        if not campo:
            continue
        nome = campo[3:]
        if campo[0] in "RC":
            next(campos, None)                          # nome antigo do arquivo renomeado
        try:
            igual = (pasta / nome).is_file() and (
                _git(pasta, "hash-object", "--", nome) == _git(pasta, "rev-parse", f"main:{nome}"))
        except RuntimeError:                            # o arquivo não existe na main
            igual = False
        (iguais if igual else daqui).append(nome)
    return atras, iguais, daqui


def _relatar_copias() -> None:
    pastas = [Path(linha[9:]) for linha in _git(PRINCIPAL, "worktree", "list", "--porcelain").splitlines()
              if linha.startswith("worktree ")]
    for pasta in pastas:
        if not pasta.is_dir():
            continue
        atras, iguais, daqui = copias_sem_commit(pasta)
        if atras or iguais or daqui:
            print(f"{pasta.name}{' (esta pasta)' if pasta.resolve() == RAIZ else ''}:")
        if atras:
            print(f"  {atras} commit{'s' if atras > 1 else ''} atrás da main; atualizar antes de gravar")
        if iguais:
            print(f"  já está na main: {', '.join(iguais)}")
        if daqui:
            print(f"  só nesta pasta, sem commit: {', '.join(daqui)}")


def verificar(sessao: str) -> int:
    dono = dono_da_trava()
    minha = bool(dono and sessao and dono.get("sessao") == sessao)
    print(f"pasta de controle: {CONTROLE}")
    print(f"PARAR_TODOS: {'PRESENTE: pare e não limpe' if parado() else 'ausente'}")
    print(f"trava: {'livre' if dono is None else _descrever(dono) + (' (esta sessão)' if minha else '')}")
    if dono is not None and not minha:
        print(f"  {_ultima_gravacao(dono.get('sessao') or '')}")
        if RAIZ != PRINCIPAL and not parado():
            print("  neste worktree você pode editar e fazer commit; a pasta principal e o cofre estão reservados")
    print(f"outras sessões do Claude Code ativas: {'; '.join(outras_sessoes(sessao)) or 'nenhuma'}")
    print("Codex e Antigravity só aparecem aqui se tiverem criado a trava.")
    _relatar_copias()
    return int(parado() or (dono is not None and not minha))


def assumir(sessao: str, agente: str, tarefa: str, conferida: str = "") -> int:
    if not sessao:
        print("RECUSADO: informe --sessao (não há CLAUDE_CODE_SESSION_ID neste ambiente)")
        return 2
    if parado():
        print("RECUSADO: parada global ativa (PARAR_TODOS)")
        return 1
    ativas = outras_sessoes(sessao)
    dono = dono_da_trava()
    if dono is None and ativas and not conferida.strip():
        print("RECUSADO: há outra sessão ativa: " + "; ".join(ativas))
        print('Veja o que ela faz. Se não for o mesmo trabalho, repita com --outra-sessao-conferida "o que ela faz".')
        return 1
    dados = {"sessao": sessao, "agente": agente, "tarefa": tarefa, "pasta": str(RAIZ),
             "desde_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
             "outra_sessao_conferida": conferida}
    CONTROLE.mkdir(parents=True, exist_ok=True)
    try:
        with TRAVA.open("x", encoding="utf-8") as f:    # criação exclusiva: só uma sessão consegue
            f.write(json.dumps(dados, ensure_ascii=False))
    except FileExistsError:
        dono = dono_da_trava() or {}
        if dono.get("sessao") == sessao:
            print(f"trava já é desta sessão: {_descrever(dono)}")
            return 0
        print(f"RECUSADO: trava de {_descrever(dono)}")
        print(_ultima_gravacao(dono.get("sessao") or ""))
        print(f"Se essa sessão não existir mais, peça ao Romulo autorização para apagar {TRAVA}")
        return 1
    print(f"trava criada: {_descrever(dados)}")
    return 0


def liberar(sessao: str) -> int:
    dono = dono_da_trava()
    if dono is None:
        print("não havia trava")
        return 0
    if not sessao or dono.get("sessao") != sessao:
        print(f"RECUSADO: a trava não é desta sessão: {_descrever(dono)}")
        return 1
    TRAVA.unlink()
    print("trava liberada")
    return 0


def commit(sessao: str) -> int:
    """Gancho do Git, na pasta do commit. Sem sessão (Romulo no terminal, painel, vigia) só avisa."""
    motivo = impedimento(sessao, Path.cwd())
    if motivo:
        print(f"[trava] {'COMMIT RECUSADO' if sessao else 'AVISO'}: {motivo}")
    return int(bool(motivo and sessao))


def gancho() -> int:
    """PreToolUse do Claude Code: recusa a edição pela resposta em JSON, sempre com código 0.

    Erro inesperado sai com 1, que o Claude Code relata sem bloquear: defeito aqui não pode
    impedir o trabalho em outros projetos.
    """
    dados = json.loads(sys.stdin.buffer.read().decode("utf-8"))
    entrada = dados.get("tool_input") or {}
    nome = entrada.get("file_path") or entrada.get("notebook_path")
    if not nome:
        return 0
    motivo = impedimento(dados.get("session_id") or "", Path(dados.get("cwd") or ".") / nome)
    if motivo:
        print(json.dumps({"hookSpecificOutput": {      # ASCII: não depende da codificação do terminal
            "hookEventName": "PreToolUse", "permissionDecision": "deny",
            "permissionDecisionReason": f"Trava do projeto Síndrome de Pandora: {motivo}"}}))
    return 0


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("gancho")
    for nome in ("verificar", "assumir", "liberar", "commit"):
        s = sub.add_parser(nome)
        s.add_argument("--sessao", default=os.environ.get("CLAUDE_CODE_SESSION_ID", ""),
                       help="identificação da sessão; no Claude Code é automática")
        if nome == "assumir":
            s.add_argument("--agente", required=True)
            s.add_argument("--tarefa", required=True)
            s.add_argument("--outra-sessao-conferida", default="", metavar="O_QUE_ELA_FAZ")
    a = p.parse_args()
    if a.cmd == "gancho":
        return gancho()
    if a.cmd == "commit":
        return commit(a.sessao)
    if a.cmd == "assumir":
        return assumir(a.sessao, a.agente, a.tarefa, a.outra_sessao_conferida)
    return verificar(a.sessao) if a.cmd == "verificar" else liberar(a.sessao)


if __name__ == "__main__":
    sys.exit(main())
