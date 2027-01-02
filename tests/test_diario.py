"""Diário do painel: erros e paradas ficam no arquivo. Usa processos e pasta próprios, sem servidor nem cofre."""
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
BASE = """
import sys, threading, time
from pathlib import Path
sys.path.insert(0, {pasta!r})
import diario, falhas
arq = Path({arq!r})
diario.iniciar(arq); diario.ligou(arq, intervalo=0.2)
"""


class Diario(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.arq = Path(tmp.name) / "_local" / "painel.log"

    def comando(self, corpo):
        codigo = BASE.format(pasta=str(RAIZ / "painel_local"), arq=str(self.arq)) + corpo
        return [sys.executable, "-c", codigo]

    def rodar(self, corpo=""):
        subprocess.run(self.comando(corpo), capture_output=True, timeout=30)
        return self.arq.read_text(encoding="utf-8")

    def test_parada_normal_nao_vira_alerta(self):
        self.assertIn("Painel desligado: o programa terminou", self.rodar())
        self.assertNotIn("parou sem aviso", self.rodar())

    def test_desligar_pelo_botao_e_sair_na_hora(self):
        texto = self.rodar("import os; diario.parou('botão'); os._exit(0)")
        self.assertIn("Painel desligado: botão", texto)
        self.assertNotIn("parou sem aviso", self.rodar())

    def test_encerrado_por_fora_aparece_na_partida_seguinte(self):
        p = subprocess.Popen(self.comando("time.sleep(30)"), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        sinal = self.arq.with_suffix(".ligado")
        limite = time.monotonic() + 20
        while not (self.arq.exists() and "Painel ligado" in self.arq.read_text(encoding="utf-8")):
            self.assertLess(time.monotonic(), limite)
            time.sleep(0.05)
        antes = sinal.stat().st_mtime
        time.sleep(1)
        self.assertGreater(sinal.stat().st_mtime, antes)      # a hora é renovada enquanto está ligado
        p.kill()
        p.wait()
        self.assertIn(f"(processo {p.pid}) parou sem aviso", self.rodar())

    def test_travamento_do_python_aparece_na_partida_seguinte(self):
        self.rodar("import faulthandler; faulthandler._sigsegv()")
        self.assertIn("A execução anterior travou", self.rodar())

    def test_erros_ficam_com_a_linha_do_codigo(self):
        texto = self.rodar("""
with falhas.vigiar('Backup'): raise ValueError('disco cheio')
t = threading.Thread(target=lambda: 1 / 0); t.start(); t.join()
raise RuntimeError('fim')
""")
        for trecho in ("Falhou: Backup", "ValueError: disco cheio", "Erro em tarefa em segundo plano",
                       "ZeroDivisionError", "O painel parou por um erro", "RuntimeError: fim", "Traceback"):
            self.assertIn(trecho, texto)

    def test_flask_registra_erro_e_nao_os_pedidos_comuns(self):
        texto = self.rodar("""
import logging
from flask import Flask
app = Flask('t')
@app.get('/erro')
def erro(): raise KeyError('campo')
app.test_client().get('/erro?q=texto-particular')
logging.getLogger('werkzeug').setLevel(logging.INFO)
logging.getLogger('werkzeug').info('GET / 200')
""")
        self.assertIn("KeyError: 'campo'", texto)
        self.assertNotIn("GET / 200", texto)
        self.assertNotIn("texto-particular", texto)

    def test_sem_janela(self):
        texto = self.rodar("sys.stdout = sys.stderr = None\nraise RuntimeError('sem janela')")
        self.assertIn("RuntimeError: sem janela", texto)


if __name__ == "__main__":
    unittest.main()
