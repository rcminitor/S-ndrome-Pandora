"""Botão Desligar do Painel IA. Usa só portas livres; nunca toca nas portas 8000 e 8765."""
import ast
import os
from pathlib import Path
import signal
import socket
import subprocess
import sys
import time
import types
import unittest
from unittest.mock import Mock, patch

RAIZ = Path(__file__).resolve().parents[1]

NETSTAT = """
  Proto  Endereço local         Endereço externo       Estado          PID
  TCP    127.0.0.1:8000         0.0.0.0:0              ESCUTANDO       592
  TCP    127.0.0.1:8000         127.0.0.1:49566        ESTABELECIDA    592
  TCP    127.0.0.1:49566        127.0.0.1:8000         ESTABELECIDA    9916
  TCP    127.0.0.1:18000        0.0.0.0:0              ESCUTANDO       77
  TCP    127.0.0.1:8765         0.0.0.0:0              ESCUTANDO       32364
"""


def funcoes():
    # Importar servidor.py inicia rotinas e escreve no cofre real.
    arvore = ast.parse((RAIZ / "painel_local/servidor.py").read_text(encoding="utf-8"))
    nomes = {"_porta_ativa", "_pids_na_porta", "_esperar_porta_fechar", "_encerrar_porta", "desligar_ia_local", "pelo_celular"}
    corpo = [n for n in arvore.body if isinstance(n, ast.FunctionDef) and n.name in nomes]
    for n in corpo:
        n.decorator_list = []
    ns = dict(socket=socket, subprocess=subprocess, os=os, signal=signal, time=time, _IA_LOCAL_PROC=None,
              abort=Mock(side_effect=RuntimeError), jsonify=lambda d: d,
              REMOTO="", request=types.SimpleNamespace(remote_addr="127.0.0.1", host="127.0.0.1:8765"))
    futuro = ast.parse("from __future__ import annotations").body
    exec(compile(ast.Module(body=futuro + corpo, type_ignores=[]), "servidor_isolado", "exec"), ns)
    return ns


class DesligarIA(unittest.TestCase):
    def setUp(self):
        self.ns = funcoes()

    def test_acha_so_quem_escuta_na_porta_em_qualquer_idioma(self):
        with patch.object(subprocess, "run", return_value=Mock(stdout=NETSTAT.encode("cp850"))):
            self.assertEqual(self.ns["_pids_na_porta"](8000), {592})

    def test_avisa_quando_o_processo_continua_ligado(self):
        self.ns["_encerrar_porta"] = lambda porta: False
        corpo, codigo = self.ns["desligar_ia_local"]()
        self.assertEqual(codigo, 500)
        self.assertFalse(corpo["ok"])
        self.assertIn("continua ligado", corpo["erro"])

    def test_confirma_quando_desligou(self):
        self.ns["_encerrar_porta"] = lambda porta: True
        self.assertEqual(self.ns["desligar_ia_local"](), {"ok": True})

    def test_porta_ja_fechada_conta_como_desligado(self):
        self.ns["_porta_ativa"] = lambda porta: False
        self.assertTrue(self.ns["_encerrar_porta"](1))

    @unittest.skipUnless(sys.platform == "win32", "o painel local só roda no Windows")
    def test_encerra_um_processo_de_verdade_em_porta_livre(self):
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            porta = s.getsockname()[1]
        proc = subprocess.Popen([sys.executable, "-m", "http.server", str(porta), "--bind", "127.0.0.1"],
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.addCleanup(lambda: proc.poll() is None and proc.kill())
        for _ in range(50):
            if self.ns["_porta_ativa"](porta):
                break
            time.sleep(0.1)
        self.assertTrue(self.ns["_encerrar_porta"](porta))
        self.assertIsNotNone(proc.wait(timeout=5))


if __name__ == "__main__":
    unittest.main()
