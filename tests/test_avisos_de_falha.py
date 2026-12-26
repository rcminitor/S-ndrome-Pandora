"""Falha não passa calada: tarefa de fundo que quebra aparece no painel, resposta cortada não parece completa.
Nada abre porta, chama o Ollama nem toca no cofre."""
import ast
import contextlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import pytest

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "painel_local"))
sys.path.insert(0, str(RAIZ / "painel_ia"))
import falhas  # noqa: E402
from cofre import Cofre  # noqa: E402
from registro import Registro  # noqa: E402


def node(codigo: str) -> None:
    r = subprocess.run(["node", "-e", "const assert = require('node:assert/strict');\n" + codigo],
                       capture_output=True, text=True, encoding="utf-8")
    if r.returncode:
        raise AssertionError(r.stderr)


def funcao_js(arquivo: str, inicio: str, fim: str) -> str:
    texto = (RAIZ / arquivo).read_text(encoding="utf-8")
    i = texto.index(inicio)
    return texto[i:texto.index(fim, i)]


class TarefasDeFundo(unittest.TestCase):
    def setUp(self):
        falhas.FALHAS.clear()
        self.addCleanup(falhas.FALHAS.clear)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.pasta = Path(tmp.name)

    def test_falha_fica_anotada_ate_a_tarefa_dar_certo(self):
        with falhas.vigiar("Backup do cofre"):
            raise OSError("disco cheio")
        f, = falhas.listar()
        self.assertEqual((f["tarefa"], f["erro"]), ("Backup do cofre", "OSError: disco cheio"))
        self.assertTrue(f["quando"])
        with falhas.vigiar("Backup do cofre"):
            pass
        self.assertEqual(falhas.listar(), [])

    def test_fila_quebrada_avisa_e_nao_impede_a_matriz(self):
        arvore = ast.parse((RAIZ / "painel_local/servidor.py").read_text(encoding="utf-8"))
        corpo = [n for n in arvore.body if isinstance(n, ast.FunctionDef) and n.name == "atualizar_fila"]
        fio = Mock()
        ns = dict(threading=fio, vigiar=falhas.vigiar, FILA=Mock(), RAST=Mock())
        ns["FILA"].escrever_obsidian.side_effect = ValueError("nota quebrada")
        exec(compile(ast.Module(body=corpo, type_ignores=[]), "servidor_isolado", "exec"), ns)
        ns["atualizar_fila"]()
        fio.Thread.call_args.kwargs["target"]()
        ns["RAST"].escrever_obsidian.assert_called_once()
        self.assertEqual([f["tarefa"] for f in falhas.listar()], ["Fila de leitura"])

    def test_nota_ilegivel_e_avisada_e_relida_depois(self):
        (self.pasta / "Fontes").mkdir()
        nota = "---\ncodigo: \"{0}\"\ntitulo: \"T\"\n---\n"
        (self.pasta / "Fontes/1 — boa.md").write_text(nota.format(1), encoding="utf-8")
        ruim = self.pasta / "Fontes/2 — ruim.md"
        ruim.write_bytes(b"---\ncodigo: \xff\xfe\n---\n")
        cofre = Cofre(self.pasta, self.pasta / "Leitura")
        self.assertEqual([n["codigo"] for n in cofre.todas()], ["1"])
        self.assertIn("2 — ruim.md", falhas.listar()[0]["erro"])
        ruim.write_text(nota.format(2), encoding="utf-8")
        self.assertEqual(len(cofre.todas()), 2)
        self.assertEqual(falhas.listar(), [])

    def test_arquivo_do_site_que_falha_e_avisado_e_os_outros_saem(self):
        reg = Registro(self.pasta, self.pasta, publicar=False)
        reg.sincronizar_inventario_site = Mock()
        outro = Mock()
        reg.extras = [("dados_revisao.js", Mock(side_effect=OSError("em uso"))), ("dados_progresso.js", outro)]
        reg.escrever_site()
        outro.assert_called_once()
        self.assertEqual([f["tarefa"] for f in falhas.listar()], ["Arquivo do site dados_revisao.js"])

    def conferir_ilegivel(self, nome, abrir, vazio, tarefa):
        (self.pasta / nome).write_bytes(b"\x00" * 8)
        self.assertEqual(abrir().carregar(), vazio)
        self.assertEqual((self.pasta / nome).with_suffix(".json.bak").read_bytes(), b"\x00" * 8)
        self.assertEqual([f["tarefa"] for f in falhas.listar()], [tarefa])

    def test_marcacoes_ilegiveis_avisam_e_guardam_copia(self):
        self.conferir_ilegivel("registro_leituras.json", lambda: Registro(self.pasta, self.pasta, publicar=False), {},
                               "Registro de leituras")

    def test_cartoes_ilegiveis_avisam_e_guardam_copia(self):
        pytest.importorskip("pydantic", reason="revisao.py precisa de pydantic (ausente no CI)")
        from revisao import Revisao
        self.conferir_ilegivel("revisao_cartoes.json", lambda: Revisao(self.pasta, None, self.pasta), [], "Cartões de revisão")

    def test_pagina_do_painel_mostra_as_falhas_e_o_que_ninguem_tratou(self):
        html = (RAIZ / "painel_local/index.html").read_text(encoding="utf-8")
        self.assertIn("estado.falhas", html)
        self.assertIn("rs.ultimo_erro", html)
        node("const fetch = async () => { throw new TypeError('Failed to fetch'); };\n"
             + funcao_js("painel_local/index.html", "const api = async", "// Nenhuma falha passa calada")
             + "api('/x').then(() => process.exit(1), (e) => assert.match(e.message, /o painel não respondeu/));")
        node("const el = {}; const $ = (s) => (el[s] = el[s] || {hidden: true}); let ouvinte;\n"
             "const window = {addEventListener: (n, f) => { assert.equal(n, 'unhandledrejection'); ouvinte = f; }};\n"
             + funcao_js("painel_local/index.html", "function avisarFalha", "let estado = {}, aba")
             + "ouvinte({reason: new Error('caiu')}); assert.equal(el['#falha'].hidden, false);"
               "assert.match(el['#falhaTxt'].textContent, /caiu/); el['#falhaFechar'].onclick(); assert.equal(el['#falha'].hidden, true);")


class RespostaDoOllama:
    def __init__(self, *objetos):
        self.linhas = [json.dumps(o) for o in objetos]

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def raise_for_status(self):
        pass

    def iter_lines(self, **_):
        return iter(self.linhas)


class PainelIA(unittest.TestCase):
    PARTE = {"message": {"content": "Começo da análise"}}
    FIM = {"message": {"content": "."}, "done": True, "done_reason": "stop"}

    def setUp(self):
        pytest.importorskip("requests", reason="api.py precisa de requests (ausente no CI)")
        import api
        self.api = api
        self.uso = Mock()
        for alvo, nome, valor in ((api, "detectar_modelos_ollama", lambda: {"ollama_online": True, "llm_modelo": "m"}),
                                  (api, "reservar", lambda *a, **k: contextlib.nullcontext()),
                                  (api.tutor_prompt, "registrar_uso", self.uso)):
            p = patch.object(alvo, nome, valor)
            p.start()
            self.addCleanup(p.stop)

    def eventos(self, resposta_http, *objetos):
        async def ler():
            return "".join([p if isinstance(p, str) else p.decode() async for p in resposta_http().body_iterator])
        import asyncio
        with patch.object(self.api.requests, "post", return_value=RespostaDoOllama(*objetos)):
            texto = asyncio.run(ler())
        return [linha[7:] for linha in texto.splitlines() if linha.startswith("event: ")], texto

    def estudo(self):
        t = self.api.TrechoItem(arquivo="a.pdf", pagina=1, texto="texto", categoria="PDF")
        return self.api.estudar_stream(self.api.EstudarReq(pergunta="p", trechos=[t]))

    def tutor(self):
        prep = dict(sessao_id=1, modo="ferramentas", capitulo="", rascunho="r", resposta_aluno="", avisos=[],
                    diff_resumo="", evidencias_usadas=[], prompt_sistema="s", prompt_usuario="u")
        with patch.object(self.api, "_preparar_chamada_tutor", return_value=prep):
            return self.api.api_pre_banca_stream(self.api.PreBancaReq(rascunho="r"))

    def test_resposta_cortada_ou_com_erro_nao_sai_como_concluida(self):
        with patch.object(self.api.tutor_sessoes, "registrar_turno") as turno:
            for rota in (self.estudo, self.tutor):
                ev, _ = self.eventos(rota, self.PARTE)
                self.assertEqual(ev[-1], "error", rota.__name__)
                ev, texto = self.eventos(rota, self.PARTE, {"error": "memória da GPU esgotada"})
                self.assertEqual(ev[-1], "error", rota.__name__)
                self.assertIn("memória da GPU esgotada", texto)
            turno.assert_not_called()
            for rota in (self.estudo, self.tutor):
                ev, _ = self.eventos(rota, self.PARTE, self.FIM)
                self.assertEqual(ev[-1], "done", rota.__name__)
                self.assertNotIn("error", ev)

    def test_revisao_completa_avisa_quando_o_modelo_nao_respondeu_no_formato(self):
        for propostas, avisa in ((None, True), ([], False)):
            with patch.object(self.api, "_propostas_do_modelo", return_value=(propostas, "m")):
                r = self.api.api_portugues(self.api.PortuguesReq(texto="Os gatos dormem.", usar_modelo=True))
            self.assertEqual("não devolveu a lista de correções" in r["relatorio"], avisa)
        r = self.api.api_portugues(self.api.PortuguesReq(texto="Os gatos dormem."))
        self.assertNotIn("⚠", r["relatorio"])

    def test_busca_que_falha_no_ajudante_vira_aviso(self):
        falhas_busca = []
        with tempfile.TemporaryDirectory() as t:
            import sqlite3
            db = Path(t) / "i.db"
            con = sqlite3.connect(db)
            con.execute("CREATE TABLE documentos (id, arquivo, caminho_relativo, categoria)")
            con.execute("CREATE TABLE chunks (id, doc_id, pagina, texto, embedding)")
            con.commit()
            con.close()
            with patch.object(self.api, "DB_PATH", db), \
                 patch.object(self.api, "_executar_busca", side_effect=RuntimeError("bge-m3 fora do ar")):
                self.assertEqual(self.api._buscar_trechos_do_artigo("a.pdf", "", "Título", "foco", 4, falhas_busca), [])
        self.assertIn("bge-m3 fora do ar", falhas_busca[0])

    def test_tela_do_tutor_marca_resposta_incompleta(self):
        funcao = funcao_js("painel_ia/static/index.html", "    async function executarTutorStream", "    async function revisarPreBanca")
        cenario = """
        const el = {}; const document = {getElementById: (i) => (el[i] = el[i] || {})};
        let sessaoAtualId = null, mostrado; const mostrarTutor = (d) => { mostrado = d; };
        const escapeHtml = String, renderizarCartoes = () => 'x', renderizarEvidenciasChips = () => '', formatarTextoComLinks = String;
        const carregarSessoesTutor = async () => {}, renderizarHistoricoSessao = () => {}, avisarFalha = () => {};
        const sse = (e, d) => `event: ${e}\\ndata: ${JSON.stringify(d)}\\n\\n`;
        let blocos, cai = false;
        const fetch = async () => ({ok: true, body: {getReader: () => ({read: async () => {
          if (blocos.length) return {value: new TextEncoder().encode(blocos.shift()), done: false};
          if (cai) throw new Error('rede caiu');
          return {done: true};
        }})}, json: async () => ({turnos: []})});
        """ + funcao + """
        (async () => {
          const parte = [sse('meta', {avisos: ['a1'], sessao_id: 1}), sse('chunk', {texto: 'metade'})];
          for (const [fim, queda] of [[[], false], [[sse('error', {detail: 'GPU'})], false], [[], true]]) {
            blocos = [...parte, ...fim]; cai = queda; mostrado = null;
            assert.equal(await executarTutorStream({modo: 'revisao'}), false);
            assert.equal(mostrado.avaliacao, 'metade');
            assert.match(mostrado.avisos[0], /INCOMPLETA/);
          }
          blocos = [...parte, sse('done', {avaliacao: 'inteira', avisos: []})]; cai = false;
          assert.equal(await executarTutorStream({modo: 'revisao'}), true);
          assert.deepEqual(mostrado, {avaliacao: 'inteira', avisos: []});
        })().catch((e) => { console.error(e); process.exit(1); });
        """
        node(cenario)


class SitePublicado(unittest.TestCase):
    def test_navegador_que_recusa_gravar_avisa(self):
        recusa = "const localStorage = {setItem: () => { throw new Error('cheio'); }}; let avisos = 0;\n"
        node(recusa + "const naoGravou = () => { avisos += 1; };\n"
             + funcao_js("painel.js", "  function gravar(key, v)", "\n\n")
             + "\ngravar('k', {}); assert.equal(avisos, 1);")
        node(recusa + "const LIDOS_KEY = 'l', EDITS_KEY = 'e'; let lidos = {}, edits = {}; const window = {pandoraNaoGravou: () => { avisos += 1; }};\n"
             + funcao_js("app.js", "function saveLidos()", "function getAuthorizedPdfPaths")
             + "\nsaveLidos(); saveEdits(); assert.equal(avisos, 2);")

    def test_salvar_fichamento_no_site_nao_diz_que_foi_ao_cofre(self):
        funcao = funcao_js("fichamentos.js", "      btnSalvar.onclick = ", "    if (btnRestaurar) {")
        funcao = funcao[:funcao.rindex("    }")]
        node("""
        let cheio = false, guardado = null;
        const localStorage = {setItem: (k, v) => { if (cheio) throw new Error('cheio'); guardado = v; }};
        const btnSalvar = {textContent: 'Salvar'}, textarea = {value: 'texto'}, statusEl = {style: {}}, window = {};
        const editorCodigoAtual = '14', renderIndice = () => {}, setTimeout = () => {};
        """ + funcao + """
        btnSalvar.onclick();
        assert.equal(guardado, 'texto'); assert.match(statusEl.textContent, /só neste navegador/); assert.match(statusEl.textContent, /cofre não mudou/);
        cheio = true; btnSalvar.textContent = 'Salvar'; btnSalvar.onclick();
        assert.match(statusEl.textContent, /NÃO salvo/); assert.equal(btnSalvar.textContent, 'Salvar');
        """)


if __name__ == "__main__":
    unittest.main()
