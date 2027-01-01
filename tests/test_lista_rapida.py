"""A lista de artigos lê o cofre uma vez por carregamento e avisa enquanto carrega. Não inicia o servidor."""
import ast
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "painel_local"))
from cofre import Cofre  # noqa: E402

NOTA = """---
codigo: "{cod}"
titulo: "Artigo {cod}"
status: "arquivo obtido"
---
**PDF:** [[PDF/{cod}.pdf]]
"""


class ListaRapida(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        (self.base / "Fontes").mkdir()
        (self.base / "PDF").mkdir()
        for cod in ("1", "2", "3"):
            (self.base / "Fontes" / f"{cod} nota.md").write_text(NOTA.format(cod=cod), encoding="utf-8")
            (self.base / "PDF" / f"{cod}.pdf").write_bytes(b"%PDF-")
        (self.base / "PDF" / "fora.pdf").write_bytes(b"%PDF-")
        self.cofre = Cofre(self.base, self.base / "Leitura")
        self.reg = Mock()
        self.reg.carregar.return_value = {}
        self.reg.versoes.return_value = []
        self.reg.resumo.side_effect = lambda stem, reg: reg.get(stem)
        # Importar servidor.py inicia rotinas e escreve no cofre real: só as duas funções.
        arvore = ast.parse((RAIZ / "painel_local/servidor.py").read_text(encoding="utf-8"))
        funcoes = [n for n in arvore.body if isinstance(n, ast.FunctionDef) and n.name in ("listar_pdfs", "fonte_publica")]
        self.ns = dict(Path=Path, COFRE_OBJ=self.cofre, REG=self.reg, REV=Mock(carregar=lambda: []), RAIZ=self.base,
                       FORA_DO_ACERVO=set(), traducoes=SimpleNamespace(carregar=lambda _r: {}),
                       _carregar_guia=lambda: {"grupos": {}, "fichas": {}, "temas": {}, "destinos": {}},
                       _carregar_leitura_ia_comentada=lambda: {})
        exec(compile(ast.Module(body=funcoes, type_ignores=[]), "servidor_isolado", "exec"), self.ns)

    def test_le_o_cofre_e_o_registro_uma_vez_por_lista(self):
        self.cofre.todas = Mock(side_effect=self.cofre.todas)
        itens = self.ns["listar_pdfs"](self.base / "PDF", "acervo")
        self.assertEqual(self.cofre.todas.call_count, 1)
        self.assertEqual(self.reg.carregar.call_count, 1)
        self.assertEqual([i["fonte"] and i["fonte"]["codigo"] for i in itens], ["1", "2", "3", None])

    def test_nota_alterada_aparece_no_carregamento_seguinte(self):
        self.ns["listar_pdfs"](self.base / "PDF", "acervo")
        (self.base / "Fontes" / "4 nota.md").write_text(NOTA.format(cod="4"), encoding="utf-8")
        (self.base / "PDF" / "4.pdf").write_bytes(b"%PDF-")
        itens = self.ns["listar_pdfs"](self.base / "PDF", "acervo")
        self.assertIn("4", [i["fonte"]["codigo"] for i in itens if i["fonte"]])

    def test_pagina_distingue_carregando_vazia_e_falha(self):
        html = (RAIZ / "painel_local/index.html").read_text(encoding="utf-8")
        self.assertIn('id="lista"><div class="vazio" role="status">Carregando os artigos…', html)
        listar = html[html.index("function listar() {"):html.index("const GUIA = {")]
        carregar = html[html.index("async function carregar() {"):html.index("  vincularCopias(estado);\n  $(")] + "}\n"
        js = """
const assert = require('node:assert/strict');
const el = {}; const $ = (s) => (el[s] ||= { value: '', textContent: '', innerHTML: '', hidden: false });
const esc = String, TEXTOS = { ler: ['Para ler', ''] }, filtroLista = new Set();
let estado = {}, aba = 'ler';
const listaDaAba = () => estado.para_ler || [], filtrarOrdenar = (i) => i, buscarOutrasAbas = () => [], renderItemLista = (i) => i.nome;
let api = async () => { throw new Error('sem resposta'); };
""" + listar + carregar + """
(async () => {
  listar(); assert.match($('#lista').innerHTML, /Carregando os artigos/);
  $('#busca').value = 'gato'; listar(); assert.match($('#lista').innerHTML, /Carregando os artigos/);
  $('#busca').value = '';
  await assert.rejects(carregar()); assert.match($('#lista').innerHTML, /Não consegui carregar os artigos: sem resposta/);
  estado = { para_ler: [], acervo: [] }; listar(); assert.match($('#lista').innerHTML, /Nada aqui ainda/);
  await assert.rejects(carregar()); assert.match($('#lista').innerHTML, /Nada aqui ainda/);
})().catch((e) => { console.error(e); process.exit(1); });
"""
        r = subprocess.run(["node", "-"], input=js, text=True, encoding="utf-8", capture_output=True)
        self.assertEqual(r.returncode, 0, r.stderr)


if __name__ == "__main__":
    unittest.main()
