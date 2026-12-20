"""Integração não cria sessões de IA, datas de leitura ou marcações humanas."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "painel_local"))
from cofre import Cofre
from registro import Registro


class Integracao(unittest.TestCase):
    def test_integra_apenas_concluidos_preserva_humano_e_alias(self):
        with tempfile.TemporaryDirectory() as tmp:
            raiz = Path(tmp)
            (raiz / "Fontes").mkdir()
            (raiz / "Fichamentos").mkdir()
            for codigo, status in [("51", "fichamento concluido"), ("2", "fichamento parcial"), ("3", "fichamento concluído (pp. 1–20 lidas)")]:
                pdf = "tony-buffington-et-al-2014-from-fus-to-pandora-syndrome" if codigo == "51" else codigo
                (raiz / "Fontes" / (codigo + ".md")).write_text(
                    f'---\ncodigo: "{codigo}"\ntitulo: Fonte {codigo}\nstatus: {status}\n---\n**PDF:** [[PDF/{pdf}.pdf]]', encoding="utf-8")
                (raiz / "Fichamentos" / (codigo + " — Fichamento — Teste.md")).write_text(
                    f'---\ncodigo: "{codigo}"\n---\nFichamento existente', encoding="utf-8")
            registro = {"copia": {"titulo": "01_Buffington_2014_FUS_to_Pandora_copia_EuropePMC", "ia": [],
                                   "humano": {"data": "2026-09-27T23:28", "estado": "parte", "paginas_lidas": "1–3", "nota": "privada"}}}
            arquivo = raiz / "registro_leituras.json"
            arquivo.write_text(json.dumps(registro), encoding="utf-8")
            antes = arquivo.read_bytes()
            reg = Registro(raiz, raiz, publicar=False, cofre=Cofre(raiz, raiz))
            with patch("acervo_ativo.codigos_ativos", return_value={"51", "2", "3"}):
                dados = reg.dados_publicos()
            self.assertEqual(len(dados), 2)
            self.assertEqual(dados[0]["codigo"], "51")
            self.assertEqual(dados[0]["eu_li_estado"], "parte")
            self.assertEqual(dados[0]["eu_li"], "2026-09-27T23:28")
            self.assertNotIn("nota", dados[0])
            nova = dados[1]
            self.assertTrue(nova["fichamento_confirmado"])
            for campo in ("ia_fim", "ia_inicio", "eu_li", "ia_status"):
                self.assertEqual(nova[campo], "")
            # Nota sem data_do_fichamento: usa a data do arquivo e diz que é do arquivo.
            self.assertRegex(nova["fichamento_data"], r"^\d{4}-\d{2}-\d{2}$")
            self.assertEqual(nova["fichamento_data_origem"], "arquivo")
            for campo in ("ia_vezes", "relevantes", "citadas", "baixadas"):
                self.assertIsNone(nova[campo])
            self.assertEqual(arquivo.read_bytes(), antes)


if __name__ == "__main__":
    unittest.main()
