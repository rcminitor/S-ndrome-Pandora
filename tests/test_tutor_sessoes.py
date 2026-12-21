# -*- coding: utf-8 -*-
"""Testes das sessões persistentes, diff de versões, modos do Tutor e SSE, sem GPU."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "painel_ia"))
import tutor_prompt as tp  # noqa: E402
import tutor_sessoes as ts  # noqa: E402


class TestTutorSessoes(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.db = self.tmp / "tutor_sessoes.db"

    def test_crud_sessoes_e_turnos(self):
        s = ts.criar_sessao(self.db, capitulo="Introdução.md", titulo="Parágrafo HHA", modo="revisao")
        self.assertEqual(s["capitulo"], "Introdução.md")
        self.assertEqual(s["modo"], "revisao")

        ts.registrar_turno(
            self.db, s["id"], "revisao",
            rascunho="Os gato sofrem estresse.",
            resposta_aluno="",
            avaliacao_tutor="1. **Português**\n\"Os gato\" → \"Os gatos\" — concordância nominal.",
            modelo="qwen3:14b",
            avisos=["aviso teste"],
            evidencias=[{"arquivo": "51.pdf", "pagina": 3, "caminho_relativo": "PDF/51.pdf"}],
        )
        ts.registrar_turno(
            self.db, s["id"], "banca",
            rascunho="Os gatos sofrem estresse crônico.",
            resposta_aluno="Corrigi a concordância e inclui o termo crônico.",
            avaliacao_tutor="1. **Português**\n\"inclui\" → \"incluí\" — acentuação.",
            modelo="qwen3:14b",
        )

        lista = ts.listar_sessoes(self.db)
        self.assertEqual(len(lista), 1)
        self.assertEqual(lista[0]["total_turnos"], 2)
        self.assertEqual(lista[0]["modo"], "banca")

        carregada = ts.obter_sessao(self.db, s["id"])
        self.assertIsNotNone(carregada)
        self.assertEqual(len(carregada["turnos"]), 2)
        self.assertEqual(carregada["turnos"][0]["avisos"], ["aviso teste"])
        self.assertEqual(carregada["turnos"][0]["evidencias"][0]["pagina"], 3)

        hist = ts.formatar_historico_sessao(carregada["turnos"], max_chars=2000)
        self.assertIn("[Turno 1 — revisao]", hist)
        self.assertIn("[Turno 2 — banca]", hist)
        self.assertIn("Corrigi a concordância", hist)

        self.assertTrue(ts.excluir_sessao(self.db, s["id"]))
        self.assertIsNone(ts.obter_sessao(self.db, s["id"]))

    def test_diff_rascunho_detecta_mudancas_e_ignora_igual(self):
        self.assertEqual(ts.resumir_diff_rascunho("texto igual", "texto igual"), "")
        self.assertEqual(ts.resumir_diff_rascunho("", "novo texto"), "")

        diff = ts.resumir_diff_rascunho(
            "Os gato tem estresse no ambiente domestico.",
            "Os gatos apresentam estresse crônico no ambiente doméstico (Buffington, 2014).",
        )
        self.assertIn("Evolução do texto", diff)
        self.assertIn("Trocou", diff)
        self.assertIn("Buffington", diff)

    def test_modos_roteiro_e_banca_e_diff_no_prompt(self):
        _, u_rot, _ = tp.montar_prompt_pre_banca(
            "Quero mostrar a passagem de FLUTD para Síndrome de Pandora.",
            modo="roteiro",
        )
        self.assertIn("Roteiro antes de escrever", u_rot)
        self.assertIn("cadeia da tese", u_rot)
        self.assertIn("Ideia / plano do Romulo", u_rot)

        _, u_ban, _ = tp.montar_prompt_pre_banca(
            "Escolhemos 1D-CNN por capturar padrões temporais.",
            modo="banca",
            diff_rascunho='- Trocou "usamos" → "escolhemos"',
            historico_tutor="[Turno 1] Pergunta anterior",
        )
        self.assertIn("Arguição de Banca", u_ban)
        self.assertIn("Mudanças feitas pelo Romulo", u_ban)
        self.assertIn("Histórico recente desta sessão", u_ban)


if __name__ == "__main__":
    unittest.main()
