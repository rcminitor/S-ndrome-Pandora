import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "painel_local"))
from contar_leituras import ARQUIVO, contar_acervo, integrar_contagens, resumir

CONTAGEM = {"paragrafos": 9, "relevantes": 5, "referencias": 20, "citadas": 18, "avisos": []}


class ContarLeituras(unittest.TestCase):
    def test_nao_reconhecido_fica_vazio_e_nunca_vira_zero(self):
        t = [NS(pontos=2), NS(pontos=0)]
        self.assertIsNone(resumir([], [])["relevantes"])
        sem_refs = resumir(t, [])
        self.assertEqual(sem_refs["relevantes"], 1)
        self.assertIsNone(sem_refs["referencias"])
        sem_citacao = resumir(t, [NS(citada_em=[])])
        self.assertEqual(sem_citacao["referencias"], 1)
        self.assertIsNone(sem_citacao["citadas"])
        self.assertTrue(sem_refs["avisos"] and sem_citacao["avisos"])
        self.assertEqual(resumir(t, [NS(citada_em=[1]), NS(citada_em=[])])["citadas"], 1)

    def test_rele_so_pdf_alterado_e_erro_nao_derruba_os_outros(self):
        with tempfile.TemporaryDirectory() as tmp:
            r = Path(tmp)
            (r / "a.pdf").write_bytes(b"a")
            itens = [dict(codigo="1", arquivo="a.pdf"), dict(codigo="2", arquivo="falta.pdf")]
            lidos = []
            contar = lambda pdf: lidos.append(pdf.name) or dict(CONTAGEM)
            artigos, erros = contar_acervo(itens, r, contar)
            self.assertEqual(list(artigos), ["1"])
            self.assertEqual(len(erros), 1)
            contar_acervo(itens, r, contar)
            self.assertEqual(lidos, ["a.pdf"])
            (r / "a.pdf").write_bytes(b"b")
            contar_acervo(itens, r, contar)
            self.assertEqual(lidos, ["a.pdf", "a.pdf"])
            # PDF alterado que falha não conserva a contagem antiga.
            (r / "a.pdf").write_bytes(b"c")
            artigos, _ = contar_acervo(itens, r, lambda pdf: 1 / 0)
            self.assertEqual(artigos, {})
            _, erros = contar_acervo(itens, r, contar, parar=lambda: True)
            self.assertEqual(lidos, ["a.pdf", "a.pdf"])
            self.assertIn("PARAR_TODOS", erros[0])

    def test_integra_sem_tocar_no_painel_nem_na_leitura_humana(self):
        with tempfile.TemporaryDirectory() as tmp:
            r = Path(tmp)
            vazia = dict(codigo="1", relevantes=None, referencias=None, citadas=None, baixadas=None, eu_li="")
            painel = dict(codigo="50", relevantes=30, referencias=21, citadas=21, baixadas=0, eu_li="2026-12-19")
            saida = [dict(vazia), dict(painel)]
            self.assertEqual(integrar_contagens(saida, r), [])          # sem arquivo, nada muda
            self.assertEqual(saida, [vazia, painel])
            arq = r / ARQUIVO
            arq.parent.mkdir()
            arq.write_text(json.dumps({"schema_version": 1, "artigos": {"1": CONTAGEM, "50": CONTAGEM}}), encoding="utf-8")
            integrar_contagens(saida, r)
            self.assertEqual((saida[0]["relevantes"], saida[0]["citadas"]), (5, 18))
            self.assertTrue(saida[0]["contagem_automatica"])
            self.assertIsNone(saida[0]["baixadas"])                     # nada foi baixado
            self.assertEqual(saida[0]["eu_li"], "")
            self.assertEqual(saida[1], painel)
            arq.write_text("{", encoding="utf-8")
            self.assertTrue(integrar_contagens(saida, r))


if __name__ == "__main__":
    unittest.main()
