"""Site leve no celular: os textos longos só são baixados quando alguém abre um deles."""
import hashlib
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "painel_local"))
import aliviar_site  # noqa: E402
from verificar_site_publicado import extrair_js  # noqa: E402


def node(codigo: str) -> None:
    r = subprocess.run(["node", "-e", "const assert = require('assert');\n" + codigo], capture_output=True,
                       text=True, encoding="utf-8", timeout=30, cwd=RAIZ)
    assert r.returncode == 0, r.stderr


def locais(html: str) -> list[str]:
    return re.findall(r'<(?:script src|link rel="stylesheet" href)="(?!https?:)([^"]+)"', html)


class SitePublicado(unittest.TestCase):
    """Usa os dados reais do repositório, copiados para uma pasta temporária."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.site = Path(cls._tmp.name)
        cls.original = (RAIZ / "index.html").read_text(encoding="utf-8")
        for ref in locais(cls.original):
            nome = ref.partition("?")[0]
            (cls.site / nome).parent.mkdir(parents=True, exist_ok=True)   # há script em subpasta (vendor/)
            shutil.copy(RAIZ / nome, cls.site / nome)
        shutil.copy(RAIZ / "index.html", cls.site)
        assert aliviar_site.main([str(cls.site)]) == 0
        cls.html = (cls.site / "index.html").read_text(encoding="utf-8")
        cls.leves = (cls.site / "dados_leves.js").read_text(encoding="utf-8")

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def leve(self, variavel):
        linha = next(x for x in self.leves.splitlines() if x.startswith(f"window.{variavel} ="))
        return extrair_js(linha, variavel)

    def test_o_index_do_repositorio_continua_completo(self):
        self.assertNotIn(aliviar_site.LEVE, self.original, "o alívio foi rodado no repositório: desfaça o index.html")

    def test_a_abertura_fica_com_menos_de_um_terco_do_peso(self):
        peso = lambda html: sum((self.site / r.partition("?")[0]).stat().st_size for r in locais(html))  # noqa: E731
        self.assertLess(peso(self.html), peso(self.original) / 3)
        self.assertNotIn('src="dados_fichamentos.js', self.html)
        self.assertNotIn('src="dados_leitura_comentada.js', self.html)
        self.assertLess(self.html.index('src="dados_leves.js?v='), self.html.index('src="app.js?v='))

    def test_lista_leve_tem_os_mesmos_fichamentos_sem_os_textos(self):
        completo = extrair_js((RAIZ / "dados_fichamentos.js").read_text(encoding="utf-8"), "DADOS_FICHAMENTOS")
        leve = self.leve("DADOS_FICHAMENTOS")
        self.assertEqual(leve["fichamentos"],
                         [{k: v for k, v in f.items() if k != "md"} for f in completo["fichamentos"]])
        self.assertTrue(all("md" not in f for f in leve["fichamentos"]))

    def test_pontos_da_leitura_comentada_sao_os_mesmos(self):
        completo = extrair_js((RAIZ / "dados_leitura_comentada.js").read_text(encoding="utf-8"),
                              "DADOS_LEITURA_COMENTADA")
        conta = lambda i: len([p for p in i["pontos_principais"] if p.get("pagina_pdf")])  # noqa: E731

        def usos(i):                                       # a barra do topo do Estudo: o primeiro uso, sem o exemplo, e as páginas dos outros
            todos = i.get("onde_usar") or []
            outras = sorted({p for u in todos[1:] for p in u.get("paginas_pdf") or []})
            primeiro = [{k: v for k, v in u.items() if k != "exemplo"} for u in todos[:1]]
            return primeiro + ([{"paginas_pdf": outras}] if outras else [])

        self.assertEqual(self.leve("DADOS_LEITURA_COMENTADA")["itens"],
                         [{"codigo": i["codigo"], "relevancia": i.get("relevancia"), "vale_ler": i.get("vale_ler"),
                           "paginas_pdf": i.get("paginas_pdf"), "pontos": conta(i),
                           "impressao": i.get("impressao"), "onde_usar": usos(i)} for i in completo["itens"]])

    def test_versao_vem_do_conteudo_e_o_texto_completo_existe(self):
        refs = locais(self.html) + [self.leve(v)["textos"] for v in ("DADOS_FICHAMENTOS", "DADOS_LEITURA_COMENTADA")]
        self.assertGreater(len(refs), 20)
        for ref in refs:
            nome, _, versao = ref.partition("?v=")
            self.assertEqual(versao, hashlib.sha256((self.site / nome).read_bytes()).hexdigest()[:10], nome)

    def test_rodar_de_novo_nao_muda_nada(self):
        self.assertEqual(aliviar_site.main([str(self.site)]), 0)
        self.assertEqual((self.site / "index.html").read_text(encoding="utf-8"), self.html)

    def test_pagina_diferente_do_esperado_vai_ao_ar_como_esta(self):
        with tempfile.TemporaryDirectory() as tmp:
            pasta = Path(tmp)
            for nome in ("dados_fichamentos.js", "dados_leitura_comentada.js"):
                shutil.copy(RAIZ / nome, pasta)
            for html in ("<html>sem os scripts</html>", '<script src="dados_fichamentos.js?v=1"></script>'):
                (pasta / "index.html").write_text(html, encoding="utf-8")
                self.assertEqual(aliviar_site.main([tmp]), 0)
                self.assertEqual((pasta / "index.html").read_text(encoding="utf-8"), html)
                self.assertFalse((pasta / "dados_leves.js").exists())

    def test_o_fluxo_alivia_antes_de_montar_o_pacote(self):
        fluxo = (RAIZ / ".github/workflows/publicar.yml").read_text(encoding="utf-8")
        self.assertLess(fluxo.index("aliviar_site.py ."), fluxo.index("upload-pages-artifact"))


class TextosSobDemanda(unittest.TestCase):
    def test_baixa_uma_vez_e_permite_tentar_de_novo(self):
        app = (RAIZ / "app.js").read_text(encoding="utf-8")
        trecho = app[app.index("const textosBaixando"):app.index("window.PANDORA_ACERVO = {")]
        node("""
        const window = {}, pedidos = []; let internet = false;
        const document = { createElement: () => ({ remove() {} }), head: { appendChild(s) { pedidos.push(s.src);
          setTimeout(() => { if (internet) { window.X = { lista: ['texto'] }; s.onload(); } else s.onerror(); }); } } };
        """ + trecho + """
        (async () => {
          window.X = { lista: ['completa'] };                          // do disco: responde sem baixar nada
          assert.deepEqual(await window.pandoraBaixarTextos('X'), { lista: ['completa'] });
          assert.equal(await window.pandoraBaixarTextos('NAO_EXISTE'), undefined);
          assert.equal(pedidos.length, 0);
          window.X = { lista: [], textos: 'x.js?v=1' };
          await assert.rejects(window.pandoraBaixarTextos('X'), /Confira a internet/);
          internet = true;
          const [a, b] = await Promise.all([window.pandoraBaixarTextos('X'), window.pandoraBaixarTextos('X')]);
          assert.deepEqual([a, b, pedidos], [{ lista: ['texto'] }, { lista: ['texto'] }, ['x.js?v=1', 'x.js?v=1']]);
          await window.pandoraBaixarTextos('X'); assert.equal(pedidos.length, 2);
        })().catch((e) => { console.error(e); process.exit(1); });
        """)


class AjudanteDoTutor(unittest.TestCase):
    def test_reconhece_os_artigos_que_ja_tem_fichamento(self):
        texto = (RAIZ / "ajudante_tutor.js").read_text(encoding="utf-8")
        catalogo = texto[texto.index("  function montarCatalogo() {"):texto.index("  let catalogo = [];")]
        node("""
        const window = { DADOS_FICHAMENTOS: { atualizado: '', fichamentos: [{ codigo: '4' }] },
          DADOS_INVENTARIO: [{ codigo: '4', arquivo: 'PDF/a.pdf' }, { codigo: '5', arquivo: 'PDF/b.pdf' }] };
        const nomeBasePdf = (c) => String(c).split('/').pop();
        """ + catalogo + """
        assert.deepEqual(montarCatalogo().lista.map((a) => a.tem_fichamento), [true, false]);
        delete window.DADOS_FICHAMENTOS; assert.equal(montarCatalogo().lista[0].tem_fichamento, false);
        """)


if __name__ == "__main__":
    unittest.main()
