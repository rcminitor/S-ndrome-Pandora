"""O Tutor, a conferência de citações e a fila leem os projetos do Overleaf (só leitura)."""
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

RAIZ = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(RAIZ / "painel_ia"), str(RAIZ / "painel_local")]
import checagens_texto  # noqa: E402
import contar_escrita as ce  # noqa: E402
import tese_tools  # noqa: E402
import tutor_evidencias  # noqa: E402
import tutor_prompt  # noqa: E402
from rastreio import Rastreio  # noqa: E402

MAIN = r"""\documentclass{abntex2}
\begin{document}
\begin{resumo}Texto do resumo.\end{resumo}
\chapter{Introdu\c{c}\~ao}
A cistite idiop\'atica (\textit{Felis catus}) \'e
comum \cite[p.~3]{buff2014,stella}. Segundo \citeonline{lima2026}, h\'a 50\% dos casos.\footnote{Nota \textbf{curta}.}

Outro par\'agrafo com $p \leq 0{,}05$ e $\frac{a}{b}$ na Figura~\ref{fig:a} e na \autoref{tab:t} \cite{sumiu}.\\[2pt]
\begin{figure}\caption{Primeira}\end{figure}
\begin{figure}\caption{Bexiga}\label{fig:a}\end{figure}
\begin{table}\caption{Valores}\label{tab:t}\end{table}
\begin{itemize}\item um \item dois\end{itemize}
\chapter{M\'etodo}
\include{cap/metodo}
\end{document}"""
BIB = r"""@article{buff2014, author={Buffington, C. A. Tony and Westropp, Jodi and Chew, Dennis and Bolus, Roger},
  title={From {FUS} to {P}andora Syndrome: where are we}, year=2014}
@article{stella, author = "Judi Stella and Linda Lord and C. A. Tony Buffington", title="Sickness behaviors in cats", year="2011",}
@misc{lima2026, author={Lima, R{\^o}mulo}, title={Um trabalho que não está no acervo}, date={2026-01-02}}
"""


def fonte(codigo, ano, titulo, abnt, procedencia="✔️"):
    return {"codigo": codigo, "ano": ano, "titulo": titulo, "abnt": abnt, "procedencia": procedencia,
            "arquivo": f"{codigo}.md", "status": "", "nucleo": "", "tem_fichamento": True, "pdf_rel": ""}


FONTES = {
    "51": fonte("51", "2014", "From FUS to Pandora syndrome: where are we, how did we get here", "BUFFINGTON, C. A. T. et al. From FUS."),
    "S2": fonte("S2", "2011", "Sickness behaviors in cats", "STELLA, J. L.; LORD, L. K. Sickness.", "⚠️"),
}


class CapitulosDoOverleaf(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.tese = Path(self.tmp.name) / "Tese"
        (self.tese / "Overleaf").mkdir(parents=True)
        with zipfile.ZipFile(self.tese / "Overleaf" / "Qualificação.zip", "w") as z:
            z.writestr("main.tex", MAIN)
            z.writestr("cap/metodo.tex", r"Texto do m\'etodo.")
            z.writestr("refs.bib", BIB)
        (self.tese / "Notas soltas.md").write_text("Ideia com #51.", encoding="utf-8")
        for alvo, valor in (("TESE_DIR", self.tese), ("carregar_fontes", lambda: FONTES)):
            p = mock.patch.object(tese_tools, alvo, valor)
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(self.tmp.cleanup)
        self.intro = tese_tools.ler_capitulo("Qualificação › Introdução")

    def test_modelo_de_dissertacao_real(self):
        """O que só apareceu num projeto de verdade (modelo ABNT, BibTeX), aqui com texto inventado."""
        main = r"""\documentclass{abntex2}
\begin{document}
\pdfbookmark[0]{Sumario}{toc}
\begin{otherlanguage*}{english}Short abstract.\end{otherlanguage*}
\chapter{Um}
\section{A}
\section*{Sem conta}
\section{Medida - \texorpdfstring{$V_c$}{Vc}}\label{sec:b}
A taxa ($\eta$) segue \cite{STELLA}, na Seção~\ref{sec:b} e nas Figuras \ref{fig:x}, \ref{fig:y} e \ref{fig:z}.
\begin{figure}
\begin{minipage}[]{0.45\linewidth}
\subfloat[\label{fig:x}]{\includegraphics{x.png}}
\end{minipage}
\subfloat[\label{fig:y}]{\includegraphics{y.png}}
\caption{Gatos.\label{fig:z}}
\end{figure}
\begin{minipage}{5cm}{\small Texto da caixa.}\end{minipage}
\begin{description}\item[$\hat{y}$] Previsto.\end{description}
\appendix
\chapter{Extra}\label{ap}
Ver \ref{ap} e \ref{naoexiste}.
\end{document}"""
        inicio, um, extra = ce.capitulos_projeto({"main.tex": main, "r.bib": BIB})
        self.assertEqual(inicio["texto"], "Short abstract.")
        self.assertIn("## Medida - V_c\n", um["texto"])
        self.assertIn("A taxa (η) segue (Stella; Lord; Buffington, 2011), na Seção 1.2 e nas Figuras 1a, 1b e 1.", um["texto"])
        self.assertIn("Texto da caixa.", um["texto"])
        self.assertIn("- [fórmula] Previsto.", um["texto"])
        self.assertNotIn("0.45", um["texto"])
        self.assertEqual(um["sem_referencia"], [])
        self.assertEqual(extra["texto"], "Ver [nº] e [nº].")
        # O biblatex diferencia maiúsculas: ali a chave trocada é erro de verdade.
        com_biblatex = main.replace(r"\begin{document}", "\\addbibresource{r.bib}\n\\begin{document}", 1)
        self.assertEqual(ce.capitulos_projeto({"main.tex": com_biblatex, "r.bib": BIB})[1]["sem_referencia"], ["STELLA"])

    def test_lista_capitulos_do_overleaf_e_do_obsidian(self):
        self.assertEqual([c["arquivo"] for c in tese_tools.listar_capitulos()],
                         ["Qualificação › Início e resumo", "Qualificação › Introdução", "Qualificação › Método", "Notas soltas.md"])

    def test_texto_legivel_com_citacao_autor_data(self):
        self.assertEqual(self.intro.split("\n\n")[0],
                         "A cistite idiopática (Felis catus) é comum (Buffington et al., 2014; Stella; Lord; Buffington, 2011, p. 3). "
                         "Segundo Lima (2026), há 50% dos casos. (Nota curta.)")
        self.assertIn("com p ≤ 0,05 e [fórmula] na Figura 2 e na Tabela 1 ([sumiu: sem referência na lista]).", self.intro)
        self.assertNotIn("\\", self.intro)

    def test_tutor_reconhece_as_citacoes_do_paragrafo(self):
        self.assertEqual(set(tutor_evidencias.citacoes(self.intro)), {("Buffington", "2014"), ("Stella", "2011"), ("Lima", "2026")})

    def test_checagem_avisa_citacao_sem_referencia(self):
        achados = checagens_texto.conferir_citacoes_texto(self.intro, FONTES)
        self.assertIn(("sumiu", "fora_do_acervo"), [(a["citacao"], a["situacao"]) for a in achados])

    def test_tutor_recebe_a_explicacao_das_marcas_so_quando_existem(self):
        for texto, tem in ((self.intro, True), ("Os gatos vivem em casa.", False)):
            self.assertEqual("veio do Overleaf" in tutor_prompt.montar_prompt_pre_banca(texto)[0], tem)
            self.assertEqual("veio do Overleaf" in tutor_prompt.montar_prompt_argumento(texto)[0], tem)

    def test_nome_com_caminho_e_recusado(self):
        for nome in ("..\\Tese\\Notas soltas.md", "../Tese/Notas soltas.md", "não existe"):
            with self.assertRaises(FileNotFoundError):
                tese_tools.ler_capitulo(nome)

    def test_auditoria_liga_o_bib_ao_acervo(self):
        r = tese_tools.auditar_tese()
        cap = next(c for c in r["capitulos"] if c["arquivo"].endswith("Introdução"))
        self.assertEqual(cap["codigos_citados"], ["51", "S2"])
        alertas = " | ".join(cap["alertas"])
        self.assertIn("sem entrada no arquivo .bib: sumiu", alertas)
        self.assertIn("Lima (2026) [lima2026]: não achei esta obra", alertas)
        self.assertIn("#S2 (⚠️)", alertas)
        self.assertNotIn("buff2014", alertas)
        self.assertEqual([x["codigo"] for x in r["abnt_prontas"]], ["51"])

    def test_referencia_duvidosa_nunca_e_adivinhada(self):
        cit = {"chave": "k", "autores": ["Buffington"], "ano": "2014", "titulo": "Outro artigo do mesmo ano"}
        achada, alerta = tese_tools.localizar_referencia(cit, FONTES)
        self.assertIsNone(achada)
        self.assertIn("batem com #51, mas o título é outro", alerta)
        achada, alerta = tese_tools.localizar_referencia(cit | {"titulo": "Pandora syndrome: from FUS to where"}, FONTES)
        self.assertEqual(achada["codigo"], "51")
        self.assertIn("título é parecido", alerta)
        duas = FONTES | {"60": fonte("60", "2014", "Mais um", "BUFFINGTON, C. A. T. Mais um.")}
        achada, alerta = tese_tools.localizar_referencia(cit, duas)
        self.assertIsNone(achada)
        self.assertIn("mais de uma obra", alerta)

    def test_mesmo_autor_e_ano_com_titulo_de_outra_obra(self):
        """Kim (2018) da cistite não pode ser confundido com o Kim (2018) da usinagem."""
        gato = fonte("N36", "2018", "Epidemiological study of feline idiopathic cystitis in Seoul", "KIM, Y.; KIM, H. Epidemiological study.")
        usinagem = {"chave": "k", "autores": ["Kim", "others"], "ano": "2018", "titulo": "Smart machining process using machine learning"}
        cistite = usinagem | {"titulo": "Epidemiological study of feline idiopathic cystitis"}
        texto = "A usinagem gasta energia (Kim et al., 2018)."
        fontes = {"N36": gato}

        # Conferência de citações do Tutor
        situacao = lambda obras: checagens_texto.conferir_citacoes_texto(texto, fontes, obras=obras)[0]["situacao"]
        self.assertEqual(situacao([usinagem]), "fora_do_acervo")
        for obras in (None, [], [cistite], [usinagem, cistite], [usinagem | {"titulo": ""}]):
            self.assertEqual(situacao(obras), "no_acervo", obras)

        # Rastreabilidade
        r = Rastreio(None, self.tese, self.tese)
        nota = gato | {"stem": "N36 Kim", "sobrenomes": ["kim"], "ano4": "2018", "status": "leitura concluida"}
        par = r.conferir_texto(texto, [nota], [usinagem])[0]
        self.assertEqual(par["fontes"], [])
        self.assertIn("não é #N36", par["alertas"][0])
        self.assertEqual(r.conferir_texto(texto, [nota], [cistite])[0]["fontes"], ["N36"])
        self.assertEqual(r.conferir_texto(texto, [nota])[0]["fontes"], ["N36"])

        # Nota com título traduzido: a referência ABNT guarda o original
        traduzida = gato | {"titulo": "Estudo epidemiológico em Seul", "abnt": "KIM, Y. Epidemiological study of feline idiopathic cystitis in Seoul. JFMS"}
        self.assertFalse(ce.outra_obra("Kim", "2018", traduzida, [cistite]))
        self.assertTrue(ce.outra_obra("Kim", "2018", traduzida, [usinagem]))

    def test_obras_citadas_por_capitulo(self):
        self.assertEqual({o["chave"] for o in tese_tools.obras_citadas("Qualificação › Introdução")}, {"buff2014", "stella", "lima2026"})
        self.assertEqual(tese_tools.obras_citadas("Qualificação › Método"), [])
        self.assertEqual(tese_tools.obras_citadas("Notas soltas.md"), [])
        self.assertEqual(len(tese_tools.obras_citadas("")), 3)

    def test_zip_novo_substitui_a_leitura_guardada(self):
        with zipfile.ZipFile(self.tese / "Overleaf" / "Qualificação.zip", "w") as z:
            z.writestr("main.tex", MAIN.replace("Outro par", "Mais um texto e outro par"))
        self.assertIn("Mais um texto", tese_tools.ler_capitulo("Qualificação › Introdução"))

    def test_rastreabilidade_confere_os_paragrafos_do_overleaf(self):
        r = Rastreio(None, self.tese, self.tese)
        fontes = [{"codigo": "51", "stem": "51 Buffington", "sobrenomes": ["buffington"], "ano4": "2014",
                   "status": "leitura concluida", "procedencia": "✔️"}]
        uso, secoes = r._uso_no_texto(fontes)
        self.assertEqual(uso, {"51": ["Notas soltas", "Qualificação › Introdução"]})
        self.assertTrue(any("LIMA" in a.upper() for p in secoes["Qualificação › Introdução"] for a in p["alertas"]))

    def test_modo_de_contagem_nao_muda_com_a_leitura(self):
        self.assertEqual(ce.palavras_latex(r"Valor $p<0{,}05$ na Figura~\ref{x} \cite{y}."), 3)

    def test_zip_ilegivel_nao_derruba_os_outros(self):
        (self.tese / "Overleaf" / "Artigo 3.zip").write_bytes(b"PK incompleto")
        self.assertEqual(len(tese_tools.listar_capitulos()), 4)

    def test_artigo_sem_capitulos_divide_por_secao(self):
        caps = ce.capitulos_projeto({"m.tex": r"\documentclass{article}\begin{document}\section{A}um\section{A}dois\end{document}"})
        self.assertEqual([(c["titulo"], c["texto"]) for c in caps], [("A", "um"), ("A (2)", "dois")])


if __name__ == "__main__":
    unittest.main()
