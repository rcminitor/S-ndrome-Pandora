# -*- coding: utf-8 -*-
"""Checagens novas do tutor, sem GPU e sem PDF de verdade (texto inventado, sem direito autoral).

- conferir_fichamento: citação, página e número do fichamento contra o texto das páginas do PDF.
- revisao_portugues: correção pontual, sem mudar o sentido nem aumentar o texto.
- checagens_texto: estilo, frase sem fonte e citações (AUTOR, ano) no acervo.
"""
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "painel_ia"))
import checagens_texto as ct  # noqa: E402
import conferir_fichamento as cf  # noqa: E402
import revisao_portugues as rp  # noqa: E402

# Páginas do "PDF" inventado: a página impressa é a página do PDF + 100.
PAGINAS = {
    1: "Journal of Invented Feline Studies. The cats were housed in groups and observed daily.",
    2: "Of the 412 cats screened, 37 had recurrent signs of lower urinary tract disease and were "
       "enrolled in the study. Environmental modification reduced the recurrence of",
    3: "clinical signs in most of the enrolled cats over twelve months of follow-up. "
       "Mean age was 6,4 years.",
    4: "Stress responses were measured by owner questionnaire at each visit to the clinic.",
}

FICHAMENTO = """---
tipo: fichamento
codigo: "99"
---

# Fichamento — Estudo inventado

**PDF:** [[PDF/Inventado/estudo.pdf]] · página impressa = página do PDF + 100

## Dados

- Foram triados 412 gatos e 37 entraram no estudo (p. 102).
- Idade média de 6,4 anos (p. 103).
- "The cats were housed in groups and observed daily" (p. 101).
- "Environmental modification reduced the recurrence of clinical signs in most of the enrolled cats" (pp. 102–103).
- "Stress responses were measured by owner questionnaire" (p. 101).
- 412 gatos triados (p. 104).
- "Diet alone cured every single cat in the trial" (p. 103).

## Minha leitura

- "Isto aqui é ideia minha e não está no PDF" (p. 101).
"""


class ConferirFichamento(unittest.TestCase):
    def setUp(self):
        self.res = cf.conferir_fichamento(FICHAMENTO, PAGINAS, "99")

    def _situacao(self, trecho):
        for r in self.res["itens"]:
            if trecho in r["texto"]:
                return r["situacao"]
        self.fail(f"item não extraído: {trecho}")

    def test_deslocamento_declarado(self):
        self.assertEqual(self.res["deslocamento"], 100)
        self.assertEqual(cf.deslocamento_declarado("página do PDF = página impressa"), 0)

    def test_numeros_e_citacoes_que_conferem(self):
        self.assertEqual(self._situacao("412"), "confere")
        self.assertEqual(self._situacao("6,4"), "confere")
        self.assertEqual(self._situacao("housed in groups"), "confere")

    def test_citacao_que_atravessa_duas_paginas(self):
        self.assertEqual(self._situacao("Environmental modification"), "confere")

    def test_pagina_errada_e_citacao_inexistente(self):
        self.assertEqual(self._situacao("Stress responses"), "outra_pagina")
        self.assertEqual(self._situacao("Diet alone"), "nao_encontrado")

    def test_numero_em_imagem_na_pagina_citada(self):
        texto = (
            "página impressa = página do PDF + 100\n"
            "- 412 gatos e 68 registros (Fig. 1, p. 104)."
        )
        pdf = Path("inventado.pdf")
        ocr_pdf = SimpleNamespace(ler_imagens_das_paginas=Mock(return_value={4: "[n=412]"}))
        with patch.dict(sys.modules, {"ocr_pdf": ocr_pdf}):
            resultado = cf.conferir_fichamento(texto, PAGINAS, pdf=pdf)

        ocr_pdf.ler_imagens_das_paginas.assert_called_once_with(pdf, {4})
        itens = {item["texto"]: item for item in resultado["itens"]}
        self.assertEqual(itens["412"]["situacao"], "confere")
        self.assertEqual(itens["412"]["paginas_achadas"], [104])
        self.assertIn("OCR", itens["412"]["detalhe"])
        self.assertEqual(itens["68"]["situacao"], "nao_encontrado")

    def test_secao_de_leitura_propria_fica_de_fora(self):
        textos = [r["texto"] for r in self.res["itens"]]
        self.assertFalse(any("ideia minha" in t for t in textos))

    def test_traducao_em_portugues_de_pdf_em_ingles(self):
        texto = FICHAMENTO.replace('"Stress responses were measured by owner questionnaire"',
                                   '"As respostas de estresse foram medidas por questionário do tutor"')
        res = cf.conferir_fichamento(texto, PAGINAS, "99")
        situacoes = [r["situacao"] for r in res["itens"]]
        self.assertIn("traducao", situacoes)

    def test_deslocamento_deduzido_sem_declaracao(self):
        texto = FICHAMENTO.replace(" · página impressa = página do PDF + 100", "")
        sem_erro = texto.replace('- "Stress responses were measured by owner questionnaire" (p. 101).\n', "")
        self.assertEqual(cf.conferir_fichamento(sem_erro, PAGINAS, "99")["deslocamento"], 100)
        # Com uma citação na página errada, as citações empatam: não deduz e avisa que não foi declarada.
        res = cf.conferir_fichamento(texto, PAGINAS, "99")
        self.assertIn("não declarada", res["origem_deslocamento"])

    def test_relatorio_so_aponta(self):
        self.assertIn("Quem decide e corrige o fichamento é você", self.res["relatorio"])
        self.assertEqual(cf.caminho_pdf(FICHAMENTO), "PDF/Inventado/estudo.pdf")


class RevisaoPortugues(unittest.TestCase):
    def test_regras_fixas_e_texto_nao_cresce(self):
        texto = "Houveram muitos casos de de recidiva. Nao sei se a dieta ajuda ."
        r = rp.revisar(texto)
        trocas = {(c["original"], c["correcao"]) for c in r["correcoes"]}
        self.assertIn(("Houveram", "Houve"), trocas)
        self.assertIn(("Nao", "Não"), trocas)
        self.assertLessEqual(r["caracteres_depois"], r["caracteres_antes"])

    def test_e_no_lugar_do_verbo_ser_so_avisa(self):
        achados = rp.correcoes_fixas("A Síndrome de Pandora e causada pelo estresse.")
        self.assertEqual([(c.original, c.correcao) for c in achados], [("e causada pelo", None)])
        for certo in ("A doença é crônica e causada pelo estresse.", "O estresse aumentou e foi causado por barulho.",
                      "A Síndrome de Pandora é causada pelo estresse."):
            self.assertEqual(rp.correcoes_fixas(certo), [], certo)

    def test_citacao_entre_aspas_e_bloco_de_citacao_nao_mudam(self):
        texto = 'Ele escreveu "nao houveram casos" na nota.\n> [!quote] p. 3\n> Nao houveram casos.\n'
        r = rp.revisar(texto)
        self.assertEqual(r["correcoes"], [])

    def test_modelo_nao_pode_mudar_sentido(self):
        texto = "Os gatos sensiveis nao melhoram com a dieta."
        propostas = [
            {"original": "sensiveis", "correcao": "sensíveis", "regra": "acento"},
            {"original": "nao melhoram", "correcao": "melhoram", "regra": "x"},  # tira a negação
            {"original": "com a dieta", "correcao": "com a dieta úmida e o enriquecimento ambiental", "regra": "x"},
        ]
        r = rp.revisar(texto, propostas)
        trocas = {(c["original"], c["correcao"]) for c in r["correcoes"]}
        self.assertIn(("sensiveis", "sensíveis"), trocas)
        self.assertNotIn(("nao melhoram", "melhoram"), trocas)
        self.assertEqual(len(r["recusadas"]), 2)

    def test_resposta_do_modelo_fora_do_formato(self):
        self.assertIsNone(rp.ler_resposta_modelo("não sei"))
        self.assertEqual(rp.ler_resposta_modelo("[]"), [])
        self.assertEqual(len(rp.ler_resposta_modelo('ok [{"original": "a", "correcao": "b"}]')), 1)


FONTES = {
    "51": {"codigo": "51", "ano": "2011", "titulo": "Idiopathic cystitis in domestic cats",
           "abnt": "SILVA, A. B. Idiopathic cystitis in domestic cats. 2011.", "procedencia": "✔️",
           "tem_fichamento": True},
    "12": {"codigo": "12", "ano": "2006", "titulo": "Environmental enrichment and stress in indoor cats",
           "abnt": "SOUZA, C. et al. Environmental enrichment and stress in indoor cats. 2006.",
           "procedencia": "🟡", "tem_fichamento": False},
}

PERFIL = """### NÃO copiar (vícios)

- **"Dessa forma" em excesso.**
- **"não apenas… mas também"** como fórmula de ênfase.
- **Autoelogio:** "abordagem inovadora" (p. 15).
- **Citação redundante:** "Molina *et al.* (MOLINA, 2023)" (p. 23).
"""


class ChecagensTexto(unittest.TestCase):
    def test_marcas_de_estilo(self):
        texto = ("Dessa forma, o estresse é crucial — e pesa no quadro. Dessa forma, o manejo muda.\n"
                 "O método não apenas mede, mas também reduz o estresse, numa abordagem inovadora.")
        tipos = [a["tipo"] for a in ct.marcas_de_estilo(texto, PERFIL)]
        self.assertIn("travessão", tipos)
        self.assertIn("ênfase", tipos)
        self.assertIn("conectivo repetido", tipos)
        self.assertEqual(tipos.count("vício do seu perfil"), 2)  # "não apenas… mas também" e "abordagem inovadora"

    def test_vicios_do_perfil_sem_exemplo_de_citacao(self):
        vicios = ct.vicios_do_perfil(PERFIL)
        self.assertIn("abordagem inovadora", vicios)
        self.assertFalse(any("molina" in v for v in vicios))

    def test_frase_sem_fonte_com_sugestao(self):
        texto = ("Sabe-se que o enriquecimento ambiental reduz o estresse em todos os gatos.\n"
                 "Todos os gatos tiveram recidiva (SILVA, 2011).\n"
                 "O gato vive em casa.")
        achados = ct.frases_sem_fonte(texto, FONTES)
        self.assertEqual(len(achados), 1)
        self.assertEqual(achados[0]["linha"], 1)
        self.assertEqual(achados[0]["sugestoes"][0]["codigo"], "12")

    def test_busca_semantica_que_falha_nao_derruba(self):
        def busca_quebrada(_):
            raise RuntimeError("sem Ollama")
        achados = ct.frases_sem_fonte("A maioria dos gatos com cistite melhora.", FONTES, busca_quebrada)
        self.assertEqual(len(achados), 1)

    def test_citacoes_no_acervo(self):
        texto = "Segundo Silva (2011), há recidiva. Há estresse (SOUZA et al., 2006). Outro dado (COSTA, 2019)."
        res = {c["citacao"].split(",")[0].upper(): c["situacao"] for c in ct.conferir_citacoes_texto(texto, FONTES)}
        self.assertEqual(res["SILVA"], "no_acervo")
        self.assertEqual(res["SOUZA"], "referencia_pendente")
        self.assertEqual(res["COSTA"], "fora_do_acervo")

    def test_citacao_com_tres_autores_e_a_do_primeiro(self):
        for texto, autor in (("Buffington, Westropp e Chew (2014) propuseram.", "Buffington"),
                             ("Para Stella, Croney e Buffington (2013, p. 2), sim.", "Stella"),
                             ("No Brasil, Lima e Souza (2026) viram.", "Lima"),
                             ("Assim, Lima e Souza (2026) viram.", "Lima"),
                             ("Em gatos, Lima (2026) viu.", "Lima")):
            self.assertEqual([c["autor"] for c in ct.citacoes_do_texto(texto)], [autor], texto)

    def test_citacao_direta_conferida_no_pdf(self):
        def paginas(_fonte):
            return PAGINAS, 100
        certo = 'Eles dizem que "the cats were housed in groups and observed daily" (SILVA, 2011, p. 101).'
        errado = 'Eles dizem que "the cats were housed in groups and observed daily" (SILVA, 2011, p. 104).'
        self.assertEqual(ct.conferir_citacoes_texto(certo, FONTES, paginas)[0]["situacao"], "confere")
        self.assertEqual(ct.conferir_citacoes_texto(errado, FONTES, paginas)[0]["situacao"], "outra_pagina")

    def test_checar_texto_junta_avisos(self):
        r = ct.checar_texto("Sabe-se que todos os gatos melhoram — sempre (COSTA, 2019).", FONTES, PERFIL)
        self.assertTrue(any(a.startswith("Citação") for a in r["avisos"]))
        self.assertTrue(any(a.startswith("Estilo") for a in r["avisos"]))


class DossieFichamentoIA(unittest.TestCase):
    def test_monta_dossie_com_erros_e_paginas_relevantes_do_pdf(self):
        conf = cf.conferir_fichamento(FICHAMENTO, PAGINAS, "99")
        dossie = cf.montar_dossie_correcao_ia(
            FICHAMENTO, PAGINAS, "99", conf, relatorio_portugues="Sem erros.", pdf_nome="estudo.pdf"
        )
        self.assertEqual(dossie["erros_totais"], 3)
        self.assertIn(1, dossie["paginas_incluidas"])
        self.assertIn(2, dossie["paginas_incluidas"])
        self.assertIn(3, dossie["paginas_incluidas"])
        self.assertIn(4, dossie["paginas_incluidas"])
        self.assertIn("NÃO CONFIRMADO", dossie["dossie_prompt"])
        self.assertIn("Portaria CAPES nº 494/2026", dossie["dossie_prompt"])
        self.assertIn("Páginas relevantes do PDF original", dossie["dossie_prompt"])

    def test_valida_correcao_da_ia_externa_resolvendo_erros(self):
        corrigido = (
            FICHAMENTO
            .replace(
                '- "Stress responses were measured by owner questionnaire" (p. 101).',
                '- "Stress responses were measured by owner questionnaire" (p. 104).',
            )
            .replace("- 412 gatos triados (p. 104).", "- 412 gatos triados (p. 102).")
            .replace('- "Diet alone cured every single cat in the trial" (p. 103).', "- Cura por dieta isolada: NÃO CONFIRMADO.")
        )
        resposta_ia = "Correções:\n- p. 101 -> p. 104\n\n```markdown\n" + corrigido + "\n```"
        val = cf.validar_correcao_ia(FICHAMENTO, resposta_ia, PAGINAS, "99")
        self.assertEqual(val["erros_antes"], 3)
        self.assertEqual(val["erros_depois"], 0)
        self.assertEqual(val["resolvidos"], 3)
        self.assertEqual(val["status"], "erros_resolvidos")
        self.assertIn("Todos os 3 erro(s)", val["relatorio"])

    def test_interface_aba_fichamento_oferece_dossie_para_ia_externa(self):
        html = (Path(__file__).resolve().parent.parent / "painel_ia" / "static" / "index.html").read_text(encoding="utf-8")
        self.assertIn("/fichamento/dossie-ia", html)
        self.assertIn("/fichamento/validar-correcao-ia", html)
        self.assertIn("prepararDossieFichamentoIA", html)
        self.assertIn("validarCorrecaoFichamentoIA", html)


if __name__ == "__main__":
    unittest.main()
