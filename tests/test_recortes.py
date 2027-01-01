import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "painel_ia"))

try:
    import pymupdf
    import recortes
except ImportError:
    pymupdf = recortes = None


@unittest.skipIf(recortes is None, "pymupdf ausente")
class TestRecortes(unittest.TestCase):
    def test_legenda_so_no_inicio_de_bloco_e_nao_em_frase(self):
        self.assertEqual(recortes.chave("**Fig. 2.** Modelo"), "fig2")
        self.assertEqual(recortes.chave("Figure 1 Photograph of a cat"), "fig1")
        self.assertEqual(recortes.chave("TABLE IV\nResultados"), "tabiv")
        self.assertIsNone(recortes.chave("Figure 1 shows the cat"))
        self.assertEqual(recortes.chave("Table 2-0wner-reported signs"), "tab2")
        self.assertEqual(recortes.chave("Table1·Results"), "tab1")
        self.assertEqual(recortes.chave("Table-2: Clinical signs"), "tab2")
        self.assertEqual(recortes.chave("Table l-Final diagnosis"), "tab1")
        self.assertIsNone(recortes.chave("Figure 1-3 show the cats"))
        self.assertIsNone(recortes.chave("As seen in Table 1."))

    def test_imagem_sem_legenda_e_pagina_pedida(self):
        with tempfile.TemporaryDirectory() as tmp:
            pdf = Path(tmp) / "a.pdf"
            doc = pymupdf.open()
            foto = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 40, 30), False)
            doc.new_page().insert_image(pymupdf.Rect(50, 50, 450, 350), pixmap=foto)
            doc.new_page().insert_text((100, 100), "Texto")
            doc.save(pdf)
            doc.close()
            (Path(tmp) / "paginas_extras.json").write_text("[2]", encoding="utf-8")
            feitos = recortes.recortar(pdf, Path(tmp) / "r")
            self.assertEqual(feitos, {"figp1": ["figp1_p1.png"], "figp2": ["figp2_p2.png"]})

    def test_figuras_lado_a_lado_nao_se_repetem(self):
        with tempfile.TemporaryDirectory() as tmp:
            pdf = Path(tmp) / "a.pdf"
            doc = pymupdf.open()
            pagina = doc.new_page()
            for x, n in ((60, 1), (320, 2)):
                pagina.draw_rect(pymupdf.Rect(x, 100, x + 200, 250), fill=(0.5, 0.5, 0.5))
                pagina.insert_text((x, 270 + 12 * n), f"Figure {n}. Box")  # alturas diferentes: blocos separados
            doc.save(pdf)
            doc.close()
            feitos = recortes.recortar(pdf, Path(tmp) / "r")
            for nomes in feitos.values():
                self.assertLess(pymupdf.Pixmap(Path(tmp) / "r" / nomes[0]).width, 600)

    def test_recorta_e_distribui_junto_da_legenda(self):
        with tempfile.TemporaryDirectory() as tmp:
            pdf = Path(tmp) / "a.pdf"
            doc = pymupdf.open()
            pagina = doc.new_page()
            pagina.draw_rect(pymupdf.Rect(100, 100, 400, 300), fill=(0.5, 0.5, 0.5))
            pagina.insert_text((100, 330), "Figure 1. A grey box")
            doc.save(pdf)
            doc.close()
            feitos = recortes.recortar(pdf, Path(tmp) / "r")
            self.assertEqual(feitos, {"fig1": ["fig1_p1.png"]})
            imagem = pymupdf.Pixmap(Path(tmp) / "r" / "fig1_p1.png")
            self.assertLess(imagem.height, 600)  # recortou a figura, não a página inteira
        extras = recortes.distribuir(["Intro", "Figure 1. A grey box", "Fim"], {**feitos, "tab9": ["tab9_p1.png"]}, "r/")
        self.assertEqual(extras[1], ["![fig1](r/fig1_p1.png)"])
        self.assertIn("![tab9](r/tab9_p1.png)", extras[2])


if __name__ == "__main__":
    unittest.main()
