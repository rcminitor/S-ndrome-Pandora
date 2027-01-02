"""Diário do painel: erros e paradas ficam no arquivo. Usa processos e pasta próprios, sem servidor nem cofre."""
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import Mock, patch

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "painel_local"))
import diario  # noqa: E402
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

    @unittest.skipUnless(os.name == "nt", "janela do Windows")
    def test_fechar_a_janela_e_parada_normal(self):
        texto = self.rodar("diario._ao_fechar(2); import os; os._exit(0)")
        self.assertIn("Painel desligado: a janela foi fechada", texto)
        self.assertNotIn("parou sem aviso", self.rodar())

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


class AvisoDeParada(unittest.TestCase):
    """O que a página recebe depois que a execução anterior deixou o arquivo ".ligado" para trás."""
    def parada(self, pc_desligou, travamento="", ligado=True):
        with tempfile.TemporaryDirectory() as tmp:
            arq = Path(tmp) / "painel.log"
            if ligado:
                arq.with_suffix(".ligado").write_text("123", encoding="utf-8")
                os.utime(arq.with_suffix(".ligado"), (1_800_000_000,) * 2)
            arq.with_suffix(".travamento").write_text(travamento, encoding="utf-8")
            codigo = BASE.format(pasta=str(RAIZ / "painel_local"), arq=str(arq)).replace(
                "arq = Path", f"diario.pc_desligou = lambda q: {pc_desligou}\narq = Path")
            r = subprocess.run([sys.executable, "-c", codigo + "import json; print(json.dumps(diario.PARADA))"],
                               capture_output=True, text=True, timeout=30)
            return json.loads(r.stdout), arq.read_text(encoding="utf-8")

    def test_parada_sem_explicacao_chega_a_pagina(self):
        aviso, texto = self.parada(False)
        self.assertEqual(aviso, {"quando": datetime.fromtimestamp(1_800_000_000).isoformat(timespec="minutes"), "travou": False})
        self.assertIn("parou sem aviso", texto)

    def test_pc_desligado_e_partida_normal_nao_avisam(self):
        aviso, texto = self.parada(True)
        self.assertEqual(aviso, {})
        self.assertIn("quando o PC foi desligado", texto)
        self.assertNotIn("parou sem aviso", texto)
        self.assertEqual(self.parada(False, ligado=False)[0], {})

    def test_travamento_avisa_mesmo_com_o_pc_desligado_em_seguida(self):
        self.assertTrue(self.parada(True, "Windows fatal exception")[0]["travou"])

    def test_consulta_ao_windows(self):
        with patch.object(diario.subprocess, "run", return_value=Mock(returncode=0, stdout=b"<Event xmlns=''/>")) as run:
            self.assertTrue(diario.pc_desligou(datetime(2026, 12, 25, 12, 27)))
            run.return_value.stdout = b""
            self.assertFalse(diario.pc_desligou(datetime(2026, 12, 25, 12, 27)))
            run.side_effect = OSError("sem wevtutil")
            self.assertFalse(diario.pc_desligou(datetime(2026, 12, 25, 12, 27)))

    def test_pagina_mostra_o_aviso_so_quando_houve_parada(self):
        html = (RAIZ / "painel_local/index.html").read_text(encoding="utf-8")
        funcao = html[html.index("function avisoParada"):html.index("async function sincronizarSite")]
        js = """const assert = require('node:assert/strict'); const dataBR = (d) => d;
""" + funcao + """
assert.equal(avisoParada({}), ''); assert.equal(avisoParada(undefined), '');
assert.match(avisoParada({ quando: '2027-01-01T14:32', travou: false }), /parou sozinho por volta de 2027-01-01T14:32.*Entendi/);
assert.match(avisoParada({ quando: 'x', travou: true }), /travou/);"""
        r = subprocess.run(["node", "-"], input=js, text=True, encoding="utf-8", capture_output=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("avisoParada(estado.parada)", html)


if __name__ == "__main__":
    unittest.main()
