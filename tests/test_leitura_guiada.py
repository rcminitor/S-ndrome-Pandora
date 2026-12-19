"""Testes do guia de leitura (dentro do Estudo), exportador leitura_guiada.py e proteção de direitos autorais."""
from __future__ import annotations

import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "painel_local"))

from leitura_guiada import ErroLeituraGuiada, analisar_guia  # noqa: E402


def ler_dados_leitura() -> tuple[str, dict]:
    caminho = RAIZ / "dados_leitura.js"
    bruto = caminho.read_text(encoding="utf-8-sig")
    prefixo = "window.DADOS_LEITURA ="
    inicio = bruto.index(prefixo) + len(prefixo)
    dados = json.loads(bruto[inicio:].strip().removesuffix(";"))
    return bruto, dados


class LeituraGuiadaTeste(unittest.TestCase):
    def test_dados_leitura_nao_contem_trechos_de_paragrafos(self):
        """Direitos autorais: dados_leitura.js nunca pode levar texto dos parágrafos."""
        bruto, dados = ler_dados_leitura()

        # 1. Nenhuma citação com aspas tipográficas com 10+ palavras na seção de PDFs
        pdfs_json = json.dumps(dados.get("pdfs", []), ensure_ascii=False)
        for trecho in re.findall(r"\u201c([^\u201d]+)\u201d", pdfs_json):
            palavras = re.findall(r"\b\w+\b", trecho)
            self.assertLess(
                len(palavras),
                10,
                f"Trecho protegido encontrado nos PDFs de dados_leitura.js: {trecho[:80]!r}",
            )

        # 2. Nenhum início truncado de parágrafo (“...…”) em todo o arquivo publicado
        trechos_truncados = re.findall(r"\u201c[^\u201d]*\u2026\u201d", bruto)
        self.assertEqual(
            trechos_truncados,
            [],
            f"Trechos de parágrafo encontrados em dados_leitura.js: {trechos_truncados[:3]}",
        )

        # 3. Cada parágrafo só pode expor metadados de localização e marcações
        chaves_permitidas = {"indice", "pdf", "impressa", "temas", "resultado_numerico"}
        for pdf in dados.get("pdfs", []):
            for par in pdf.get("paragrafos", []):
                extras = set(par.keys()) - chaves_permitidas
                self.assertEqual(
                    extras,
                    set(),
                    f"Campos proibidos em parágrafo de {pdf.get('chave')}: {sorted(extras)}",
                )

    def test_por_destino_liga_cada_linha_a_uma_ficha(self):
        """Seção 3 (qualificação e artigos): toda linha aponta para uma ficha publicada, sem trecho de texto."""
        _, dados = ler_dados_leitura()
        destinos = [b["destino"] for b in dados.get("por_destino", [])]
        self.assertEqual(destinos, ["Q", "A1", "A2", "A3"])
        chaves = {p["chave"] for p in dados["pdfs"]}
        for bloco in dados["por_destino"]:
            self.assertTrue(bloco["itens"], bloco["destino"])
            for item in bloco["itens"]:
                self.assertIn(item["chave"], chaves, item["codigo"])
                self.assertNotIn("\u201c", json.dumps(item, ensure_ascii=False))
        self.assertTrue(dados["resumo"]["grupos"])

    def test_estrutura_dados_leitura(self):
        bruto, dados = ler_dados_leitura()
        self.assertTrue(bruto.startswith("// Gerado pelo Painel de Estudo (painel_local/leitura_guiada.py)"))
        self.assertTrue(dados.get("atualizado"))
        self.assertEqual(len(dados.get("temas", [])), 12)
        self.assertEqual(len(dados.get("destinos", [])), 4)

        pdfs = dados.get("pdfs", [])
        # 147 desde 18/12/2026: 3 PDFs de A_classificar (grupo D) apagados a pedido do Romulo.
        self.assertGreaterEqual(len(pdfs), 147)
        grupos = {g: [p for p in pdfs if p["grupo"] == g] for g in ("A", "B", "C", "D")}
        self.assertGreaterEqual(len(grupos["A"]), 24)
        self.assertEqual(
            sorted(p["ordem"] for p in grupos["A"]),
            list(range(1, len(grupos["A"]) + 1)),
        )
        self.assertTrue(all(p["arquivo"].startswith("PDF/") for p in pdfs))
        self.assertGreater(len(dados.get("referencias_faltantes", [])), 0)
        self.assertGreater(len(dados.get("lacunas", [])), 0)

    def test_exportador_falha_com_nota_ausente_ou_formato_alterado(self):
        with tempfile.TemporaryDirectory() as tmp:
            cofre_vazio = Path(tmp)
            with self.assertRaises(ErroLeituraGuiada):
                analisar_guia(cofre_vazio)

            nota = cofre_vazio / "Notas" / "Guia de leitura — qualificação e artigos.md"
            nota.parent.mkdir(parents=True, exist_ok=True)
            nota.write_text("# Guia sem seções esperadas\n", encoding="utf-8")
            with self.assertRaises(ErroLeituraGuiada):
                analisar_guia(cofre_vazio)

    def test_guia_de_leitura_dentro_do_estudo(self):
        """Pedido do Romulo (18/12/2026): a leitura fica dentro do Estudo, não numa aba separada."""
        html = (RAIZ / "index.html").read_text(encoding="utf-8")
        self.assertNotIn('data-tab="tab-leitura"', html)
        self.assertNotIn('id="tab-leitura"', html)
        self.assertIn('src="dados_leitura.js?v=', html)
        self.assertIn('src="leitura.js', html)
        estudo = html[html.index('id="tab-agentes"'):html.index('id="tab-estadoarte"')]
        self.assertIn('id="leituraConteudo"', estudo)
        self.assertIn('data-estudo-ver="guia"', estudo)

        # Não recriar abas removidas
        self.assertNotIn('data-tab="tab-guia"', html)
        self.assertNotIn('data-tab="tab-roteiro"', html)
        self.assertNotIn('data-tab="tab-nucleos"', html)


if __name__ == "__main__":
    unittest.main()
