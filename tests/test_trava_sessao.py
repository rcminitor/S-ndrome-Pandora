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
        self.cofre = raiz / "cofre"
        self.cofre.mkdir()
        self.sessoes = raiz / "sessoes"
        self.sessoes.mkdir()
        self.cont = self.principal / "_local" / "continuidade"

    def rodar(self, script, *args, pasta=None, sessao="sessao-a", cwd=None, entrada=None):
        env = {k: v for k, v in os.environ.items() if not k.startswith(("GIT_", "CLAUDE"))}
        env.update(PYTHONIOENCODING="utf-8", PANDORA_SESSOES_CLAUDE=str(self.sessoes),
                   PANDORA_COFRE=str(self.cofre))
        if sessao:
            env["CLAUDE_CODE_SESSION_ID"] = sessao
        return subprocess.run([sys.executable, str((pasta or self.wt) / "scripts" / script), *args],
                              capture_output=True, text=True, encoding="utf-8", env=env,
                              cwd=cwd, input=entrada)

    def editar(self, alvo, sessao="sessao-b"):
        """Resposta do gancho do Claude Code: motivo da recusa, ou vazio se a edição pode seguir."""
        r = self.rodar("trava_sessao.py", "gancho", pasta=self.principal, sessao=None, entrada=json.dumps(
            {"session_id": sessao, "cwd": str(self.principal), "tool_input": {"file_path": str(alvo)}}))
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)["hookSpecificOutput"]["permissionDecisionReason"] if r.stdout else ""

    def commit(self, pasta, sessao="sessao-b"):
        return self.rodar("trava_sessao.py", "commit", pasta=self.principal, sessao=sessao, cwd=pasta)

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

    # -------- onde a trava vale: gancho do Claude Code e commit

    def test_trava_de_outra_sessao_protege_pasta_principal_e_cofre(self):
        worktree_da_b = self.principal / ".claude" / "worktrees" / "b"
        worktree_da_b.mkdir(parents=True)
        self.assertEqual(self.editar(self.principal / "dados.js"), "")          # sem trava, livre
        self.assertEqual(self.assumir("sessao-a").returncode, 0)
        for alvo in (self.principal / "dados.js", "dados.js", self.cofre / "Notas" / "nova.md"):
            self.assertIn("outra sessão", self.editar(alvo), alvo)
        for alvo in (worktree_da_b / "dados.js", self.sessoes / "memoria.md", str(self.principal) + "-outro/a.md"):
            self.assertEqual(self.editar(alvo), "", alvo)
        self.assertEqual(self.editar(self.principal / "dados.js", "sessao-a"), "")   # a dona edita

        self.assertEqual(self.commit(self.principal).returncode, 1)
        self.assertEqual(self.commit(self.cofre).returncode, 1)
        self.assertEqual(self.commit(worktree_da_b).returncode, 0)
        self.assertEqual(self.commit(self.principal, "sessao-a").returncode, 0)
        romulo = self.commit(self.principal, None)                              # terminal, painel e vigia
        self.assertEqual(romulo.returncode, 0)
        self.assertIn("AVISO", romulo.stdout)

    def test_parada_global_bloqueia_todos_ate_no_worktree(self):
        self.assertEqual(self.assumir("sessao-a").returncode, 0)
        (self.cont / "PARAR_TODOS").write_text("", encoding="utf-8")
        for alvo in (self.principal / "dados.js", self.principal / ".claude/worktrees/b/dados.js", self.cofre / "a.md"):
            self.assertIn("PARAR_TODOS", self.editar(alvo, "sessao-a"))
        self.assertEqual(self.editar(self.sessoes / "memoria.md", "sessao-a"), "")
        self.assertEqual(self.commit(self.principal, "sessao-a").returncode, 1)

    def test_defeito_no_gancho_nao_bloqueia_outros_projetos(self):
        r = self.rodar("trava_sessao.py", "gancho", entrada="isto não é JSON")
        self.assertEqual(r.returncode, 1)          # 2 bloquearia a edição

    def test_recusa_mostra_ha_quanto_tempo_a_dona_esta_parada(self):
        self.outra_sessao(idade_s=5 * 3600)
        self.assertEqual(self.assumir("sessao-b").returncode, 0)
        self.assertIn("gravada há 5 h", self.assumir("sessao-a").stdout)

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
