"""A fila de leitura não pode reler o cofre a cada referência nem mudar de resultado por ser mais rápida."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

RAIZ = Path(__file__).resolve().parents[1]
for pasta in ("agentes_crewai", "painel_local"):
    sys.path.insert(0, str(RAIZ / pasta))

try:
    import contexto_cofre  # noqa: E402
except ModuleNotFoundError as erro:          # o GitHub não instala python-dotenv, que aqui só leria o .env
    if erro.name != "dotenv":
        raise
    with mock.patch.dict(sys.modules, {"dotenv": SimpleNamespace(dotenv_values=lambda *_: {})}):
        import contexto_cofre  # noqa: E402
import fila as modulo_fila  # noqa: E402
from cofre import Cofre  # noqa: E402

NOTA = """---
codigo: "{cod}"
titulo: "{tit}"
status: "não lida"
nucleo: "Núcleo 1"
fase: ""
ano: "{ano}"
---
## Referência (ABNT)
> AUTOR. {tit}. {ano}. DOI: {doi}

**PDF:** [[{cod}.pdf]]
"""


class FilaDesempenho(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.raiz = Path(tmp.name)
        for p in ("Fontes", "Fichamentos", "Notas/Tese", "PDF"):
            (self.raiz / p).mkdir(parents=True)
        for cod, tit, ano, doi in (("5", "Environmental enrichment reduces stress", "2006", "10.1000/aaa"),
                                   ("51", "Bladder ultrasound measurement protocol", "2014", "10.1000/bbb"),
                                   ("S1", "Convolutional networks classify radiographs", "2020", "10.1000/ccc")):
            (self.raiz / "Fontes" / f"{cod} — nota.md").write_text(
                NOTA.format(cod=cod, tit=tit, ano=ano, doi=doi), encoding="utf-8")
        env = mock.patch.dict(os.environ, {"COFRE_DIR": str(self.raiz)})
        env.start()
        self.addCleanup(env.stop)
        contexto_cofre._CACHE.clear()
        self.addCleanup(contexto_cofre._CACHE.clear)

    def test_mencao_respeita_o_codigo_inteiro(self):
        fonte = {"stem": "51 — nota", "codigo": "51"}
        for texto, esperado in (("ver #51.", True), ("ver #510", False), ("a/#51", False), ("x#51", False),
                                ("#51/2", False), ("[[51 — nota|x]]", True), ("#5", False), ("#510 e #51", True)):
            self.assertIs(modulo_fila._mencoes(texto, fonte), esperado, texto)

    def test_mencao_ausente_nao_usa_regex(self):
        with mock.patch.object(modulo_fila.re, "search", side_effect=AssertionError("regex desnecessária")):
            self.assertFalse(modulo_fila._mencoes("texto sem código " * 50, {"stem": "51 — nota", "codigo": "51"}))

    def test_casador_da_o_mesmo_resultado_de_no_acervo(self):
        casar = contexto_cofre.casador()
        for texto, doi, cod in (("qualquer", "10.1000/BBB", "51"),
                                ("AUTOR. Environmental enrichment reduces stress. 2006.", "", "5"),
                                ("AUTOR. Environmental enrichment reduces stress. 1999.", "", None),
                                ("Outro assunto qualquer 2020", "", None)):
            for f in (casar(texto, doi), contexto_cofre.no_acervo(texto, doi)):
                self.assertEqual(f["codigo"] if f else None, cod, texto)

    def test_citacoes_consultam_as_fontes_uma_vez(self):
        refs = [{"texto": f"AUTOR. Sem par número {i}. 2001.", "doi": ""} for i in range(20)]
        refs.append({"texto": "x", "doi": "10.1000/ccc", "citada_em": ["Introdução"]})
        (self.raiz / "PDF" / "artigo.leitura.json").write_text(json.dumps({"referencias": refs}), encoding="utf-8")
        cofre = Cofre(self.raiz, self.raiz / "Leitura")
        f = modulo_fila.Fila(cofre, None, self.raiz / "Notas" / "Tese", {"acervo": self.raiz / "PDF"},
                             casador=contexto_cofre.casador)
        with mock.patch.object(contexto_cofre, "fontes", wraps=contexto_cofre.fontes) as lidas:
            cit = f._citacoes({x["codigo"]: x for x in cofre.todas()})
        self.assertEqual(cit["S1"]["relevante"], {"artigo"})
        self.assertEqual(lidas.call_count, 1)


if __name__ == "__main__":
    unittest.main()
