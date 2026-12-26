"""Tela Hoje do Painel e histórico de palavras do painel local."""
import json
import os
import re
import sys
import tempfile
import time
import unittest
import zipfile
from datetime import date
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "painel_local"))

import contar_escrita as ce  # noqa: E402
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
            self.assertIn("31/05/2027", texto, arq)
            self.assertNotIn("31/03/2027", texto, arq)

    def test_etapas_da_qualificacao_seguem_em_ordem_ate_31_de_maio(self):
        etapas = dict((i, (ini, fim)) for i, ini, fim in re.findall(
            r"etapa\('(crono-[\w-]+)',.*?'(\d{4}-\d\d-\d\d)', '(\d{4}-\d\d-\d\d)'", self.js))
        ordem = ["crono-q0", "crono-q1", "crono-q2", "crono-q3a", "crono-q3", "crono-q4", "crono-q5", "crono-q6", "crono-q7", "crono-6"]
        for antes, depois in zip(ordem, ordem[1:]):
            self.assertLessEqual(*etapas[antes])
            self.assertLess(etapas[antes][1], etapas[depois][0], f"{antes} invade {depois}")
        self.assertEqual(etapas["crono-6"][1], "2027-05-31")
        self.assertGreater(etapas["crono-q8"][0], "2027-05-31")
        self.assertRegex(self.js, r"artigo: \{[^}]*prazo: '2027-05-31'")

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
        self.overleaf = self.tese / "Overleaf"
        self.overleaf.mkdir()
        self.zipar("Artigo_3.zip", {"main.tex": r"\documentclass{article}\begin{document}Quatro palavras contadas aqui.\end{document}"})
        self.prog = Progresso(self.bib, self.tese, None, _Vazio(), _SemRevisao(), base, {})

    def tearDown(self):
        self.tmp.cleanup()

    def zipar(self, nome, arquivos, mtime=None):
        with zipfile.ZipFile(self.overleaf / nome, "w") as z:
            for k, v in arquivos.items():
                z.writestr(k, v)
        if mtime:
            os.utime(self.overleaf / nome, (mtime, mtime))

    def test_arquivo_zerado_vai_para_o_lado_e_o_historico_recomeca(self):
        arq = self.bib / "progresso_escrita.json"
        arq.write_bytes(b"\x00" * 64)
        self.assertEqual(self.prog.semanas(), [])          # antes: JSONDecodeError e erro 500 na rota
        guardados = list(self.bib.glob("progresso_escrita.json.ilegivel-*"))
        self.assertEqual(len(guardados), 1)
        self.assertEqual(guardados[0].read_bytes(), b"\x00" * 64)

    def test_fotografar_grava_json_valido_sem_sobra_temporaria(self):
        atual = self.prog.fotografar()
        self.assertEqual(atual, {"Artigo 3": 4})
        hist = json.loads((self.bib / "progresso_escrita.json").read_text(encoding="utf-8"))
        self.assertEqual(hist[date.today().isoformat()], {"Artigo 3": 4})
        self.assertEqual(list(self.bib.glob("*.tmp")), [])

    def test_overleaf_e_oficial_e_o_resto_e_rascunho(self):
        with zipfile.ZipFile(self.tese / "Notas.docx", "w") as z:
            z.writestr("word/document.xml", '<w:p><w:r><w:t>Uma pala</w:t></w:r><w:r><w:t xml:space="preserve">vra só</w:t></w:r></w:p><w:p><w:t>fim</w:t></w:p>')
        e = self.prog.escrita()
        self.assertEqual(e["palavras"], 4)
        self.assertEqual(e["rascunho"], {"obsidian": 6, "word": 4})

    def test_copia_nova_do_mesmo_projeto_substitui_a_antiga(self):
        self.zipar("Artigo_3 (1).zip", {"main.tex": r"\documentclass{article}\begin{document}Agora são cinco palavras aqui.\end{document}"}, time.time() + 60)
        self.assertEqual(self.prog.fotografar(), {"Artigo 3": 5})

    def test_zip_incompleto_mantem_o_ultimo_numero_e_avisa(self):
        self.prog.fotografar()
        (self.overleaf / "Artigo_3.zip").write_bytes(b"PK incompleto")
        e = self.prog.escrita()
        self.assertEqual(e["palavras"], 4)
        self.assertIn("ilegível", e["projetos"][0]["aviso"])

    def test_qualificacao_e_artigos_contam_para_a_qualificacao(self):
        self.assertEqual([Progresso._tipo(n) for n in ("Artigo 3", "Qualificação", "Tese")], ["artigo", "artigo", "tese"])


class PalavrasLatex(unittest.TestCase):
    def test_conta_so_o_texto_corrido(self):
        tex = r"""\section{Gatos com FIC} % comentário fora
O estresse \textbf{altera} a rotina \cite[p.~3]{buff2014}, com 50\% dos casos.
\begin{equation} a = b + c \end{equation} Valor $x_1 = 2$ aqui.
\begin{figure}[h]\includegraphics[width=3cm]{fig/a.png}\caption{Bexiga vazia}\label{fig:a}\end{figure}
\begin{tabular}{ll} a & b \\ \end{tabular} \href{http://x.y}{Fonte} e bem-estar."""
        # Gatos com FIC | O estresse altera a rotina com 50 dos casos | Valor aqui | Bexiga vazia | Fonte e bem-estar
        self.assertEqual(ce.palavras_latex(tex), 3 + 9 + 2 + 2 + 3)

    def test_acento_no_estilo_antigo_nao_parte_a_palavra(self):
        self.assertEqual(ce.palavras_latex(r"Miss\~ao, cora\c{c}\~ao e c\'{e}rebro"), 4)

    def test_segue_inclusoes_e_ignora_capitulo_desligado(self):
        n, faltam = ce.palavras_projeto({
            "main.tex": "\\documentclass{abntex2}\n\\title{Fora}\n\\begin{document}\n\\input{cap/intro}\n%\\include{cap/velho}\n\\include{cap/some}\n\\end{document}",
            "cap/intro.tex": "Três palavras aqui. \\input{cap/intro}",
            "cap/velho.tex": "Não deve contar nada disso.",
            "exemplo.tex": "\\documentclass{article}\\begin{document}" + "palavra " * 50 + "\\end{document}",
        })
        self.assertEqual((n, faltam), (3, ["cap/some.tex"]))


if __name__ == "__main__":
    unittest.main()
