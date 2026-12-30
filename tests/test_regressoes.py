"""Testes isolados: nunca iniciam o servidor, acessam o cofre ou executam Git."""
import ast
import hashlib
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
import types
import unittest
import uuid
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import Mock, patch

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "painel_local"))
from registro import Registro, SITE, faixa_paginas
from cofre import Cofre, estado_leitura, status_da_marcacao
from falhas import vigiar


def funcoes_servidor():
    # Importar servidor.py inicia rotinas e escreve no cofre real.
    arvore = ast.parse((RAIZ / "painel_local/servidor.py").read_text(encoding="utf-8"))
    nomes = {"secao_path", "versao_de", "salvar_secao", "leitura_marcar", "listas_de_leitura", "analisar", "identidade_artigo"}
    funcoes = [n for n in arvore.body if isinstance(n, ast.FunctionDef) and n.name in nomes]
    for n in funcoes:
        n.decorator_list = []
    def abortar(codigo):
        raise RuntimeError(f"abort {codigo}")
    ns = dict(Path=Path, shutil=shutil, hashlib=hashlib, TRAVA_SECAO=threading.Lock(), abort=abortar, estado_leitura=estado_leitura,
              jsonify=lambda d: d, request=Mock(), PROG=Mock(), REG=Mock(), atualizar_fila=Mock(), vigiar=vigiar)
    exec(compile(ast.Module(body=funcoes, type_ignores=[]), "servidor_isolado", "exec"), ns)
    return ns


class Arquivos(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.ns = funcoes_servidor()
        self.ler = self.base / "ler"
        self.lido = self.base / "lido"
        self.ler.mkdir()
        self.lido.mkdir()
        self.ns.update(TESE=self.base, PARA_LER=self.ler, LIDO=self.lido)

    def test_criar_repetida_preserva_texto(self):
        p = self.base / "Introducao.md"
        p.write_text("Texto original", encoding="utf-8")
        self.ns["request"].get_json.return_value = dict(nome="Introducao", texto="", criar=True)
        self.assertEqual(self.ns["salvar_secao"]()[1], 409)
        self.assertEqual(p.read_text(encoding="utf-8"), "Texto original")
        self.ns["REG"].publicar_depois.assert_not_called()

    def test_criar_e_salvar(self):
        self.ns["request"].get_json.return_value = dict(nome="Nova", texto="", criar=True)
        criada = self.ns["salvar_secao"]()
        self.assertTrue(criada["ok"])
        self.ns["request"].get_json.return_value = dict(nome="Nova", texto="Revisao", versao=criada["versao"])
        self.assertTrue(self.ns["salvar_secao"]()["ok"])
        self.assertEqual((self.base / "Nova.md").read_text(), "Revisao")

    def test_marcar_pelo_guia_usa_o_pdf_do_acervo(self):
        self.ns["resolver_id"] = Mock(return_value=Path("a.pdf"))
        self.ns["REG"].marcas.return_value = {"a": {"estado": "parte", "paginas_lidas": "1–5"}}
        self.ns["request"].get_json.return_value = dict(arquivo="PDF/Relevantes/a.pdf", estado="parte", paginas="1-5")
        r = self.ns["leitura_marcar"]()
        self.ns["resolver_id"].assert_called_once_with("acervo:Relevantes/a.pdf")
        self.ns["REG"].marcar_leitura.assert_called_once_with(Path("a.pdf"), "parte", "1-5", "")
        self.assertEqual(r["marca"]["paginas_lidas"], "1–5")

    def test_marcar_li_inteiro_so_registra(self):
        """Decisão do Romulo (25/12/2026): a marcação não dispara IA, não copia PDF nem baixa artigos."""
        pdf = self.base / "a.pdf"
        pdf.write_bytes(b"%PDF")
        self.ns["resolver_id"] = Mock(return_value=pdf)
        self.ns["REG"].resumo.return_value = None
        self.ns.update(AGENTES=self.base, ANALISES_ATIVAS={}, TRAVA_ANALISES=threading.Lock(), JOBS={},
                       uuid=uuid, sys=sys, threading=Mock(), subprocess=Mock())
        self.ns["request"].get_json.return_value = dict(id="acervo:a.pdf", estado="inteiro")
        self.assertTrue(self.ns["leitura_marcar"]()["ok"])
        self.ns["REG"].marcar_leitura.assert_called_once_with(pdf, "inteiro", "", "")
        self.assertEqual(self.ns["JOBS"], {})
        self.ns["threading"].Thread.assert_not_called()
        self.assertEqual(list(self.ler.iterdir()), [])

    def test_marcar_recusa_caminho_fora_do_acervo_e_paginas_invalidas(self):
        self.ns["resolver_id"] = Mock(return_value=Path("a.pdf"))
        self.ns["request"].get_json.return_value = dict(arquivo="../Notas/x.md", estado="inteiro")
        with self.assertRaises(RuntimeError):
            self.ns["leitura_marcar"]()
        self.ns["REG"].marcar_leitura.side_effect = ValueError("páginas")
        self.ns["request"].get_json.return_value = dict(id="acervo:a.pdf", estado="parte", paginas="x")
        self.assertEqual(self.ns["leitura_marcar"]()[1], 400)
        self.ns["atualizar_fila"].assert_not_called()

    def test_lidos_vem_da_marcacao_e_nao_da_pasta(self):
        item = lambda nome, rot, h=None: {"id": f"{rot}:{nome}.pdf", "nome": nome, "reg": {"humano": h} if h else None}
        pastas = {
            "ler": [item("a", "ler", {"estado": "inteiro"}), item("b", "ler", {"estado": "parte"}), item("c", "ler")],
            "lido": [item("antigo", "lido", {"data": "2026-10-01"})],
            "acervo": [item("b", "acervo", {"estado": "parte"}), item("d", "acervo", {"estado": "inteiro"}), item("e", "acervo")],
        }
        self.ns["listar_pdfs"] = lambda _raiz, rot: pastas[rot]
        self.ns.update(ACERVO=self.base)
        r = self.ns["listas_de_leitura"]()
        self.assertEqual([i["nome"] for i in r["para_ler"]], ["b", "c"])          # "a" foi lido inteiro
        self.assertEqual([i["nome"] for i in r["lido"]], ["antigo", "b", "d", "a"])
        self.assertEqual(len(r["acervo"]), 3)                                    # acervo não muda


class Marcacao(unittest.TestCase):
    """A marcação é do Romulo: não li / li uma parte (páginas) / li inteiro."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.reg = Registro(self.base, self.base, publicar=False)
        self.pdf = self.base / "artigo.pdf"
        self.pdf.write_bytes(b"pdf")
        p = patch.object(Registro, "_paginas", staticmethod(lambda _pdf: 12))
        p.start()
        self.addCleanup(p.stop)

    def test_faixa_de_paginas(self):
        self.assertEqual(faixa_paginas("1-5, 9, 4", 12), ("1–5, 9", 6))
        self.assertEqual(faixa_paginas("", 12), ("", 0))
        for ruim in ("x", "5-2", "1-20", "0"):
            with self.subTest(ruim=ruim), self.assertRaises(ValueError):
                faixa_paginas(ruim, 12)

    def test_parte_inteiro_e_desmarcar(self):
        self.reg.marcar_leitura(self.pdf, "parte", "1-3", "nota privada")
        h = self.reg.carregar()["artigo"]["humano"]
        self.assertEqual((h["estado"], h["paginas_lidas"], h["paginas"]), ("parte", "1–3", 3))
        self.assertNotIn("nota", self.reg.marcas()["artigo"])                   # a nota não sai do registro
        publico = self.reg.dados_publicos()[0]
        self.assertEqual((publico["eu_li_estado"], publico["eu_li_paginas"], publico["pdf"]), ("parte", "1–3", "artigo"))
        self.reg.marcar_leitura(self.pdf, "inteiro")
        self.assertEqual(self.reg.marcas()["artigo"]["paginas"], 12)
        self.reg.marcar_leitura(self.pdf, "nao_lido")
        self.assertIsNone(self.reg.carregar()["artigo"]["humano"])
        self.assertEqual(self.reg.marcas(), {})
        with self.assertRaises(ValueError):
            self.reg.marcar_leitura(self.pdf, "lido")

    def test_marcacao_antiga_vale_por_inteiro(self):
        self.assertEqual(estado_leitura({"data": "2026-10-01", "paginas": 8}), "inteiro")
        self.assertEqual(estado_leitura(None), "nao_lido")

    def test_status_no_cofre_segue_a_marcacao_sem_tocar_no_fichamento(self):
        self.assertEqual(status_da_marcacao("leitura concluida", "parte"), "leitura em andamento")
        self.assertEqual(status_da_marcacao("arquivo obtido", "inteiro"), "leitura concluida")
        self.assertEqual(status_da_marcacao("leitura em andamento", "nao_lido"), "arquivo obtido")
        for estado in ("inteiro", "parte", "nao_lido"):
            self.assertIsNone(status_da_marcacao("fichamento concluido", estado))
            self.assertIsNone(status_da_marcacao("utilizado no texto", estado))

    def test_nota_da_fonte_corrige_inteiro_para_parte(self):
        (self.base / "Fontes").mkdir()
        (self.base / "Notas").mkdir()
        nota = self.base / "Fontes" / "S9 — Fonte.md"
        nota.write_text('---\nstatus: "leitura concluida"\ntags:\n  - status/leitura-concluida\n---\n'
                        "**Status:** leitura concluída\n\n## Ligações\n", encoding="utf-8")
        fila = self.base / "Notas" / "Fila de leitura.md"
        fila.write_text("- [x] [[S9 — Fonte]] · 📖 lido em 01/12/2026\n", encoding="utf-8")
        cofre = Cofre(self.base, self.base / "Leitura")
        fonte = {"status": "leitura concluida", "nota": nota, "stem": "S9 — Fonte"}
        cofre.atualizar_fonte(fonte, {"titulo": "artigo", "ia": [],
                                      "humano": {"data": "2026-12-18T10:00", "estado": "parte", "paginas_lidas": "1–5"}}, "H")
        texto = nota.read_text(encoding="utf-8")
        self.assertIn('status: "leitura em andamento"', texto)
        self.assertIn("status/leitura-em-andamento", texto)
        self.assertIn("**Romulo leu uma parte** (p. 1–5)", texto)
        self.assertEqual(fila.read_text(encoding="utf-8"), "- [ ] [[S9 — Fonte]]\n")


class Analises(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.pdf = self.base / "artigo.pdf"
        self.pdf.write_bytes(b"pdf")
        self.ns = funcoes_servidor()
        self.threads = Mock()
        self.proc = Mock()
        self.ns.update(threading=self.threads, subprocess=self.proc, sys=sys, uuid=uuid,
                       JOBS={}, ANALISES_ATIVAS={}, TRAVA_ANALISES=threading.Lock(),
                       PARA_LER=self.base, AGENTES=self.base, resolver_id=lambda _: self.pdf)
        self.ns["request"].get_json.return_value = {"id": "ler:artigo.pdf"}

    def rodar(self):
        self.threads.Thread.call_args.kwargs["target"]()

    def test_cliques_simultaneos_iniciam_uma_analise(self):
        with ThreadPoolExecutor(max_workers=8) as pool:
            jobs = list(pool.map(lambda _: self.ns["analisar"](), range(16)))
        self.assertEqual(len({j["id"] for j in jobs}), 1)
        self.threads.Thread.assert_called_once()

    def test_acervo_e_copia_compartilham_execucao(self):
        primeiro = self.ns["analisar"]()
        original = self.base / "acervo" / self.pdf.name
        original.parent.mkdir()
        original.write_bytes(b"pdf")
        self.ns["resolver_id"] = lambda _: original
        self.ns["request"].get_json.return_value = {"id": "acervo:artigo.pdf"}
        self.assertEqual(self.ns["analisar"]()["id"], primeiro["id"])
        self.threads.Thread.assert_called_once()

    def test_artigos_distintos_podem_rodar(self):
        primeiro = self.ns["analisar"]()
        outro = self.base / "outro.pdf"
        outro.write_bytes(b"outro")
        self.ns["resolver_id"] = lambda _: outro
        self.assertNotEqual(self.ns["analisar"]()["id"], primeiro["id"])
        self.assertEqual(self.threads.Thread.call_count, 2)

    def test_sucesso_libera_nova_leitura(self):
        processo = Mock(stdout=["concluido\n"])
        processo.wait.return_value = 0
        from unittest.mock import MagicMock
        contexto = MagicMock()
        contexto.__enter__.return_value = processo
        self.proc.Popen.return_value = contexto
        primeiro = self.ns["analisar"]()
        self.rodar()
        self.assertEqual(primeiro["status"], "ok")
        self.assertNotEqual(self.ns["analisar"]()["id"], primeiro["id"])

    def test_falha_processo_ou_registro_libera_tentativa(self):
        for registro_falha in (False, True):
            self.proc.Popen.side_effect = OSError("falha ao iniciar")
            self.ns["REG"].ia_fim.side_effect = OSError("falha registro") if registro_falha else None
            job = self.ns["analisar"]()
            self.rodar()
            self.assertEqual(job["status"], "erro")
            self.assertEqual(self.ns["ANALISES_ATIVAS"], {})

    def test_falha_thread_libera_tentativa(self):
        self.threads.Thread.return_value.start.side_effect = RuntimeError("falha thread")
        self.assertEqual(self.ns["analisar"]()["status"], "erro")
        self.assertEqual(self.ns["ANALISES_ATIVAS"], {})


class Publicacao(unittest.TestCase):
    def executar(self, codigos):
        reg = Registro(Path("unused"), Path("unused"))
        reg.escrever_site = Mock()
        reg._git = Mock(side_effect=lambda *args: subprocess.CompletedProcess(
            args, codigos.get(args[0], 0), "", "erro simulado"))
        reg._publicar("teste")
        return [c.args[0] for c in reg._git.call_args_list]

    def test_commit_espera_os_testes_do_gancho(self):
        reg = Registro(Path("unused"), Path("unused"))
        with patch("registro.subprocess.run") as roda:
            reg._git("commit", "-q")
            reg._git("push", "-q")
        self.assertEqual([c.kwargs["timeout"] for c in roda.call_args_list], [900, 180])

    def test_reenvia_sem_novas_alteracoes(self):
        comandos = self.executar({})
        self.assertIn("push", comandos)
        self.assertNotIn("commit", comandos)
        self.assertTrue(SITE["ok"])

    def test_alteracoes_criam_commit(self):
        comandos = self.executar({"diff": 1})
        self.assertLess(comandos.index("commit"), comandos.index("push"))

    def test_erros_nao_indicam_sucesso(self):
        for comando, codigo in (("add", 1), ("diff", 128), ("push", 1)):
            with self.subTest(comando=comando):
                self.executar({comando: codigo})
                self.assertFalse(SITE["ok"])
                self.assertIn(comando, SITE["erro"])
                self.assertFalse(SITE["enviando"])


if __name__ == "__main__":
    unittest.main()


class GuiaDoArtigoNoPainel(unittest.TestCase):
    """A tela do artigo no painel do PC mostra a ficha do guia (destinos, classe, temas, trechos por página)."""

    def setUp(self):
        arvore = ast.parse((RAIZ / "painel_local/servidor.py").read_text(encoding="utf-8"))
        nomes = {"_carregar_guia", "leitura_guia"}
        corpo = [n for n in arvore.body if isinstance(n, ast.FunctionDef) and n.name in nomes]
        for n in corpo:
            n.decorator_list = []
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        raiz = Path(self.tmp.name)
        ficha = {"codigo": "S4", "chave": "S4", "autor": "Amat et al.", "ano": "2016", "titulo": "T", "grupo": "A",
                 "destinos": ["Q", "A1"], "arquivo": "PDF/X/a.pdf", "citado_por": 4,
                 "paragrafos": [{"indice": 0, "pdf": 2, "impressa": "578", "temas": ["T3"], "resultado_numerico": False}]}
        (raiz / "dados_leitura.js").write_text("window.DADOS_LEITURA = " + __import__("json").dumps(
            {"temas": [{"id": "T3", "nome": "Epidemiologia"}], "destinos": [{"id": "Q", "nome": "Qualificação"}],
             "pdfs": [ficha]}) + ";", encoding="utf-8")

        class Erro(Exception):
            pass
        self.ns = dict(Path=Path, RAIZ=raiz, jsonify=lambda d: d, request=Mock(), ErroLeituraGuiada=Erro,
                       _GUIA={"mtime": None, "grupos": {}, "fichas": {}, "temas": {}, "destinos": {}},
                       resolver_id=lambda i: Path("/cofre/PDF/X") / i, fonte_publica=lambda n: None,
                       _trechos_do_guia=lambda: {"S4": [{"indice": 0, "trecho": "Começo do parágrafo"}]})
        exec(compile(ast.Module(body=corpo, type_ignores=[]), "servidor_isolado", "exec"), self.ns)

    def test_ficha_com_trecho_por_pagina(self):
        self.ns["request"].args = {"id": "a.pdf"}
        r = self.ns["leitura_guia"]()
        self.assertEqual(r["ficha"]["destinos"], ["Q", "A1"])
        self.assertEqual(r["ficha"]["citado_por"], 4)
        self.assertEqual(r["ficha"]["paragrafos"][0]["trecho"], "Começo do parágrafo")
        self.assertEqual(r["temas"]["T3"], "Epidemiologia")

    def test_pdf_fora_do_guia(self):
        self.ns["request"].args = {"id": "outro.pdf"}
        self.assertIsNone(self.ns["leitura_guia"]()["ficha"])
