import ctypes
from ctypes import wintypes as w
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import adaptadores_agentes as a
from supervisor_simulado import pedir_parada, salvar

FIXTURE = Path(__file__).parent / "fixtures" / "processo_ficticio.py"
INICIO = 45  # Windows sob carga pode demorar a iniciar dois interpretadores.
EXECUCAO = 90
ENCERRAMENTO = 15


@unittest.skipUnless(os.name == "nt", "Windows Job Objects")
class AdaptadoresTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.limpar_temporarios)
        self.root = Path(self.tmp.name)
        self.controle = self.root / "controle"
        self.controle.mkdir()
        self.threads = []
        self.addCleanup(self.limpar)

    def limpar_temporarios(self):
        # Só a pasta criada por este teste, depois de aguardar suas threads.
        alvo = self.root.resolve()
        if alvo.parent != Path(tempfile.gettempdir()).resolve():
            raise RuntimeError("Pasta temporária fora do diretório esperado")
        fim = time.monotonic() + ENCERRAMENTO
        while True:
            try:
                self.tmp.cleanup()
                return
            except PermissionError as exc:
                if getattr(exc, "winerror", None) not in (5, 32) or time.monotonic() >= fim:
                    raise
                time.sleep(0.1)

    def limpar(self):
        pedir_parada(self.controle)
        for t in self.threads:
            t.join(ENCERRAMENTO)
            self.assertFalse(t.is_alive(), "Fixture ficou ativa")

    def plano(self, nome="claude_ficticio", modo="arvore"):
        work = self.root / nome
        work.mkdir()
        return a.Plano(nome, (sys.executable, str(FIXTURE.resolve()), str(work), modo),
                       work, "Só fixture, sem acervo", "ficticio")

    def rodar(self, plano, timeout=EXECUCAO):
        return a.executar_processo(plano, self.root / "logs", self.controle, timeout)

    def paralelo(self, plano):
        saida = []
        t = threading.Thread(target=lambda: saida.append(self.rodar(plano)))
        self.threads.append(t)
        t.start()
        return t, saida

    def esperar(self, path):
        fim = time.monotonic() + INICIO
        while not path.exists() and time.monotonic() < fim:
            time.sleep(0.02)
        self.assertTrue(path.exists(), str(path))

    def handle_filho(self, plano):
        self.esperar(plano.cwd / "pronto")
        pid = int((plano.cwd / "filho.pid").read_text())
        k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.OpenProcess.argtypes = [w.DWORD, w.BOOL, w.DWORD]
        k.OpenProcess.restype = w.HANDLE
        k.WaitForSingleObject.argtypes = [w.HANDLE, w.DWORD]
        k.CloseHandle.argtypes = [w.HANDLE]
        h = k.OpenProcess(0x100000, False, pid)  # SYNCHRONIZE: só observar.
        self.assertTrue(h)
        self.addCleanup(k.CloseHandle, h)
        return k, h

    def test_parada_dos_dois_e_descendentes(self):
        p1, p2 = self.plano(), self.plano("codex_ficticio")
        t1, r1 = self.paralelo(p1)
        t2, r2 = self.paralelo(p2)
        k1,h1 = self.handle_filho(p1)
        k2,h2 = self.handle_filho(p2)
        pedir_parada(self.controle)
        for t,r,k,h in ((t1,r1,k1,h1),(t2,r2,k2,h2)):
            t.join(ENCERRAMENTO)
            self.assertFalse(t.is_alive())
            self.assertEqual(r[0]["status"], "cancelado")
            self.assertTrue(r[0]["encerramento_confirmado"])
            self.assertEqual(k.WaitForSingleObject(h, 1000), 0)
            self.assertFalse(r[0]["checkpoint_confirmado"])
        with patch.object(a, "ProcessoProprio", side_effect=AssertionError("Não reiniciar")):
            self.assertEqual(self.rodar(p1)["status"], "bloqueado")

    def test_processo_externo_preservado(self):
        # Processo fictício externo ao job, criado e encerrado só por este teste.
        externo = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(300)"],
                                   creationflags=subprocess.CREATE_NO_WINDOW)
        try:
            p = self.plano()
            t, r = self.paralelo(p)
            self.esperar(p.cwd / "pronto")
            pedir_parada(self.controle)
            t.join(ENCERRAMENTO)
            self.assertEqual(r[0]["status"], "cancelado")
            self.assertIsNone(externo.poll())
        finally:
            if externo.poll() is None:
                externo.terminate()  # Handle próprio Popen, não busca por nome/PID.
            externo.wait(timeout=5)

    def test_timeout_confirma_encerramento(self):
        r = self.rodar(self.plano(), timeout=0.4)
        self.assertEqual(r["status"], "tempo_esgotado")
        self.assertTrue(r["encerramento_confirmado"])

    def test_queda_supervisor_encerra_job(self):
        p = self.plano()
        supervisor = subprocess.Popen([sys.executable, str(FIXTURE.resolve()), str(p.cwd), "supervisor"],
                                      creationflags=subprocess.CREATE_NO_WINDOW)
        try:
            k, h = self.handle_filho(p)
            self.assertIsNone(supervisor.poll())
            supervisor.terminate()  # Apenas a fixture que este teste criou.
            supervisor.wait(timeout=5)
            self.assertEqual(k.WaitForSingleObject(h, 5000), 0)
        finally:
            if supervisor.poll() is None:
                supervisor.terminate()
            supervisor.wait(timeout=5)

    def test_revogacao_autorizacao_cancela(self):
        p = self.plano()
        permitido = threading.Event()
        permitido.set()
        resultados = []
        t = threading.Thread(target=lambda: resultados.append(a.executar_processo(
            p, self.root / "logs", self.controle, EXECUCAO, permitido.is_set)))
        self.threads.append(t)
        t.start()
        k,h = self.handle_filho(p)
        permitido.clear()
        t.join(ENCERRAMENTO)
        self.assertFalse(t.is_alive())
        self.assertEqual(resultados[0]["status"], "cancelado")
        self.assertTrue(resultados[0]["encerramento_confirmado"])
        self.assertEqual(k.WaitForSingleObject(h, 1000), 0)

    def test_falha_associar_job_nao_executa_fixture(self):
        import processos_windows as pw
        real_kernel = pw.kernel
        class KernelComFalha:
            def __init__(self):
                self.real = real_kernel()
            def __getattr__(self, name):
                return getattr(self.real, name)
            def AssignProcessToJobObject(self, *args):
                ctypes.set_last_error(5)
                return 0
        p = self.plano()
        with patch.object(pw, "kernel", KernelComFalha):
            r = self.rodar(p)
        self.assertEqual(r["status"], "erro_bloqueante")
        self.assertFalse((p.cwd / "pronto").exists())

    def test_sucesso_nao_confirma_leitura(self):
        r = self.rodar(self.plano(modo="sucesso"))
        self.assertEqual(r["status"], "aguardando_validacao")
        self.assertFalse(r["checkpoint_confirmado"])
        self.assertTrue(r["encerramento_confirmado"])

    def test_stdout_stderr_nao_bloqueiam_cancelamento(self):
        r = self.rodar(self.plano(modo="saida_grande"))
        self.assertEqual(r["status"], "aguardando_validacao")
        self.assertEqual((Path(r["diretorio"]) / "stdout.txt").stat().st_size, 200000)

    def test_pai_sai_mas_descendente_e_encerrado(self):
        r = self.rodar(self.plano(modo="pai_sai"))
        self.assertTrue(r["encerramento_confirmado"])
        self.assertEqual(r["status"], "aguardando_validacao")

    def test_parada_entre_criacao_e_inicio(self):
        original = a.ProcessoProprio
        def criar(*args):
            proc = original(*args)
            pedir_parada(self.controle)
            return proc
        p = self.plano()
        with patch.object(a, "ProcessoProprio", side_effect=criar):
            r = self.rodar(p)
        self.assertEqual(r["status"], "cancelado")
        self.assertFalse((p.cwd / "pronto").exists())
        self.assertTrue(r["encerramento_confirmado"])

    def test_adaptadores_reais_bloqueados_sem_chamar_executavel(self):
        for agente in ("claude", "codex"):
            plano = a.plano_real(agente, str(self.root / (agente + ".exe")),
                                 self.root, "Tarefa fictícia", "modelo-explicito")
            with patch.object(a, "ProcessoProprio", side_effect=AssertionError("Nunca lançar agente")):
                with self.assertRaises(PermissionError):
                    a.executar_real(plano, confirmar_execucao=True, controle=self.controle)

    def test_autorizacao_exige_acervo_e_ambos_os_niveis(self):
        salvar(self.controle / "estado.json", {"autorizacao": {
            "ativar_adaptadores_reais": True, "executar_claude_code": True,
            "executar_codex": True, "iniciar_leitura_acervo": False}})
        self.assertFalse(a.autorizado(self.controle, "claude", True))
        self.assertTrue(a.autorizado(self.controle, "codex", False))
        p = a.plano_real("codex", str(self.root / "codex.exe"), self.root, "fake", "modelo")
        with patch.object(a, "ProcessoProprio", side_effect=AssertionError("Nunca lançar agente")):
            with self.assertRaises(PermissionError):
                a.executar_real(p, controle=self.controle, acervo=False)

    def test_comandos_sem_shell_ou_bypass(self):
        for agente in ("claude", "codex"):
            plano = a.plano_real(agente, str(self.root / (agente + ".exe")), self.root, "fake", "modelo")
            self.assertNotIn("fake", plano.argv)
            self.assertNotIn("--dangerously-skip-permissions", plano.argv)
            self.assertNotIn("--yolo", plano.argv)
        with self.assertRaises(ValueError):
            a.plano_real("claude", "claude.cmd", self.root, "fake", "modelo")


if __name__ == "__main__":
    unittest.main()
