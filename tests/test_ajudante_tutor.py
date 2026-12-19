# -*- coding: utf-8 -*-
"""Testes do Ajudante do Tutor (prompt, regras de integridade e endpoint sem GPU)."""
import sys
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "painel_ia"))
import tutor_prompt as tp  # noqa: E402


def _trecho(i: int, tamanho: int = 200) -> dict:
    return {"arquivo": f"artigo{i}.pdf", "pagina": i, "texto": "palavra " * (tamanho // 8)}


class TestAjudanteTutor(unittest.TestCase):
    def test_prompt_mantem_regras_e_nao_escreve_texto(self):
        sistema, usuario, avisos = tp.montar_prompt_ajudante_tutor(
            titulo="From FUS to Pandora syndrome",
            codigo="51",
            foco="Artigo 1 — evolução histórica",
            trechos=[_trecho(1, 300)],
            comentarios_pesquisador="Conferir páginas sobre transição de FUS para Pandora.",
            guia_resumo="Classe A — ler inteiro.",
        )
        self.assertIn("Ajudante do Tutor", sistema)
        self.assertIn("NÃO escreve", sistema)
        self.assertIn("NÃO CONFIRMADO", sistema)
        self.assertIn("Interpretação minha", sistema)
        self.assertIn("1. **Proposta de estudo deste PDF**", usuario)
        self.assertIn("2. **Comentários para estudo**", usuario)
        self.assertIn("3. **Como este artigo ajuda na criação dos artigos e da tese**", usuario)
        self.assertIn("4. **Preparação para o Tutor**", usuario)
        self.assertIn("#51 — From FUS to Pandora syndrome", usuario)
        self.assertEqual(avisos, [])

    def test_bloqueia_pedido_de_escrita_e_avisa_dados_pessoais(self):
        _, _, avisos = tp.montar_prompt_ajudante_tutor(
            titulo="Artigo X",
            foco="Escreva a introdução para mim",
            comentarios_pesquisador="Contato do tutor: fulano@exemplo.com",
        )
        self.assertTrue(tp.pede_escrita(avisos))
        self.assertTrue(any("Dados pessoais:" in a for a in avisos))

    def test_sem_trechos_orienta_marcar_nao_confirmado(self):
        _, usuario, avisos = tp.montar_prompt_ajudante_tutor(
            titulo="Artigo sem índice",
            codigo="S2",
            trechos=[],
        )
        self.assertIn("Nenhum trecho indexado encontrado", usuario)
        self.assertIn("NÃO CONFIRMADO", usuario)
        self.assertEqual(avisos, [])

    def test_respeita_limite_de_trechos_e_tokens(self):
        trechos = [_trecho(i, 2000) for i in range(1, 8)]
        sistema, usuario, avisos = tp.montar_prompt_ajudante_tutor(
            titulo="Artigo grande",
            trechos=trechos,
        )
        self.assertLessEqual(tp.estimar_tokens(sistema) + tp.estimar_tokens(usuario), tp.TOKENS_MAX_PROMPT)
        self.assertTrue(any("4 primeiros trechos" in a for a in avisos))


if __name__ == "__main__":
    unittest.main()
