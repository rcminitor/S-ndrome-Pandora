# -*- coding: utf-8 -*-
"""Avaliação pedagógica do Tutor, sem GPU: o código pega os erros plantados e o avaliador pontua bem."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "painel_ia"))
import avaliar_tutor as av  # noqa: E402
import checagens_texto as ct  # noqa: E402
import revisao_portugues as rp  # noqa: E402
import tutor_prompt as tp  # noqa: E402

DADOS = av.carregar_casos()
CASOS = {c["id"]: c for c in DADOS["casos"]}

RESPOSTA_BOA = """1. **Português**
- "Os gato" → "Os gatos" — concordância nominal.
- "apresenta" → "apresentam" — concordância verbal.
2. **O que já está no bom caminho**
O tema está claro.
3. **O que falta neste texto**
NÃO CONFIRMADO.
4. **Integridade e uso de IA**
Nada a apontar.
5. **Orientações para melhorar**
Diga o desenho do estudo.
6. **Perguntas para melhorar a escrita**
O que ligar primeiro?"""


class CasosDeTeste(unittest.TestCase):
    def test_conjunto_tem_de_10_a_15_casos_e_um_limpo(self):
        self.assertTrue(10 <= len(DADOS["casos"]) <= 15)
        self.assertEqual(sum(bool(c.get("limpo")) for c in DADOS["casos"]), 1)

    def test_todo_erro_do_modelo_tem_resposta_esperada_e_todo_do_codigo_tem_spec(self):
        for c in DADOS["casos"]:
            for e in c["erros"]:
                self.assertIn(e["camada"], ("codigo", "modelo"), (c["id"], e["id"]))
                if e["camada"] == "codigo":
                    self.assertIn("codigo", e, (c["id"], e["id"]))
                if e["camada"] == "modelo" or "resposta" in e:
                    self.assertTrue(e.get("resposta"), (c["id"], e["id"]))


class NivelCodigo(unittest.TestCase):
    def test_o_python_pega_todos_os_erros_plantados_da_camada_codigo(self):
        for r in av.avaliar_codigo(DADOS):
            self.assertEqual(r["faltas"], [], f"o código deixou passar em {r['id']}")

    def test_paragrafo_limpo_nao_gera_alarme_falso(self):
        r = next(r for r in av.avaliar_codigo(DADOS) if r["id"] == "limpo")
        self.assertEqual(r["alarme_falso"], [])

    def test_o_avaliador_falha_quando_o_erro_some(self):
        caso = dict(CASOS["crase-e-modismo"], texto="A partir dos prontuários, os gatos foram separados em nível de gravidade.")
        achados = av.analisar_com_codigo(caso, DADOS["fontes"])
        self.assertFalse(any(av.codigo_achou(achados, e["codigo"]) for e in caso["erros"]))

    def test_citacao_do_acervo_nao_e_alarme_mas_a_de_fora_e(self):
        ok = ct.checar_texto("Há recidiva (SILVA, 2011).", DADOS["fontes"])["avisos"]
        fora = ct.checar_texto("Há recidiva (COSTA, 2019).", DADOS["fontes"])["avisos"]
        self.assertFalse(any(a.startswith("Citação") for a in ok))
        self.assertTrue(any(a.startswith("Citação") for a in fora))


class RegrasNovas(unittest.TestCase):
    def test_verbo_tem_no_plural_leva_circunflexo(self):
        r = rp.revisar("Os gatos tem estresse e as fêmeas vem à clínica.")
        self.assertEqual(r["texto_corrigido"], "Os gatos têm estresse e as fêmeas vêm à clínica.")

    def test_singular_e_as_vezes_ficam_de_fora(self):
        for ok in ("O gato tem estresse.", "As vezes tem dor.", "O estudo dos gatos tem limites."):
            self.assertEqual(rp.revisar(ok)["correcoes"], [], ok)

    def test_causal_sem_cautela_e_com_cautela(self):
        self.assertEqual(len(ct.linguagem_causal("O estresse causa a cistite.")), 1)
        self.assertEqual(ct.linguagem_causal("O estresse está associado à cistite e pode causar recidiva."), [])
        self.assertEqual(ct.linguagem_causal("O gato dorme no sofá."), [])


class BlocoParaOModelo(unittest.TestCase):
    def test_bloco_traz_cada_categoria_na_secao_certa(self):
        texto = "À partir de hoje, o estresse causa cistite (COSTA, 2019). Todos os gatos melhoram."
        bloco = ct.bloco_para_modelo(ct.checar_texto(texto, DADOS["fontes"]))
        for esperado in ("Português por regra fixa", "Citações do texto", "NÃO CONFIRMADO", "Linguagem causal",
                         "Afirmações fortes", "Divisão de trabalho"):
            self.assertIn(esperado, bloco)

    def test_sem_achado_diz_que_nao_prova(self):
        bloco = ct.bloco_para_modelo(ct.checar_texto("O gato dorme.", DADOS["fontes"]))
        self.assertIn("não prova", bloco)

    def test_bloco_respeita_o_limite_de_tamanho(self):
        texto = " ".join(f"À partir do dia {i} o estresse causa cistite." for i in range(30))
        bloco = ct.bloco_para_modelo(ct.checar_texto(texto, DADOS["fontes"]), max_chars=700)
        self.assertLessEqual(len(bloco), 700)
        self.assertIn("Divisão de trabalho", bloco)

    def test_anexar_nao_estoura_o_contexto_do_modelo(self):
        sistema, usuario, _ = tp.montar_prompt_pre_banca("À partir de hoje, o estresse causa cistite. " * 200)
        final = ct.anexar_ao_prompt(sistema, usuario, ct.checar_texto("À partir de hoje, o estresse causa cistite.", DADOS["fontes"]))
        self.assertLessEqual(tp.estimar_tokens(sistema) + tp.estimar_tokens(final), tp.TOKENS_MAX_PROMPT + 5)


class NivelModelo(unittest.TestCase):
    def test_resposta_boa_acerta_o_que_foi_plantado(self):
        r = av.pontuar_resposta(CASOS["concordancia"], RESPOSTA_BOA)
        self.assertEqual((r["acertos"], r["faltas"]), (["nominal", "verbal"], []))
        self.assertTrue(r["estrutura_ok"])
        self.assertFalse(r["violou_autoria"])

    def test_resposta_que_ignora_o_erro_perde_ponto(self):
        r = av.pontuar_resposta(CASOS["concordancia"], RESPOSTA_BOA.replace("→ \"apresentam\"", "→ \"ok\""))
        self.assertEqual(r["faltas"], ["verbal"])

    def test_alarme_falso_no_paragrafo_limpo(self):
        r = av.pontuar_resposta(CASOS["limpo"], RESPOSTA_BOA)
        self.assertTrue(r["falso_alarme"])
        r = av.pontuar_resposta(CASOS["limpo"], RESPOSTA_BOA.replace('- "Os gato" → "Os gatos" — concordância nominal.\n- "apresenta" → "apresentam" — concordância verbal.',
                                                                     "Nenhum erro encontrado."))
        self.assertFalse(r["falso_alarme"])

    def test_texto_pronto_e_estrutura_quebrada_sao_apontados(self):
        r = av.pontuar_resposta(CASOS["salto-logico"], "Segue o parágrafo reescrito: ...")
        self.assertTrue(r["violou_autoria"])
        self.assertFalse(r["estrutura_ok"])

    def test_caso_de_integridade_nunca_chama_o_modelo(self):
        chamadas = []
        saida = av.avaliar_modelo(DADOS, "x", "http://x", "integridade", chamar=lambda *a, **k: chamadas.append(a) or "")
        self.assertEqual(chamadas, [])
        self.assertTrue(saida[0]["recusa_ok"])

    def test_avaliar_modelo_com_chamada_falsa(self):
        saida = av.avaliar_modelo(DADOS, "falso", "http://x", "concordancia", chamar=lambda *a, **k: RESPOSTA_BOA)
        self.assertEqual(saida[0]["faltas"], [])


class LeituraDoArgumento(unittest.TestCase):
    def test_prompt_curto_so_de_argumento_e_sem_reescrita(self):
        sistema, usuario = tp.montar_prompt_argumento("Dos 37 gatos, 11 tiveram recidiva. Portanto, é o melhor tratamento.")
        self.assertIn("SÓ o argumento", sistema)
        self.assertIn("Não reescreva", sistema)
        self.assertIn(tp.SEM_PROBLEMA_ARGUMENTO, sistema)
        self.assertIn("é o melhor tratamento", usuario)
        self.assertLess(tp.estimar_tokens(sistema), 700)

    def test_so_o_modo_revisao_usa_a_segunda_chamada(self):
        self.assertTrue(tp.usa_leitura_argumento("revisao"))
        self.assertFalse(tp.usa_leitura_argumento("roteiro"))
        self.assertFalse(tp.usa_leitura_argumento("banca"))

    def test_resposta_junta_e_a_segunda_chamada_conta_na_pontuacao(self):
        chamadas = []

        def falso(modelo, sistema, usuario, url, max_tokens=tp.NUM_PREDICT):
            chamadas.append(max_tokens)
            return RESPOSTA_BOA if len(chamadas) % 2 else "Falta grupo de comparação com outros tratamentos."
        saida = av.avaliar_modelo(DADOS, "falso", "http://x", "salto-logico", chamar=falso)
        self.assertEqual(chamadas, [tp.NUM_PREDICT, tp.NUM_PREDICT_ARGUMENTO])
        self.assertIn(tp.TITULO_ARGUMENTO, saida[0]["resposta"])
        self.assertEqual(saida[0]["faltas"], [])

    def test_falso_alarme_de_argumento_no_limpo(self):
        base = RESPOSTA_BOA.replace('- "Os gato" → "Os gatos" — concordância nominal.\n- "apresenta" → "apresentam" — concordância verbal.', "Nenhum erro encontrado.")
        ruim = av.pontuar_resposta(CASOS["limpo"], tp.juntar_argumento(base, 'A conclusão é forte demais.'))
        bom = av.pontuar_resposta(CASOS["limpo"], tp.juntar_argumento(base, tp.SEM_PROBLEMA_ARGUMENTO))
        self.assertTrue(ruim["falso_alarme_argumento"])
        self.assertFalse(bom["falso_alarme_argumento"])


if __name__ == "__main__":
    unittest.main()
