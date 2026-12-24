"""Pasta única e trava entre sessões. Tudo em repositório temporário: nada toca o _local/ real."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
COPIAR = ("trava_sessao.py", "historico_agentes.py", "supervisor_simulado.py")


class TravaSessaoTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._modelo = tempfile.TemporaryDirectory()
        base = Path(cls._modelo.name).resolve() / "principal"
        (base / "scripts").mkdir(parents=True)
        for nome in COPIAR:
            if (SCRIPTS / nome).exists():
                shutil.copy(SCRIPTS / nome, base / "scripts" / nome)
        (base / ".gitignore").write_text("_local/\n__pycache__/\n", encoding="utf-8")
        (base / "dados.js").write_text("versao 1\n", encoding="utf-8")
        cls.git(base, "init", "-q", "-b", "main")
        cls.git(base, "add", ".")
        cls.git(base, "commit", "-q", "-m", "inicio")
        cls.modelo = base

    @classmethod
    def tearDownClass(cls):
        cls._modelo.cleanup()

    @staticmethod
    def git(pasta, *args):
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        r = subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid",
                            "-c", "core.hooksPath=", "-C", str(pasta), *args],
                           capture_output=True, text=True, encoding="utf-8", env=env)
        assert r.returncode == 0, r.stderr
        return r.stdout

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        raiz = Path(tmp.name).resolve()
        self.principal = raiz / "principal"
        shutil.copytree(self.modelo, self.principal)
        self.wt = raiz / "wt"
        self.git(self.principal, "worktree", "add", "-q", "-b", "ramo", str(self.wt))
        self.sessoes = raiz / "sessoes"
        self.sessoes.mkdir()
        self.cont = self.principal / "_local" / "continuidade"

    def rodar(self, script, *args, pasta=None, sessao="sessao-a"):
        env = {k: v for k, v in os.environ.items() if not k.startswith(("GIT_", "CLAUDE"))}
        env.update(PYTHONIOENCODING="utf-8", PANDORA_SESSOES_CLAUDE=str(self.sessoes))
        if sessao:
            env["CLAUDE_CODE_SESSION_ID"] = sessao
        return subprocess.run([sys.executable, str((pasta or self.wt) / "scripts" / script), *args],
                              capture_output=True, text=True, encoding="utf-8", env=env)

    def assumir(self, sessao="sessao-a", *extra, pasta=None):
        return self.rodar("trava_sessao.py", "assumir", "--agente", "Teste", "--tarefa", "lote",
                          *extra, sessao=sessao, pasta=pasta)

    def outra_sessao(self, idade_s=5):
        slug = "".join(c if c.isascii() and c.isalnum() else "-" for c in str(self.principal))
        pasta = self.sessoes / (slug + "--claude-worktrees-outro")
        pasta.mkdir(exist_ok=True)
        arq = pasta / "sessao-b.jsonl"
        arq.write_text("{}", encoding="utf-8")
        os.utime(arq, (time.time() - idade_s,) * 2)

    # -------- pasta única

    def test_historico_do_worktree_vai_para_a_pasta_principal(self):
        r = self.rodar("historico_agentes.py", "registrar", "--agente", "T", "--modelo", "m",
                       "--tarefa", "tarefa-visivel", "--alvo", "a", "--resultado", "r")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue((self.cont / "historico.jsonl").exists())
        self.assertFalse((self.wt / "_local").exists())
        self.assertIn("tarefa-visivel", self.rodar("historico_agentes.py", "ler", pasta=self.principal).stdout)
        self.assertIn("tarefa-visivel", self.rodar("historico_agentes.py", "ler").stdout)

    def test_parada_pedida_no_worktree_vale_para_todos(self):
        r = self.rodar("supervisor_simulado.py", "parar")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue((self.cont / "PARAR_TODOS").exists())
        self.assertFalse((self.wt / "_local").exists())
        self.assertIn("PRESENTE", self.rodar("historico_agentes.py", "ler", pasta=self.principal).stdout)
        r = self.assumir()
        self.assertEqual(r.returncode, 1)
        self.assertFalse((self.cont / "responsavel.lock").exists())

    # -------- trava

    def test_segunda_sessao_nao_assume_nem_libera(self):
        self.assertEqual(self.assumir("sessao-a").returncode, 0)
        dono = json.loads((self.cont / "responsavel.lock").read_text(encoding="utf-8"))
        self.assertEqual((dono["sessao"], dono["tarefa"]), ("sessao-a", "lote"))
        self.assertEqual(self.assumir("sessao-b", pasta=self.principal).returncode, 1)
        self.assertEqual(self.rodar("trava_sessao.py", "liberar", sessao="sessao-b").returncode, 1)
        self.assertTrue((self.cont / "responsavel.lock").exists())
        self.assertEqual(self.rodar("trava_sessao.py", "verificar", sessao="sessao-b").returncode, 1)

    def test_dona_repete_e_libera(self):
        self.assertEqual(self.assumir().returncode, 0)
        self.assertEqual(self.assumir().returncode, 0)
        self.assertEqual(self.rodar("trava_sessao.py", "verificar").returncode, 0)
        self.assertEqual(self.rodar("trava_sessao.py", "liberar").returncode, 0)
        self.assertFalse((self.cont / "responsavel.lock").exists())
        self.assertEqual(self.assumir("sessao-b").returncode, 0)

    def test_disputa_ao_mesmo_tempo_tem_um_so_vencedor(self):
        with ThreadPoolExecutor(4) as ex:
            codigos = list(ex.map(lambda i: self.assumir(f"sessao-{i}").returncode, range(4)))
        self.assertEqual(sorted(codigos), [0, 1, 1, 1])

    def test_trava_ilegivel_ou_antiga_continua_valendo(self):
        self.cont.mkdir(parents=True)
        trava = self.cont / "responsavel.lock"
        trava.write_text("", encoding="utf-8")
        os.utime(trava, (0, 0))
        self.assertEqual(self.assumir().returncode, 1)
        self.assertEqual(self.rodar("trava_sessao.py", "liberar").returncode, 1)
        self.assertTrue(trava.exists())

    def test_sem_identificacao_de_sessao_nao_assume(self):
        self.assertNotEqual(self.assumir(None).returncode, 0)
        self.assertFalse((self.cont / "responsavel.lock").exists())

    # -------- outra sessão ativa e conteúdo já na main

    def test_outra_sessao_ativa_exige_conferencia(self):
        self.outra_sessao()
        r = self.assumir()
        self.assertEqual(r.returncode, 1)
        self.assertIn("sessao-b", r.stdout)
        r = self.assumir("sessao-a", "--outra-sessao-conferida", "cuida do disco")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_sessao_parada_ha_muito_tempo_nao_bloqueia(self):
        self.outra_sessao(idade_s=3 * 3600)
        self.assertEqual(self.assumir().returncode, 0)

    def test_avisa_copia_sem_commit_que_ja_esta_na_main(self):
        (self.principal / "dados.js").write_text("versao 2\n", encoding="utf-8")
        self.git(self.principal, "commit", "-qam", "v2")
        (self.wt / "dados.js").write_text("versao 2\n", encoding="utf-8")
        saida = self.rodar("trava_sessao.py", "verificar").stdout
        self.assertIn("já está na main: dados.js", saida)
        self.assertIn("1 commit atrás da main", saida)
        (self.wt / "dados.js").write_text("versao 3\n", encoding="utf-8")
        self.assertIn("só nesta pasta, sem commit: dados.js",
                      self.rodar("trava_sessao.py", "verificar").stdout)


if __name__ == "__main__":
    unittest.main()
