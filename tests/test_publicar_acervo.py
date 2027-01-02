import sys
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "painel_local"))
import atualizar_repo  # noqa: E402
import registro  # noqa: E402
from publicar_acervo import ErroPublicacao, PublicadorAcervo  # noqa: E402


class PublicadorFalso(PublicadorAcervo):
    def __init__(self, cofre, painel):
        super().__init__(cofre, painel)
        self.chamadas = []

    def _validar(self):
        self.chamadas.append(("validar",))

    def _commit_e_push(self, repo, caminhos, mensagem):
        self.chamadas.append((Path(repo), caminhos, mensagem))
        return {"commit": "abc1234", "remoto": "origin", "ramo": "main"}


def git(pasta: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(pasta), *args], check=True, capture_output=True,
                          text=True, encoding="utf-8").stdout.strip()


class PcAtrasadoTeste(unittest.TestCase):
    """O PC tem um commit que o GitHub não tem, e o GitHub tem outro que o PC não tem."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        self.hub, self.pc, self.outro = base / "github.git", base / "pc", base / "outro"
        git(base, "init", "-q", "--bare", "-b", "main", str(self.hub))
        for pasta in (self.pc, self.outro):
            git(base, "clone", "-q", str(self.hub), str(pasta))
            git(pasta, "config", "user.name", "Teste")
            git(pasta, "config", "user.email", "teste@example.com")
            if pasta == self.pc:
                git(pasta, "checkout", "-q", "-b", "main")
                self.gravar(pasta, "base", "index.html", "dados.js", "rascunho.js")
                git(pasta, "push", "-q", "-u", "origin", "main")

    def gravar(self, pasta: Path, texto: str, *nomes: str) -> None:
        for nome in nomes:
            (pasta / nome).write_text(texto + "\n", encoding="utf-8")
        git(pasta, "add", *nomes)
        git(pasta, "commit", "-q", "-m", texto)

    def enviar_pelo_registro(self) -> str:
        reg = registro.Registro(self.pc, self.pc)
        reg.escrever_site = lambda: [(self.pc / n).write_text("site\n", encoding="utf-8")
                                     for n in ("dados_leituras.js", "dados_inventario.js")]
        reg._publicar("teste")
        return registro.SITE["erro"]

    def enviar_pelo_acervo(self) -> str:
        try:
            PublicadorAcervo(self.pc, self.pc)._commit_e_push(self.pc, ["dados.js"], "teste")
        except ErroPublicacao as exc:
            return str(exc)
        return ""

    def test_conflito_e_desfeito_e_o_pc_fica_como_estava(self):
        self.gravar(self.outro, "github", "index.html")
        git(self.outro, "push", "-q")
        self.gravar(self.pc, "pc", "index.html")
        (self.pc / "rascunho.js").write_text("ainda sem commit\n", encoding="utf-8")
        antes = git(self.pc, "rev-parse", "HEAD")
        for enviar in (self.enviar_pelo_registro, self.enviar_pelo_acervo):
            with self.subTest(enviar.__name__):
                erro = enviar()
                self.assertIn("mesmas linhas de index.html", erro)
                self.assertEqual((git(self.pc, "branch", "--show-current"), git(self.pc, "rev-parse", "HEAD")), ("main", antes))
                self.assertFalse((self.pc / ".git" / "rebase-merge").exists())
                self.assertEqual((self.pc / "index.html").read_text(encoding="utf-8"), "pc\n")
                self.assertEqual((self.pc / "rascunho.js").read_text(encoding="utf-8"), "ainda sem commit\n")
                self.assertEqual(git(self.hub, "log", "-1", "--format=%s", "main"), "github")

    def test_atualizacao_comecada_por_outro_agente_nao_e_desfeita(self):
        (self.pc / ".git" / "rebase-merge").mkdir()
        for enviar in (self.enviar_pelo_registro, self.enviar_pelo_acervo):
            with self.subTest(enviar.__name__):
                self.assertIn("pela metade", enviar())
                self.assertTrue((self.pc / ".git" / "rebase-merge").is_dir())

    def test_sem_conflito_junta_os_dois_lados_e_envia(self):
        self.gravar(self.outro, "github", "index.html")
        git(self.outro, "push", "-q")
        self.gravar(self.pc, "pc", "dados.js")
        self.assertEqual(self.enviar_pelo_registro(), "")
        self.assertEqual(git(self.hub, "log", "--format=%s", "main").splitlines(),
                         ["Registro de leituras: teste", "pc", "github", "base"])

    def test_painel_conta_o_que_falta_e_zera_depois_de_atualizar(self):
        registro.SITE.update(faltam=0, a_enviar=0, religar=False)
        (self.outro / "painel_local").mkdir()
        self.gravar(self.outro, "github", "index.html")
        self.gravar(self.outro, "github 2", "painel_local/novo.py")
        git(self.outro, "push", "-q")
        self.gravar(self.pc, "pc", "dados.js")
        antes = git(self.pc, "rev-parse", "HEAD")
        contagem = lambda: [registro.SITE[k] for k in ("faltam", "a_enviar", "religar")]  # noqa: E731
        registro.Registro(self.pc, self.pc, publicar=False).conferir_github()             # envio desligado: nem consulta
        self.assertEqual(contagem(), [0, 0, False])
        registro.Registro(self.pc, self.pc).conferir_github()
        self.assertEqual(contagem(), [2, 1, False])
        self.assertEqual((git(self.pc, "rev-parse", "HEAD"), git(self.pc, "status", "--porcelain")), (antes, ""))
        self.assertEqual(self.enviar_pelo_registro(), "")
        self.assertEqual(contagem(), [0, 0, True])
        self.hub.rename(self.hub.with_name("fora-do-ar.git"))                              # sem internet
        registro.Registro(self.pc, self.pc).conferir_github()
        self.assertEqual(contagem(), [0, 0, True])
        registro.SITE["religar"] = False

    def test_commits_do_pc_ja_juntados_no_github_so_avancam(self):
        self.gravar(self.outro, "github", "index.html")
        self.gravar(self.pc, "pc", "index.html")
        git(self.pc, "push", "-q", "origin", "HEAD:refs/heads/pc-romulo")
        git(self.outro, "fetch", "-q")
        git(self.outro, "merge", "-q", "-X", "ours", "--no-edit", "origin/pc-romulo")      # conflito resolvido fora do PC
        git(self.outro, "push", "-q")
        self.assertEqual(self.enviar_pelo_registro(), "")
        self.assertEqual(git(self.pc, "log", "--format=%s").splitlines().count("pc"), 1)
        self.assertEqual((self.pc / "index.html").read_text(encoding="utf-8"), "github\n")
        self.assertEqual(git(self.pc, "status", "--porcelain"), "")


class ArquivoPresoTeste(unittest.TestCase):
    """Outro programa segura um arquivo durante o pull. Git simulado: não depende do relógio nem do Windows."""
    PRESO = "error: unable to unlink old 'dados.js': Invalid argument"

    def puxar(self, pulls, aborts=(), conflito=""):
        self.meio, self.comandos = False, []
        pulls, aborts = iter(pulls), iter(aborts)

        def git(*args):
            saida, erro = "", ""
            if "rev-parse" in args:
                saida = str(self.pasta)
            elif "diff" in args:
                saida = conflito
            else:
                self.comandos.append(args[0])
                erro = next(pulls) if args[0] == "pull" else next(aborts, "")
                meio = self.pasta / "rebase-merge"
                if args[0] == "pull" and erro.startswith("meio:"):
                    meio.mkdir()
                elif args[0] == "rebase" and not erro:
                    meio.rmdir()
            return subprocess.CompletedProcess(args, 1 if erro else 0, saida, erro.removeprefix("meio:"))

        with tempfile.TemporaryDirectory() as tmp, patch.object(atualizar_repo.time, "sleep") as self.dormir:
            self.pasta = Path(tmp)
            try:
                atualizar_repo.puxar(git)
                return ""
            except RuntimeError as exc:
                return str(exc)
            finally:
                self.sobrou = (self.pasta / "rebase-merge").exists()

    def test_arquivo_preso_por_instantes_nao_impede_o_envio(self):
        self.assertEqual(self.puxar(["meio:" + self.PRESO, self.PRESO, ""]), "")
        self.assertEqual(self.comandos, ["pull", "rebase", "pull", "pull"])

    def test_desfazer_insiste_para_nao_ficar_pela_metade(self):
        self.assertEqual(self.puxar(["meio:" + self.PRESO, ""], aborts=[self.PRESO, self.PRESO, ""]), "")
        self.assertFalse(self.sobrou)

    def test_arquivo_sempre_preso_diz_a_causa_verdadeira(self):
        erro = self.puxar(["meio:" + self.PRESO] * 4)
        self.assertIn("unable to unlink old 'dados.js'", erro)
        self.assertNotIn("mesmas linhas", erro)
        self.assertFalse(self.sobrou)

    def test_conflito_e_falta_de_internet_nao_repetem(self):
        self.assertIn("mesmas linhas de index.html", self.puxar(["meio:CONFLICT"], conflito="index.html\n"))
        self.assertIn("git pull: fatal: unable to access", self.puxar(["fatal: unable to access"]))
        self.assertEqual(self.comandos, ["pull"])
        self.dormir.assert_not_called()


class PublicarAcervoTeste(unittest.TestCase):
    def test_publica_nota_e_dados_mas_nunca_o_pdf(self):
        with tempfile.TemporaryDirectory() as tmp:
            raiz = Path(tmp)
            cofre, painel = raiz / "cofre", raiz / "painel"
            nota = cofre / "Fontes/68 Fonte.md"
            nota.parent.mkdir(parents=True)
            painel.mkdir()
            nota.write_text("fonte", encoding="utf-8")
            publicador = PublicadorFalso(cofre, painel)
            resultado = publicador.publicar("68", nota, "PDF/A_classificar/fonte.pdf")
            self.assertEqual(("validar",), publicador.chamadas[0])
            self.assertEqual(["Fontes/68 Fonte.md"], publicador.chamadas[1][1])
            self.assertEqual(
                ["dados_inventario.js", "dados_pdfs.js", "dados_fichamentos.js", "index.html"],
                publicador.chamadas[2][1],
            )
            self.assertEqual("abc1234", resultado["painel"]["commit"])

    def test_commit_real_nao_captura_arquivo_alheio(self):
        with tempfile.TemporaryDirectory() as tmp:
            raiz = Path(tmp)
            remoto, repo = raiz / "remoto.git", raiz / "repo"
            subprocess.run(["git", "init", "--bare", str(remoto)], check=True, capture_output=True)
            subprocess.run(["git", "clone", str(remoto), str(repo)], check=True, capture_output=True)
            for chave, valor in (("user.name", "Teste"), ("user.email", "teste@example.com")):
                subprocess.run(["git", "-C", str(repo), "config", chave, valor], check=True)
            (repo / "base.txt").write_text("base", encoding="utf-8")
            subprocess.run(["git", "-C", str(repo), "add", "base.txt"], check=True)
            subprocess.run(["git", "-C", str(repo), "commit", "-m", "base"], check=True, capture_output=True)
            subprocess.run(["git", "-C", str(repo), "branch", "-M", "main"], check=True)
            subprocess.run(["git", "-C", str(repo), "push", "-u", "origin", "main"], check=True, capture_output=True)
            (repo / "alvo.txt").write_text("alvo", encoding="utf-8")
            (repo / "alheio.txt").write_text("não incluir", encoding="utf-8")
            resultado = PublicadorAcervo(repo, repo)._commit_e_push(repo, ["alvo.txt"], "teste restrito")
            nomes = subprocess.run(
                ["git", "-C", str(repo), "show", "--pretty=", "--name-only", "HEAD"],
                check=True, capture_output=True, text=True,
            ).stdout.splitlines()
            self.assertEqual(["alvo.txt"], nomes)
            self.assertTrue((repo / "alheio.txt").is_file())
            self.assertEqual("main", resultado["ramo"])

    def test_retirada_publica_nota_e_derivados_sem_pdf_no_site(self):
        with tempfile.TemporaryDirectory() as tmp:
            raiz = Path(tmp)
            cofre, painel = raiz / "cofre", raiz / "painel"
            nota = cofre / "Fontes/1 Fonte.md"
            arquivado = cofre / "PDF_Para conhecimento/_Retirados_do_acervo/1 - a.pdf"
            nota.parent.mkdir(parents=True)
            arquivado.parent.mkdir(parents=True)
            painel.mkdir()
            nota.write_text("retirada", encoding="utf-8")
            arquivado.write_bytes(b"%PDF-1.4\nfonte")
            publicador = PublicadorFalso(cofre, painel)

            resultado = publicador.publicar_retirada("1", nota, "PDF/a.pdf", arquivado)

            self.assertEqual(["Fontes/1 Fonte.md", "PDF/a.pdf"], publicador.chamadas[1][1])
            self.assertNotIn("PDF/a.pdf", publicador.chamadas[2][1])
            self.assertEqual("abc1234", resultado["painel"]["commit"])

if __name__ == "__main__":
    unittest.main()
