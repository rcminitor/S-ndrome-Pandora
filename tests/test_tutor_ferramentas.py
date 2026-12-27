# -*- coding: utf-8 -*-
"""Testes do catálogo de ferramentas de apoio, modo 'ferramentas' do Tutor e integração na interface."""
import re
import sys
import tempfile
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "painel_ia"))
import tutor_ferramentas as tf  # noqa: E402
import tutor_prompt as tp  # noqa: E402
import tutor_sessoes as ts  # noqa: E402


class TestTutorFerramentas(unittest.TestCase):
    def test_catalogo_tem_etapas_e_infograficos_existentes(self):
        cat = tf.listar_catalogo()
        self.assertGreaterEqual(len(cat["etapas"]), 9)
        self.assertGreaterEqual(len(cat["ferramentas"]), 15)
        for f in cat["ferramentas"]:
            self.assertTrue(f["como_usar"], f"Sem passos em {f['id']}")
            self.assertTrue(f["quando_usar"], f"Sem 'quando_usar' em {f['id']}")
            if f["infografico"]:  # Paperpal e Claude não têm infográfico no projeto
                self.assertTrue((RAIZ / f["infografico"]).is_file(), f"Infográfico ausente: {f['infografico']}")

    def test_busca_relevante_por_etapa_e_ferramenta(self):
        res_mendeley = tf.buscar_ferramentas_relevantes("Como usar Mendeley com Word e BibTeX no Overleaf?")
        ids_m = [f["id"] for f in res_mendeley]
        self.assertIn("mendeley", ids_m)
        self.assertIn("overleaf", ids_m)

        res_prisma = tf.buscar_ferramentas_relevantes("triagem revisao sistematica PRISMA Rayyan PubMed")
        ids_p = [f["id"] for f in res_prisma]
        self.assertIn("rayyan", ids_p)

        res_a3 = tf.buscar_ferramentas_relevantes("Artigo 3 segmentacao ultrassom PyTorch GPU GitHub")
        ids_a3 = [f["id"] for f in res_a3]
        self.assertIn("python_stack", ids_a3)

        res_vazio = tf.buscar_ferramentas_relevantes("")
        self.assertEqual(len(res_vazio), 4)

    def test_cada_parte_da_tese_tem_ferramenta_no_catalogo(self):
        ids = {f["id"] for f in tf.FERRAMENTAS}
        for p in tf.listar_catalogo()["partes"]:
            self.assertTrue(set(p["ferramentas"]) <= ids, p["parte"])
            res = tf.buscar_ferramentas_relevantes(f"Qual ferramenta uso na {p['termos'][0]}?")
            self.assertTrue(set(p["ferramentas"]) <= {f["id"] for f in res}, p["parte"])
        ctx = tf.formatar_contexto_ferramentas(tf.buscar_ferramentas_relevantes("Paperpal"))
        self.assertIn("Ferramenta por parte da tese", ctx)
        self.assertIn("Custo: Tem plano grátis", ctx)
        self.assertLessEqual(len(ctx), 4500)

    def test_o_que_usar_em_cada_parte_destaca_a_ferramenta_dela(self):
        primeira = {
            "no resumo": "paperpal", "no abstract": "paperpal", "na introdução": "perplexity",
            "na metodologia": "elicit", "nas referências": "zotero", "na referência": "zotero",
            "nos resultados": "claude", "no resultado": "claude", "na discussão": "claude",
        }
        for parte, fid in primeira.items():
            for pergunta in (f"o que usar {parte}?", f"o que eu uso {parte}?", f"qual devo usar {parte}?"):
                self.assertEqual(tf.buscar_ferramentas_relevantes(pergunta)[0]["id"], fid, pergunta)
        for pergunta in ("o que usar na fundamentação teórica?", "o que usar no referencial?"):
            ids = {f["id"] for f in tf.buscar_ferramentas_relevantes(pergunta)[:2]}
            self.assertEqual(ids, {"litmaps", "notebooklm"}, pergunta)

    def test_parte_da_pergunta_vale_mais_que_o_capitulo_aberto(self):
        for capitulo in ("1-introducao.md", "Metodologia.md", "Fundamentação teórica.md", ""):
            consulta = tf.consulta_do_tutor(capitulo, "o que usar no resumo?")
            self.assertEqual(tf.buscar_ferramentas_relevantes(consulta)[0]["id"], "paperpal", capitulo)
            consulta = tf.consulta_do_tutor(capitulo, "no resumo uso o quê?")
            self.assertEqual(tf.buscar_ferramentas_relevantes(consulta)[0]["id"], "paperpal", capitulo)
        sem_parte = tf.consulta_do_tutor("Metodologia.md", "o que usar aqui?")
        self.assertEqual(tf.buscar_ferramentas_relevantes(sem_parte)[0]["id"], "elicit")

    def test_outras_perguntas_nao_viram_pergunta_sobre_a_parte(self):
        for pergunta in ("Como usar o Mendeley na introdução?", "o que usar para o resumo de um artigo?"):
            ids = [f["id"] for f in tf.buscar_ferramentas_relevantes(pergunta)]
            self.assertNotIn("paperpal", ids[:1], pergunta)
            self.assertNotEqual(ids[0], "perplexity", pergunta)

    def test_scite_e_biorender_fora_do_tutor(self):
        for arq in ("ferramentas_guia.js", "painel_ia/tutor_ferramentas.py", "painel_ia/tutor_guia.py",
                    "painel_ia/static/index.html", "painel_ia/static/verificar.js"):
            self.assertNotRegex((RAIZ / arq).read_text(encoding="utf-8"), r"(?i)\b(scite|biorender)\b", arq)

    def test_guia_do_site_tem_as_mesmas_partes_do_tutor(self):
        guia = (RAIZ / "ferramentas_guia.js").read_text(encoding="utf-8")
        for p in tf.PARTES_TESE:
            self.assertIn(p["rotulo"], guia)
            self.assertIn(p["funcao"], guia)

    def test_guia_mostra_os_cartoes_na_ordem_das_etapas(self):
        guia = (RAIZ / "ferramentas_guia.js").read_text(encoding="utf-8")
        fluxo, resto = guia.split("const FERRAMENTAS = [")
        ordem = re.findall(r"num: (\d+), id: '(\w+)'", fluxo)
        passo = {etapa: int(num) for num, etapa in ordem}
        cartoes = [passo[e] for e in re.findall(r"^      etapa: '(\w+)'", resto, re.M)]
        self.assertEqual(cartoes, sorted(cartoes))
        self.assertEqual(set(cartoes), set(passo.values()))

    def test_prompt_modo_ferramentas_e_protecao_autoria(self):
        ferr = tf.buscar_ferramentas_relevantes("Mendeley e Overleaf")
        ctx = tf.formatar_contexto_ferramentas(ferr)
        sistema, usuario, avisos = tp.montar_prompt_pre_banca(
            "Como organizar minhas referências no Mendeley e exportar para o Overleaf?",
            modo="ferramentas",
            contexto_ferramentas=ctx,
        )
        self.assertEqual(avisos, [])
        self.assertIn("Guia de Ferramentas de Apoio", usuario)
        self.assertIn("1. **Ferramentas recomendadas para este momento**", usuario)
        self.assertIn("3. **Como usar na prática (passo a passo)**", usuario)
        self.assertIn("Fichas das ferramentas de apoio do projeto Pandora", usuario)
        self.assertIn("Mendeley", usuario)
        self.assertIn("NÃO escreve", sistema)
        self.assertLessEqual(tp.estimar_tokens(sistema) + tp.estimar_tokens(usuario), tp.TOKENS_MAX_PROMPT)

        # Mesmo no modo ferramentas, pedido de escrita da tese continua bloqueado
        _, _, avisos_bloq = tp.montar_prompt_pre_banca(
            "Escreva a introdução para mim usando o Overleaf",
            modo="ferramentas",
            contexto_ferramentas=ctx,
        )
        self.assertTrue(tp.pede_escrita(avisos_bloq))

    def test_sessoes_aceitam_modo_ferramentas(self):
        self.assertIn("ferramentas", ts.MODOS_VALIDOS)
        db = Path(tempfile.mkdtemp()) / "sessoes.db"
        s = ts.criar_sessao(db, capitulo="Metodologia", titulo="Uso do Mendeley", modo="ferramentas")
        self.assertEqual(s["modo"], "ferramentas")
        ts.registrar_turno(db, s["id"], "ferramentas", "Como usar o Mendeley?", "", "Passo 1...", "qwen3:14b")
        carregada = ts.obter_sessao(db, s["id"])
        self.assertEqual(carregada["turnos"][0]["modo"], "ferramentas")

    def test_interface_painel_e_tutor_ligados_ao_guia_de_ferramentas(self):
        html = (RAIZ / "index.html").read_text(encoding="utf-8")
        estudo = (RAIZ / "estudo_agentes.js").read_text(encoding="utf-8")
        guia = (RAIZ / "ferramentas_guia.js").read_text(encoding="utf-8")
        tutor_html = (RAIZ / "painel_ia" / "static" / "index.html").read_text(encoding="utf-8")

        self.assertIn('data-estudo-ver="ferramentas"', html)
        self.assertIn('id="estudoFerramentas"', html)
        self.assertIn('id="ferramentasConteudo"', html)
        self.assertIn('src="ferramentas_guia.js', html)
        self.assertIn("window.pandoraAbrirFerramentas", estudo)
        self.assertIn("?modo=ferramentas&pergunta=", guia)
        self.assertIn('<option value="ferramentas">', tutor_html)
        self.assertIn("aplicarParametrosUrl", tutor_html)


if __name__ == "__main__":
    unittest.main()
