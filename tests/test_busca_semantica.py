"""RAG do cofre (busca_semantica): índice incremental, busca e reserva por palavras.
O Ollama é trocado por um vetorizador falso, então o teste roda sem GPU e sem rede."""
from pathlib import Path
import importlib
import os
import re
import sys
import tempfile
import unittest

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "agentes_crewai"))

try:
    import numpy  # noqa: F401
    import dotenv  # noqa: F401
    DEPS = True
except ImportError:
    DEPS = False

# Cada dimensão é um CONCEITO, com sinônimos: "hormônio do estresse" cai em cortisol,
# como faria um modelo de verdade. A busca por palavras não sabe disso.
CONCEITOS = {
    "cortisol": [r"\bcortisol\b", r"hormônio do estresse"],
    "adrenal": [r"\badrenal\b"],
    "estresse": [r"\bestresse\b"],
    "ambiente": [r"\bambiente\b"],
    "bexiga": [r"\bbexiga\b"],
    "urina": [r"\burina\b"],
}


def falso_embed(textos):
    saida = []
    for t in textos:
        t = t.lower()
        saida.append([float(sum(len(re.findall(p, t)) for p in ps)) + 0.01 for ps in CONCEITOS.values()])
    return saida


def nota(cod, titulo):
    return f'---\ncodigo: "{cod}"\ntitulo: "{titulo}"\nano: "2020"\nstatus: "x"\nnucleo: "1"\n---\n\n# {titulo}\n'


@unittest.skipUnless(DEPS, "numpy/python-dotenv ausentes")
class BuscaSemanticaTeste(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        b = Path(self.tmp.name)
        c = b / "cofre"
        (c / "Fontes").mkdir(parents=True)
        (c / "Fichamentos").mkdir()
        (c / "Notas" / "Tese").mkdir(parents=True)
        (c / "Fontes" / "50 Adrenal.md").write_text(nota("50", "Adrenal"), encoding="utf-8")
        (c / "Fontes" / "53 Ambiente.md").write_text(nota("53", "Ambiente"), encoding="utf-8")
        (c / "Fichamentos" / "50 — Fichamento — Adrenal.md").write_text(
            "---\ncodigo: \"50\"\n---\n\n## Resultados\n\nCortisol alto e adrenal maior nos gatos.\n",
            encoding="utf-8")
        (c / "Fichamentos" / "53 — Fichamento — Ambiente.md").write_text(
            "---\ncodigo: \"53\"\n---\n\n## Resultados\n\nEstresse do ambiente piora a bexiga e a urina.\n",
            encoding="utf-8")
        (c / "Fichamentos" / "00 Como usar.md").write_text("estresse estresse", encoding="utf-8")
        (c / "Notas" / "Tese" / "cap1.md").write_text("estresse ambiente sensor", encoding="utf-8")
        self.cofre = c
        self.env = {"COFRE_DIR": str(c), "RAG_DIR": str(b / "indice")}
        self._antigo = {k: os.environ.get(k) for k in self.env}
        os.environ.update(self.env)
        self.addCleanup(self._restaurar)
        import contexto_cofre
        import busca_semantica
        self.CC = importlib.reload(contexto_cofre)
        self.BS = importlib.reload(busca_semantica)
        self.chamadas = []

        def embed(textos):
            self.chamadas.append(len(textos))
            return falso_embed(textos)
        self.BS._embed = embed
        self.BS.disponivel = lambda forcar=False: True
        self.BS.digest = lambda: "sha-1"

    def _restaurar(self):
        for k, v in self._antigo.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    def test_indexa_so_fontes_e_fichamentos_e_reaproveita(self):
        r = self.BS.indexar(avisar=lambda *_: None)
        arquivos = {t["arquivo"] for t in self.BS._indice()[0]}
        self.assertIn("Fichamentos/53 — Fichamento — Ambiente.md", arquivos)
        self.assertFalse(any("Tese" in a or "00 Como" in a for a in arquivos))
        self.assertEqual(r["novos"], 4)
        self.chamadas.clear()
        r2 = self.BS.indexar(avisar=lambda *_: None)
        self.assertEqual((r2["novos"], r2["reaproveitados"]), (0, 4))
        self.assertEqual(self.chamadas, [])

    def test_busca_por_sentido_e_aponta_a_origem(self):
        self.BS.indexar(avisar=lambda *_: None)
        achados = self.BS.buscar("estresse ambiental e urina", k=1)
        self.assertEqual(achados[0]["codigo"], "53")
        self.assertIn("Resultados", self.BS.onde(achados[0]))

    def test_contexto_cofre_usa_o_sentido(self):
        self.BS.indexar(avisar=lambda *_: None)
        pergunta = "hormônio do estresse"
        # por palavras, "estresse" puxaria o fichamento 53; pelo sentido, o certo é o 50 (cortisol)
        self.BS.disponivel = lambda forcar=False: False
        self.assertIn("53 — Fichamento — Ambiente", self.CC.fichamentos(pergunta, n=1))
        self.BS.disponivel = lambda forcar=False: True
        self.assertIn("50 — Fichamento — Adrenal", self.CC.fichamentos(pergunta, n=1))

    def test_sem_ollama_volta_para_palavras(self):
        self.BS.indexar(avisar=lambda *_: None)      # índice existe: o que falha é o Ollama
        self.BS.disponivel = lambda forcar=False: False
        texto = self.CC.fichamentos("bexiga urina", n=1)
        self.assertIn("53 — Fichamento — Ambiente", texto)

    def test_erro_de_leitura_mantem_a_versao_anterior(self):
        self.BS.indexar(avisar=lambda *_: None)
        arq = self.cofre / "Fichamentos" / "53 — Fichamento — Ambiente.md"
        arq.write_text(arq.read_text(encoding="utf-8") + "\nmais\n", encoding="utf-8")
        original = self.BS._trechos_md
        self.BS._trechos_md = lambda a, r, t: (_ for _ in ()).throw(PermissionError()) if "53" in r else original(a, r, t)
        r = self.BS.indexar(avisar=lambda *_: None)
        self.assertEqual(len(r["erros"]), 1)
        self.assertEqual(self.BS.buscar("bexiga urina", k=1)[0]["codigo"], "53")

    def test_outra_versao_do_modelo_refaz_o_indice(self):
        self.BS.indexar(avisar=lambda *_: None)
        self.BS.digest = lambda: "sha-2"
        r = self.BS.indexar(avisar=lambda *_: None)
        self.assertEqual(r["reaproveitados"], 0)

    def test_falha_do_ollama_nao_estraga_o_indice(self):
        self.BS.indexar(avisar=lambda *_: None)
        antes = len(self.BS._indice()[0])
        (self.cofre / "Fichamentos" / "60 — Fichamento — Novo.md").write_text("## R\n\ncortisol\n", encoding="utf-8")

        def quebra(textos):
            raise self.BS.ErroOllama("caiu")
        self.BS._embed = quebra
        with self.assertRaises(self.BS.ErroOllama):
            self.BS.indexar(avisar=lambda *_: None)
        self.assertEqual(len(self.BS._indice()[0]), antes)
        self.assertFalse((Path(self.env["RAG_DIR"]) / "indexando.lock").exists())

    def test_indexacao_simultanea_e_recusada(self):
        Path(self.env["RAG_DIR"]).mkdir(parents=True, exist_ok=True)
        (Path(self.env["RAG_DIR"]) / "indexando.lock").write_text("")
        with self.assertRaises(RuntimeError):
            self.BS.indexar(avisar=lambda *_: None)

    def test_tamanho_de_trecho_invalido_nao_trava(self):
        os.environ["RAG_TRECHO_CHARS"] = "0"
        self.addCleanup(os.environ.pop, "RAG_TRECHO_CHARS", None)
        self.assertEqual(self.BS._tam(), 200)
        self.assertTrue(self.BS._cortar("x" * 1000, self.BS._tam()))

    def test_pdfs_de_mesmo_nome_em_pastas_diferentes(self):
        (self.cofre / "Fontes" / "50 Adrenal.md").write_text(
            nota("50", "Adrenal") + "\n[[PDF/A/artigo.pdf]]\n", encoding="utf-8")
        (self.cofre / "Fontes" / "53 Ambiente.md").write_text(
            nota("53", "Ambiente") + "\n[[PDF/B/artigo.pdf]]\n", encoding="utf-8")
        self.CC = importlib.reload(self.CC)
        self.BS.contexto_cofre = self.CC
        mapa = self.BS._codigos_dos_pdfs(self.cofre)
        self.assertEqual(self.BS._codigo_do_pdf(mapa, "PDF/A/artigo.pdf"), "50")
        self.assertEqual(self.BS._codigo_do_pdf(mapa, "PDF/B/artigo.pdf"), "53")
        self.assertEqual(self.BS._codigo_do_pdf(mapa, "PDF/C/artigo.pdf"), "")   # nome ambíguo: sem código

    def test_pdf_por_pagina(self):
        try:
            import pymupdf
        except ImportError:
            self.skipTest("pymupdf ausente")
        (self.cofre / "PDF").mkdir()
        doc = pymupdf.open()
        for frase in ("Primeira página sobre bexiga e urina em gatos. " * 3,
                      "Segunda página sobre cortisol e adrenal em gatos. " * 3):
            doc.new_page().insert_text((50, 72), frase[:90])
            doc[-1].insert_text((50, 90), frase[90:])
        doc.save(self.cofre / "PDF" / "artigo.pdf")
        (self.cofre / "Fontes" / "50 Adrenal.md").write_text(
            nota("50", "Adrenal") + "\n[[PDF/artigo.pdf]]\n", encoding="utf-8")
        self.CC = importlib.reload(self.CC)
        self.BS.contexto_cofre = self.CC
        self.BS.indexar(avisar=lambda *_: None)
        achado = self.BS.buscar("cortisol adrenal", k=1, tipos=("pdf",))[0]
        self.assertEqual((achado["pagina"], achado["codigo"]), (2, "50"))
        self.assertIn("pág. 2 do PDF", self.BS.onde(achado))


if __name__ == "__main__":
    unittest.main()
