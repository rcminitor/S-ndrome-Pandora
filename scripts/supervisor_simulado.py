"""Supervisor local, exclusivamente simulado. Não importa SDKs nem lança processos."""
from __future__ import annotations

import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import sys
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parent))
from trava_sessao import CONTROLE  # noqa: E402  (pasta principal, mesmo num worktree)


AGENTES = ("claude_simulado", "codex_simulado")


def agora():
    return datetime.now(timezone.utc).isoformat()


def salvar(path, dados):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + "." + uuid.uuid4().hex + ".tmp")
    try:
        with tmp.open("x", encoding="utf-8") as f:
            json.dump(dados, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def ler(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def pedir_parada(controle=CONTROLE):
    """Latch durável independente do lock do executor; nunca limpo automaticamente."""
    controle = Path(controle)
    controle.mkdir(parents=True, exist_ok=True)
    flag = controle / "PARAR_TODOS"
    try:
        # A existência já bloqueia; inclusive se houver queda antes de escrever.
        with flag.open("x", encoding="utf-8") as f:
            f.write("Parada solicitada pelo usuário. " + agora() + "\n")
            f.flush()
            os.fsync(f.fileno())
    except FileExistsError:
        pass
    return flag


@contextmanager
def exclusividade(controle):
    controle.mkdir(parents=True, exist_ok=True)
    lock = controle / "supervisor.lock"
    token = uuid.uuid4().hex
    # Lock abandonado nunca é removido por tempo ou por tentativa de retomada.
    with lock.open("x", encoding="utf-8") as f:
        f.write(token)
    try:
        yield
    finally:
        if lock.exists() and lock.read_text(encoding="utf-8") == token:
            lock.unlink()


class Supervisor:
    def __init__(self, pasta, controle=CONTROLE):
        self.pasta = Path(pasta)
        self.controle = Path(controle)
        self.arquivo = self.pasta / "simulacao.json"

    def parado(self):
        return (self.controle / "PARAR_TODOS").exists()

    def iniciar(self, total=4):
        if type(total) is not int or not 1 <= total <= 100:
            raise ValueError("Quantidade de blocos fictícios inválida")
        with exclusividade(self.controle):
            if self.parado():
                raise RuntimeError("Parada global ativa; nenhum agente pode iniciar")
            if self.arquivo.exists():
                raise FileExistsError("Simulação já existe; use continuar")
            estado = dict(schema=1, modo="somente_simulacao", total=total,
                          proximo=0, agente=AGENTES[0], ativo=None,
                          status="pronto", confirmados=[], eventos=[], trocas=0)
            self.gravar(estado, "preparado")
            return estado

    def gravar(self, estado, evento):
        estado["eventos"].append(dict(data=agora(), evento=evento,
                                     agente=estado["agente"], bloco=estado["proximo"]))
        salvar(self.arquivo, estado)

    def validar(self, s):
        if (s.get("schema") != 1 or s.get("modo") != "somente_simulacao"
                or s.get("agente") not in AGENTES
                or type(s.get("total")) is not int or not 1 <= s["total"] <= 100
                or type(s.get("proximo")) is not int
                or not 0 <= s["proximo"] <= s["total"]
                or type(s.get("trocas")) is not int or s["trocas"] < 0
                or len(s.get("confirmados", [])) != s["proximo"]):
            raise ValueError("Checkpoint inválido; retomada bloqueada")
        for i, c in enumerate(s["confirmados"]):
            nome = f"bloco-{i}.json"
            if c.get("bloco") != i or c.get("arquivo") != nome:
                raise ValueError("Ordem ou caminho de evidência inválido")
            raw = (self.pasta / nome).read_bytes()
            if hashlib.sha256(raw).hexdigest() != c["sha256"]:
                raise ValueError("Evidência alterada; retomada bloqueada")

    def parar_estado(self, s):
        s.update(ativo=None, status="parado_usuario", agentes_bloqueados=list(AGENTES))
        self.gravar(s, "parada_global_confirmada")
        return s

    def continuar(self, executor=None):
        executor = executor or agente_ficticio
        # Somente funções locais de simulação; a CLI não aceita comandos executáveis.
        with exclusividade(self.controle):
            s = ler(self.arquivo)
            if self.parado():
                return self.parar_estado(s)
            self.validar(s)
            if s["status"] in ("concluido", "parado_usuario", "limite_trocas", "erro_bloqueante"):
                return s
            # Um ativo deixado por queda não comprova conclusão do bloco.
            s["ativo"] = None
            while s["proximo"] < s["total"]:
                if self.parado():
                    return self.parar_estado(s)
                s.update(ativo=s["agente"], status="executando")
                self.gravar(s, "bloco_iniciado")
                if self.parado():
                    return self.parar_estado(s)
                try:
                    resultado = executor(s["agente"], s["proximo"], self.parado)
                except KeyboardInterrupt:
                    resultado = "parar_usuario"
                except Exception:
                    # Exceção não classificada não autoriza outro agente.
                    resultado = "erro_bloqueante"
                if self.parado() or resultado == "parar_usuario":
                    pedir_parada(self.controle)
                    return self.parar_estado(s)
                if resultado == "ok":
                    i = s["proximo"]
                    nome = f"bloco-{i}.json"
                    salvar(self.pasta / nome, dict(bloco=i, agente=s["agente"],
                                                  conteudo="Resultado fictício; nenhum PDF lido"))
                    if self.parado():
                        return self.parar_estado(s)
                    digest = hashlib.sha256((self.pasta / nome).read_bytes()).hexdigest()
                    s["confirmados"].append(dict(bloco=i, arquivo=nome, sha256=digest))
                    s["proximo"] += 1
                    s["ativo"] = None
                    self.gravar(s, "bloco_confirmado")
                elif resultado in ("falha_transitoria", "limite_contexto", "queda_simulada"):
                    s["trocas"] += 1
                    if s["trocas"] > 4:
                        s.update(status="limite_trocas", ativo=None)
                        self.gravar(s, "trocas_esgotadas")
                        return s
                    s["agente"] = AGENTES[1] if s["agente"] == AGENTES[0] else AGENTES[0]
                    s["ativo"] = None
                    self.gravar(s, "transferencia_" + resultado)
                else:
                    s.update(ativo=None, status="aguardando" if resultado == "fim_turno" else "erro_bloqueante")
                    self.gravar(s, s["status"])
                    return s
            if self.parado():
                return self.parar_estado(s)
            s.update(status="concluido", ativo=None)
            self.gravar(s, "concluido")
            return s


def agente_ficticio(agente, bloco, cancelado):
    # Retorno imediato: nenhuma rede, subprocesso, credencial ou arquivo do acervo.
    return "parar_usuario" if cancelado() else "ok"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("acao", choices=["preparar", "continuar", "parar", "status"])
    parser.add_argument("--pasta", type=Path, default=CONTROLE / "simulacao")
    args = parser.parse_args()
    if args.acao == "parar":
        print("Parada global registrada:", pedir_parada())
        return
    supervisor = Supervisor(args.pasta)
    if args.acao == "preparar":
        s = supervisor.iniciar()
    elif args.acao == "continuar":
        s = supervisor.continuar()
    else:
        s = ler(supervisor.arquivo)
    print(json.dumps(dict(status=s["status"], proximo=s["proximo"],
                         parada_global=supervisor.parado(), modo=s["modo"]), ensure_ascii=False))


if __name__ == "__main__":
    main()
