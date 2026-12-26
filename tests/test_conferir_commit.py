"""Gancho de commit: todo teste entra em um grupo, e a recusa diz o motivo no fim da saída."""
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "scripts"))

import conferir_commit  # noqa: E402


class ConferirCommitTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.raiz = Path(tmp.name)
        for pasta in ("scripts", "tests", "painel_local"):
            (self.raiz / pasta).mkdir()
        shutil.copy(RAIZ / "scripts" / "conferir_commit.py", self.raiz / "scripts")
        self.guardiao("print('Guardiao: APROVADO')")
        self.criar("test_bom.py", "def test_ok():\n    assert True\n")

    def guardiao(self, codigo):
        (self.raiz / "painel_local" / "guardiao_acervo.py").write_text(codigo, encoding="utf-8")

    def criar(self, nome, codigo):
        (self.raiz / "tests" / nome).write_text(codigo, encoding="utf-8")

    def conferir(self):
        r = subprocess.run([sys.executable, str(self.raiz / "scripts" / "conferir_commit.py")],
                           capture_output=True, text=True, encoding="utf-8")
        return r.returncode, r.stdout

    def test_todo_arquivo_de_teste_entra_uma_vez(self):
        nomes = [n for g in conferir_commit.grupos() for n in g]
        self.assertEqual(sorted(nomes), sorted(a.name for a in (RAIZ / "tests").glob("test_*.py")))

    def test_aprova_e_recusa_com_o_nome_do_teste_no_fim(self):
        self.assertEqual(self.conferir()[0], 0)
        self.criar("test_ruim.py", "def test_quebrado():\n    assert 1 == 2\n")
        self.criar("test_sem_biblioteca.py", "import biblioteca_que_nao_existe\n")
        codigo, saida = self.conferir()
        self.assertEqual(codigo, 1)
        self.assertIn("test_quebrado", saida[-600:])
        self.assertIn("test_sem_biblioteca.py", saida[-600:])

    def test_guardiao_reprovado_recusa_sem_rodar_os_testes(self):
        self.guardiao("print('ERRO: ficha sem fonte'); raise SystemExit(1)")
        codigo, saida = self.conferir()
        self.assertEqual(codigo, 1)
        self.assertIn("ficha sem fonte", saida)
        self.assertNotIn("aprovados", saida)


if __name__ == "__main__":
    unittest.main()
