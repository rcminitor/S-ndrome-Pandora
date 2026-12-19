# -*- coding: utf-8 -*-
"""Testes da leitura comentada pela IA (validação dos JSON do cofre e arquivo do site)."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "painel_local"))
import leitura_comentada as lc  # noqa: E402

GUIA = {"pdfs": [{"codigo": "S4", "autor": "Amat et al.", "ano": "2016", "grupo": "A",
                  "arquivo": "PDF/Primeiras Leituras/x.pdf", "paginas_pdf": 10}]}


def _item(**extra) -> dict:
    base = {
        "codigo": "S4", "referencia_curta": "Amat et al. (2016)", "titulo": "Stress in owned cats",
        "relevancia": "média", "impressao": "Revisão narrativa.",
        "pontos_principais": [{"ponto": "Previsibilidade e controle.", "pagina_pdf": 1}],
        "como_usar": ["Apoio conceitual."],
        "onde_usar": [{"destino": "Q", "secao": "Revisão de literatura", "para_que": "conceito",
                       "exemplo": "No tópico de estresse, use a p. 1.", "paginas_pdf": [1]}],
    }
    base.update(extra)
    return base


class TestLeituraComentada(unittest.TestCase):
    def test_item_valido_passa(self):
        self.assertEqual(lc.validar(_item(), GUIA["pdfs"][0]), [])

    def test_recusa_pagina_fora_do_pdf_destino_e_secao_invalidos(self):
        ruim = _item(onde_usar=[{"destino": "A9", "secao": "Prefácio", "paginas_pdf": [11]}])
        erros = " | ".join(lc.validar(ruim, GUIA["pdfs"][0]))
        self.assertIn("destino inválido", erros)
        self.assertIn("seção inválida", erros)
        self.assertIn("página fora do PDF", erros)

    def test_gera_site_e_nota_e_deixa_de_fora_o_invalido(self):
        with tempfile.TemporaryDirectory() as tmp:
            raiz, cofre = Path(tmp) / "site", Path(tmp) / "cofre"
            pasta = cofre / lc.PASTA
            pasta.mkdir(parents=True)
            raiz.mkdir()
            (raiz / "dados_leitura.js").write_text("window.DADOS_LEITURA = " + json.dumps(GUIA) + ";", encoding="utf-8")
            (pasta / "S4.json").write_text(json.dumps(_item(), ensure_ascii=False), encoding="utf-8")
            (pasta / "X.json").write_text(json.dumps(_item(codigo="X")), encoding="utf-8")
            g = lc.LeituraComentada(raiz, cofre)
            g.escrever_site()
            dados = lc._carregar_js(raiz / "dados_leitura_comentada.js")
            self.assertEqual([i["codigo"] for i in dados["itens"]], ["S4"])
            self.assertEqual(dados["itens"][0]["grupo"], "A")
            self.assertTrue(any("X.json" in a for a in g.avisos))
            nota = (pasta / "S4.md").read_text(encoding="utf-8")
            self.assertIn("Preparação, não texto da tese", nota)
            self.assertIn("(p. 1 do PDF)", nota)

    def test_site_nao_carrega_texto_de_pdf(self):
        """O arquivo público só leva comentários: nada de PDF nem de texto extraído."""
        js = RAIZ / "dados_leitura_comentada.js"
        if js.exists():
            texto = js.read_text(encoding="utf-8")
            self.assertNotIn("=== PÁGINA", texto)


if __name__ == "__main__":
    unittest.main()
