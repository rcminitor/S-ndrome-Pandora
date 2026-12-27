"""Traduções na aba Estudo: só links para o Drive privado, nunca o texto dos artigos."""
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "painel_local"))
import traducoes  # noqa: E402

ID_DRIVE = re.compile(r"^[A-Za-z0-9_-]{20,}$")


def ler_js(nome, variavel):
    texto = (RAIZ / nome).read_text(encoding="utf-8-sig")
    prefixo = f"window.{variavel} ="
    return json.loads(texto[texto.index(prefixo) + len(prefixo):].strip().removesuffix(";"))


class TraducoesTeste(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dados = ler_js("dados_traducoes.js", "DADOS_TRADUCOES")
        cls.pdfs = {(p["pasta"], p["nome"]) for p in ler_js("dados_pdfs.js", "DADOS_PDFS")}

    def test_cada_traducao_aponta_para_um_pdf_do_acervo(self):
        itens = self.dados["itens"]
        self.assertGreater(len(itens), 0)
        self.assertEqual(set(), {(i["pasta"], i["nome"]) for i in itens} - self.pdfs)
        self.assertEqual(len(itens), len({i["nome"] for i in itens}))

    def test_so_ids_do_drive_sem_texto_nem_links(self):
        permitidas = {"pasta", "nome", "traducao", "original"}
        for i in self.dados["itens"]:
            self.assertEqual(set(), set(i) - permitidas, i["nome"])
            self.assertRegex(i["traducao"], ID_DRIVE)
            self.assertRegex(i.get("original", "x" * 20), ID_DRIVE)
        for chave in ("pasta_drive", "glossario"):
            self.assertRegex(self.dados[chave], ID_DRIVE)
        self.assertNotIn("http", (RAIZ / "dados_traducoes.js").read_text(encoding="utf-8"))

    def test_painel_local_monta_links_do_drive(self):
        mapa = traducoes.carregar(RAIZ)
        self.assertEqual(len(mapa), len(self.dados["itens"]) + 1)
        self.assertEqual(mapa["01_Buffington_2014_FUS_to_Pandora_copia_EuropePMC"],
                         mapa["tony-buffington-et-al-2014-from-fus-to-pandora-syndrome"])
        self.assertTrue(all(u.startswith("https://drive.google.com/file/d/") and u.endswith("/view")
                            for u in mapa.values()))
        self.assertIsNone(traducoes.url_drive("javascript:alert(1)"))
        with tempfile.TemporaryDirectory() as vazio:
            self.assertEqual({}, traducoes.carregar(Path(vazio)))

    def test_originais_no_drive_cobrem_o_acervo(self):
        originais = ler_js("dados_originais.js", "DADOS_ORIGINAIS")
        arquivos = {f"{pasta}/{nome}.pdf" for pasta, nome in self.pdfs}
        self.assertEqual(set(), set(originais["itens"]) - arquivos)
        self.assertEqual(set(), set(originais["portugues"]) - arquivos)
        for file_id in originais["itens"].values():
            self.assertRegex(file_id, ID_DRIVE)
        self.assertNotIn("http", (RAIZ / "dados_originais.js").read_text(encoding="utf-8"))
        self.assertIn("dados_originais.js", (RAIZ / "index.html").read_text(encoding="utf-8"))

    def test_sem_o_painel_o_pdf_nao_vai_para_a_internet(self):
        painel = (RAIZ / "painel.js").read_text(encoding="utf-8")
        for fora in ("scholar.google", "doi.org/' +"):
            self.assertNotIn(fora, painel)

    def test_traducoes_ficam_no_painel_de_estudo(self):
        html = (RAIZ / "index.html").read_text(encoding="utf-8")
        self.assertIn("dados_traducoes.js", html)          # o site usa para abrir a tradução
        painel = (RAIZ / "painel_local" / "index.html").read_text(encoding="utf-8")
        self.assertIn('data-aba="trad"', painel)


if __name__ == "__main__":
    unittest.main()
