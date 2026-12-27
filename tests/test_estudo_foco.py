# -*- coding: utf-8 -*-
"""Leitura ativa da aba Estudo: ordem sugerida e ligação de todas as telas à mesma escolha."""
import shutil
import subprocess
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent


def ler(nome: str) -> str:
    return (RAIZ / nome).read_text(encoding="utf-8")


class LeituraAtiva(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "Node não instalado")
    def test_ordem_sugerida(self):
        js = ler("estudo_foco.js")
        regras = js[js.index("  const nomePdf ="):js.index("  // --- fim das regras")]
        roteiro = "const assert = require('node:assert/strict');\n" + regras + r"""
        const inv = ['1', '2', '3', '4', '5', '6', '7'].map((codigo) => ({ codigo, arquivo: `PDF/x/${codigo}.pdf`, fase: codigo === '7' ? 'Artigo 3 — Qualificação' : '' }));
        const guia = [['1', 'C'], ['2', 'B', 0, 9], ['3', 'A', 2], ['4', 'A', 1], ['5', 'D'], ['6', 'B', 0, 1]]
          .map(([codigo, grupo, ordem, citado_por]) => ({ codigo, grupo, ordem, citado_por, destinos: ['Q'] }));
        const a = juntar(inv, guia);
        const ordem = (marcas, destino) => ordenar(a, (x) => marcas[x.codigo] || { estado: 'nao_lido' }, destino).map((x) => x.codigo).join('');
        assert.equal(ordem({}), '432671');                                 // A na ordem do guia, B, sem grupo, C; D não entra
        assert.equal(ordem({ 4: { estado: 'inteiro' } }), '32671');        // o que ele leu sai
        assert.equal(ordem({ 3: { estado: 'parte' } }), '342671');         // começou no grupo A: termina antes
        assert.equal(ordem({ 2: { estado: 'parte' } }), '43671');          // no B, ler trechos já conclui
        assert.equal(ordem({}, 'A3'), '7');                                // fora do guia, mas do Artigo 3
        assert.match(porQue(a[2], { estado: 'parte', paginas_lidas: '1-4' }), /já começou este \(p\. 1-4\)/);
        """
        r = subprocess.run(["node", "-e", roteiro], capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_todas_as_telas_seguem_a_leitura_ativa(self):
        for nome in ("ajudante_tutor.js", "leitura.js", "leitura_comentada.js", "perguntas.js", "estudo_agentes.js", "ferramentas_guia.js"):
            js = ler(nome)
            self.assertIn("window.pandoraFoco", js, nome)
            self.assertIn("addEventListener('pandora:foco'", js, nome)

    def test_ajudante_abre_primeiro_e_a_escolha_carrega_antes_das_telas(self):
        html = ler("index.html")
        self.assertLess(html.index('data-estudo-ver="ajudante"'), html.index('data-estudo-ver="guia"'))
        self.assertIn('<div id="estudoAjudante">', html)
        self.assertIn('<div id="estudoPainel" hidden>', html)
        for nome in ("leitura.js", "estudo_agentes.js", "perguntas.js", "ajudante_tutor.js", "ferramentas_guia.js", "leitura_comentada.js"):
            self.assertLess(html.index('src="estudo_foco.js?v='), html.index(f'src="{nome}?v='), nome)

    def test_proposta_usa_os_campos_que_o_acervo_tem(self):
        inventario, ajudante = ler("dados_inventario.js"), ler("ajudante_tutor.js")
        for campo in ("porQueLer", "comoUsar", "cautelas", "tipoEstudo"):
            self.assertIn(f'"{campo}"', inventario)
            self.assertIn(f"item.{campo}", ajudante)

    def test_painel_do_pc_recebe_a_leitura_sem_recarregar(self):
        self.assertIn("pandora:abrir-artigo", ler("estudo_agentes.js"))
        painel = ler("painel_local/index.html")
        self.assertIn("pandora:abrir-artigo", painel)
        self.assertIn("e.origin !== 'https://rcminitor.github.io'", painel)


if __name__ == "__main__":
    unittest.main()
