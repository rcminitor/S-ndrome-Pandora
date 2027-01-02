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
        self.assertEqual(lc.validar(_item(vale_ler={"decisao": "partes", "trechos": "p. 1"}), GUIA["pdfs"][0]), [])
        self.assertIn("vale_ler", " ".join(lc.validar(_item(vale_ler={"decisao": "talvez"}), GUIA["pdfs"][0])))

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

    def test_artigo_fora_do_guia_sai_sem_grupo_com_dados_do_inventario(self):
        with tempfile.TemporaryDirectory() as tmp:
            pasta = Path(tmp) / lc.PASTA
            pasta.mkdir(parents=True)
            item = _item(codigo="N9", referencia_curta="Silva e Souza (2020)", paginas_pdf=5)
            (pasta / "N9.json").write_text(json.dumps(item, ensure_ascii=False), encoding="utf-8")
            inventario = Path(tmp) / "dados_inventario.js"
            inventario.write_text('window.DADOS_INVENTARIO = [{"codigo": "N9", "arquivo": "PDF/y.pdf", '
                                  '"ano": "2020", "grupo": "Rede de comparação"}];', encoding="utf-8")
            itens, avisos = lc.ler_comentarios(Path(tmp), GUIA, lc.fora_do_guia(inventario))
            self.assertEqual(avisos, [])
            self.assertEqual((itens[0]["grupo"], itens[0]["arquivo"], itens[0]["autor"], itens[0]["ano"]),
                             ("", "PDF/y.pdf", "Silva e Souza", "2020"))
            self.assertIn("Fora do guia", lc.nota_md(itens[0]))

    def test_normaliza_secao_e_relevancia_com_justificativa(self):
        item = _item(relevancia="alta, como trabalho próximo", onde_usar=[{"destino": "A3", "secao": "Métodos"}])
        lc.normalizar(item)
        self.assertEqual(lc.validar(item, GUIA["pdfs"][0]), [])
        self.assertEqual((item["relevancia"], item["onde_usar"][0]["secao"]), ("alta", "Metodologia"))
        self.assertIn("como trabalho próximo", item["observacoes"])

    def test_releituras_ligadas_ao_acervo_com_paginas_validas(self):
        comentada = {str(i["codigo"]): i for i in lc._carregar_js(RAIZ / "dados_leitura_comentada.js")["itens"]}
        itens = lc._carregar_js(RAIZ / "dados_releituras.js")["itens"]
        codigos = [str(r["codigo"]) for r in itens]
        self.assertEqual(len(codigos), len(set(codigos)))
        for r in itens:
            self.assertIn(r["codigo"], comentada)
            self.assertTrue(lc.data_br(r["data"]), r["codigo"])
            total = comentada[r["codigo"]]["paginas_pdf"]
            if r.get("fonte_lida"):  # leu outra versão: não pode declarar páginas lidas nem hash do PDF
                self.assertRegex(r["fonte_sha256"], r"^[0-9a-f]{64}$")
                self.assertNotIn("paginas_pdf_lidas", r)
                self.assertNotIn("pdf_sha256", r)
            else:
                self.assertRegex(r["pdf_sha256"], r"^[0-9a-f]{64}$")
                self.assertEqual(r["paginas_pdf_lidas"], f"1–{total}")
            soma = int(r["mapa_paginas"].rsplit("+", 1)[1])
            self.assertTrue(r["achados"])
            for a in r["achados"]:
                self.assertTrue(lc._pagina_ok(a["pagina_pdf"], total), (r["codigo"], a))
                self.assertEqual(int(a["pagina_impressa"]), a["pagina_pdf"] + soma, (r["codigo"], a))
        html = (RAIZ / "index.html").read_text(encoding="utf-8")
        dados = html.index('src="dados_releituras.js?v=')
        self.assertLess(dados, html.index('src="estudo_agentes.js?v='))
        self.assertLess(dados, html.index('src="leitura_comentada.js?v='))

    def test_site_nao_carrega_texto_de_pdf(self):
        """O arquivo público só leva comentários: nada de PDF nem de texto extraído."""
        js = RAIZ / "dados_leitura_comentada.js"
        if js.exists():
            texto = js.read_text(encoding="utf-8")
            self.assertNotIn("=== PÁGINA", texto)


if __name__ == "__main__":
    unittest.main()
