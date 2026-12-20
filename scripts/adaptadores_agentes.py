"""Adaptadores preparados, execução real bloqueada por autorização explícita.

O executor de processos é testável com Python fictício. Não há execução ao importar.
Não liga o supervisor simulado ao acervo nem confirma leitura a partir de exit code.
"""
from __future__ import annotations

from dataclasses import dataclass
import json
import os
from pathlib import Path
import time
import uuid

from processos_windows import ProcessoProprio
from supervisor_simulado import CONTROLE, exclusividade, ler, pedir_parada, salvar


@dataclass(frozen=True)
class Plano:
    agente: str
    argv: tuple[str, ...]
    cwd: Path
    prompt: str
    modelo: str


def plano_real(agente, executavel, cwd, prompt, modelo):
    """Só monta argumentos. Não executa --help, login, versão ou inferência."""
    exe = Path(executavel)
    if agente not in ("claude", "codex") or not modelo.strip():
        raise ValueError("Agente/modelo explícitos obrigatórios")
    if not exe.is_absolute() or exe.suffix.lower() != ".exe":
        raise ValueError("Informe executável nativo absoluto; scripts e shells não são aceitos")
    if not Path(cwd).is_dir() or not prompt.strip():
        raise ValueError("Diretório e instrução obrigatórios")
    if agente == "claude":
        args = ("-p", "--output-format", "json", "--model", modelo,
                "--permission-mode", "dontAsk", "--tools", "Read,Glob,Grep",
                "--allowedTools", "Read,Glob,Grep", "--max-turns", "8",
                "--strict-mcp-config", "--mcp-config", '{"mcpServers":{}}',
                "--settings", '{"disableAllHooks":true}')
    else:
        args = ("--ask-for-approval", "never", "exec", "--sandbox", "read-only",
                "--model", modelo, "-")
    contexto = ("Respeite CONTINUIDADE_AGENTES.md e _local/continuidade/PARAR_TODOS. "
                "Não escreva a tese, não modifique arquivos nem inicie serviços. "
                "O checkpoint validado e a tarefa desta chamada seguem abaixo. "
                "Entregue resultado e pendências; não declare conclusão de páginas sem evidência.\n\n")
    return Plano(agente, (str(exe), *args), Path(cwd).resolve(), contexto + prompt, modelo)


def autorizado(controle, agente, acervo):
    try:
        a = ler(Path(controle) / "estado.json")["autorizacao"]
        campo = "executar_claude_code" if agente == "claude" else "executar_codex"
        return (a.get("ativar_adaptadores_reais") is True and a.get(campo) is True
                and (not acervo or a.get("iniciar_leitura_acervo") is True))
    except (OSError, ValueError, KeyError, TypeError):
        return False


def executar_processo(plano, pasta, controle=CONTROLE, timeout=300, permitido=lambda: True):
    """Primitiva de infraestrutura, sem fallback de agente. Mantém posse dos handles.

    O chamador real deve usar executar_real(), que verifica autorização e lock.
    Resultados não validados nunca avançam checkpoint. Logs permanecem locais.
    """
    if os.name != "nt":
        raise RuntimeError("Cancelamento verificado disponível somente no Windows")
    if not 0 < timeout <= 3600:
        raise ValueError("Prazo deve estar entre zero e uma hora")
    pasta, controle = Path(pasta), Path(controle)
    flag = controle / "PARAR_TODOS"
    if flag.exists() or not permitido():
        return {"status": "bloqueado", "encerramento_confirmado": True, "pid": None}
    run = pasta / uuid.uuid4().hex
    run.mkdir(parents=True, exist_ok=False)
    (run / "entrada.txt").write_text(plano.prompt, encoding="utf-8")
    proc = None
    resultado = {"status": "erro_bloqueante", "encerramento_confirmado": False,
                 "agente": plano.agente, "modelo": plano.modelo, "pid": None,
                 "diretorio": str(run), "checkpoint_confirmado": False}
    try:
        # Segunda checagem reduz corrida entre preparo e criação suspensa.
        if flag.exists() or not permitido():
            resultado["status"] = "bloqueado"
            resultado["encerramento_confirmado"] = True
            return resultado
        proc = ProcessoProprio(plano.argv, plano.cwd, run / "entrada.txt",
                              run / "stdout.txt", run / "stderr.txt")
        resultado.update(pid=proc.pid, imagem=proc.imagem)
        salvar(run / "processo.json", resultado)
        if flag.exists() or not permitido():
            resultado["status"] = "cancelado"
        else:
            proc.iniciar()
            inicio = time.monotonic()
            while True:
                if flag.exists() or not permitido():
                    resultado["status"] = "cancelado"
                    break
                code = proc.codigo()
                if code is not None:
                    resultado.update(status="aguardando_validacao" if code == 0 else "erro_bloqueante",
                                     exit_code=code)
                    break
                if time.monotonic() - inicio >= timeout:
                    resultado["status"] = "tempo_esgotado"
                    break
                time.sleep(0.05)
    except KeyboardInterrupt:
        pedir_parada(controle)
        resultado["status"] = "cancelado"
    except Exception as exc:
        resultado.update(status="erro_bloqueante", erro=type(exc).__name__)
    finally:
        if proc is not None:
            try:
                # Encerra descendentes restantes inclusive se o pai retornou 0.
                proc.fechar()
                resultado["encerramento_confirmado"] = True
            except Exception as exc:
                pedir_parada(controle)
                resultado.update(status="encerramento_nao_confirmado", erro=type(exc).__name__)
        if flag.exists() and resultado["encerramento_confirmado"]:
            resultado["status"] = "cancelado"
        salvar(run / "resultado.json", resultado)
    return resultado


def executar_real(plano, *, confirmar_execucao=False, acervo=True, controle=CONTROLE, timeout=300):
    """Não chamado nos testes. Exige liberação explícita em dois níveis."""
    if plano.agente not in ("claude", "codex"):
        raise ValueError("Agente real inválido")
    if confirmar_execucao is not True or not autorizado(controle, plano.agente, acervo):
        raise PermissionError("Execução real não autorizada; adaptadores permanecem inativos")
    with exclusividade(Path(controle)):
        return executar_processo(plano, Path(controle) / "execucoes", controle, timeout,
                                 lambda: autorizado(controle, plano.agente, acervo))
