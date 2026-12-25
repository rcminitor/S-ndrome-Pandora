"""Tela Hoje do Painel e histórico de palavras do painel local."""
import json
import re
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "painel_local"))

from progresso import Progresso  # noqa: E402


class _Vazio:
    def carregar(self):
        return {}


class _SemRevisao:
    def carregar(self):
        return []


class TelaHoje(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.html = (RAIZ / "index.html").read_text(encoding="utf-8")
        cls.js = (RAIZ / "painel.js").read_text(encoding="utf-8")

    def test_hoje_abre_no_topo_do_painel(self):
        self.assertRegex(self.html, r'id="tab-painel"[^>]*>\s*<section[^>]*id="pnHoje"')
        self.assertIn("['hoje', initHoje]", self.js)
        self.assertIn("['hoje', renderHoje]", self.js)

    def test_rotina_tem_6_horas_de_escrita_e_3_de_leitura(self):
        bloco = self.js[self.js.index("const ROTINA_DIA"):self.js.index("const META_FOCO")]
        minutos = {"escrita": 0, "leitura": 0, "gatos": 0}
        for ini, fim, tipo in re.findall(r"\['(\d\d:\d\d)', '(\d\d:\d\d)', '(\w+)'", bloco):
            h1, m1 = map(int, ini.split(":"))
            h2, m2 = map(int, fim.split(":"))
            minutos[tipo] += (h2 * 60 + m2) - (h1 * 60 + m1)
        self.assertEqual(minutos, {"escrita": 360, "leitura": 180, "gatos": 150})

    def test_copia_leva_cronograma_e_tempo_de_foco(self):
        copia = self.js[self.js.index("function montarCopia"):self.js.index("const DATA_ISO")]
        for parte in ("metas", "registros: manuais", "cronograma", "foco: lerObjeto(FOCO_KEY)"):
            self.assertIn(parte, copia)
        self.assertIn("JSON.stringify(montarCopia()", self.js)
        self.assertIn("aplicarCopia(JSON.parse(", self.js)

    def test_prazo_da_qualificacao_e_o_mesmo_em_todo_lugar(self):
        for arq in ("ferramentas_guia.js", "painel_ia/tutor_ferramentas.py", "painel_ia/tutor_prompt.py"):
            texto = (RAIZ / arq).read_text(encoding="utf-8")
            self.assertIn("31/03/2027", texto, arq)
            self.assertNotIn("31/05/2027", texto, arq)

    def test_pomodoro_usa_a_data_local(self):
        self.assertIn("'pandora.pomo.' + diaLocal()", self.js)
        self.assertNotIn("'pandora.pomo.' + new Date().toISOString()", self.js)


class HistoricoDePalavras(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.bib, self.tese = base / "Leitura", base / "Tese"
        self.bib.mkdir()
        self.tese.mkdir()
        (self.tese / "Introdução.md").write_text("---\ntags: [x]\n---\nUm texto com seis palavras aqui.\n", encoding="utf-8")
        self.prog = Progresso(self.bib, self.tese, None, _Vazio(), _SemRevisao(), base, {})

    def tearDown(self):
        self.tmp.cleanup()

    def test_arquivo_zerado_vai_para_o_lado_e_o_historico_recomeca(self):
        arq = self.bib / "progresso_escrita.json"
        arq.write_bytes(b"\x00" * 64)
        self.assertEqual(self.prog.semanas(), [])          # antes: JSONDecodeError e erro 500 na rota
        guardados = list(self.bib.glob("progresso_escrita.json.ilegivel-*"))
        self.assertEqual(len(guardados), 1)
        self.assertEqual(guardados[0].read_bytes(), b"\x00" * 64)

    def test_fotografar_grava_json_valido_sem_sobra_temporaria(self):
        atual = self.prog.fotografar()
        self.assertEqual(atual, {"Introdução": 6})
        hist = json.loads((self.bib / "progresso_escrita.json").read_text(encoding="utf-8"))
        self.assertEqual(hist[date.today().isoformat()], {"Introdução": 6})
        self.assertEqual(list(self.bib.glob("*.tmp")), [])


if __name__ == "__main__":
    unittest.main()
