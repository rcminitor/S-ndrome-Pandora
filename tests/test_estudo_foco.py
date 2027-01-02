# -*- coding: utf-8 -*-
"""Leitura ativa da aba Estudo: ordem sugerida e ligação de todas as telas à mesma escolha."""
import json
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
        assert.equal(ordem({}), '4326715');                                 // A na ordem do guia, B, sem grupo, C e D por último
        assert.equal(ordem({ 4: { estado: 'inteiro' } }), '326715');        // o que ele leu sai
        assert.equal(ordem({ 3: { estado: 'parte' } }), '426715');          // li uma parte também sai, até no grupo A
        assert.equal(ordem({ 2: { estado: 'parte' } }), '436715');          // no B, ler trechos já conclui
        assert.equal(ordem({}, 'A3'), '7');                                // fora do guia, mas do Artigo 3
        assert.equal(porQue(a[2], { estado: 'parte' }), 'Você já marcou esta leitura.');
        assert.equal(acao({ grupo: 'A', paginas: 13 }), 'Ler inteiro (13 páginas)');
        assert.equal(acao({ grupo: 'B', trechos: [3, 6] }), 'Ler só os trechos: p. 3, 6');
        assert.equal(acao({ grupo: '' }), 'Ainda sem grupo no guia');
        assert.equal(acao({ grupo: '', relev: 1, destinos: ['A3'] }), 'Ler só partes: comece pelo método');
        assert.match(acao({ grupo: '', relev: 3 }), /^Só consultar/);
        // blocos: cada artigo uma vez, e o que ainda não foi separado no fim
        const blocos = porBloco(a, [{ id: 'x', nome: 'X', codigos: ['3', '1'] }, { id: 'y', nome: 'Y', codigos: ['1', '2'] }, { id: 'z', nome: 'Z', codigos: [] }]);
        assert.deepEqual(blocos.map((b) => [b.nome, b.itens.map((i) => i.codigo).join('')]), [['X', '13'], ['Y', '2'], ['Ainda sem bloco', '4567']]);
        // SOS "Não sei se vale ler"
        const vale = (grupo, relevancia, trechos = []) => valeLer({ grupo, trechos, paginas: 9 },
          relevancia && { relevancia, onde_usar: [{ paginas_pdf: [5, 2] }, { paginas_pdf: [5] }] });
        assert.equal(vale('A', 'média').decisao, 'Vale ler inteiro (9 páginas).');
        assert.deepEqual(vale('B', 'baixa', [3, 6]).paginas, [3, 6]);       // no guia, valem os trechos do guia
        assert.deepEqual(vale('', 'alta').paginas, [2, 5]);                 // fora do guia, as páginas que a IA indicou
        assert.match(vale('C', 'alta').decisao, /^Não agora/);              // o guia vale mais que a relevância
        assert.match(vale('', 'baixa').decisao, /^Não agora/);
        assert.match(vale('D').decisao, /fora do foco/);
        const dica = (grupo, decisao) => valeLer({ grupo, trechos: [], paginas: 9 }, { relevancia: 'alta', vale_ler: { decisao, trechos: 'p. 2–4' } });
        assert.equal(dica('', 'inteiro').decisao, 'Vale ler inteiro (9 páginas);');   // a recomendação da IA vale mais que a relevância
        assert.equal(dica('', 'partes').trechos, 'p. 2–4');
        assert.match(dica('', 'agora não').decisao, /^Não agora/);
        assert.match(dica('C', 'inteiro').decisao, /^Não agora/);                     // e o guia, mais que a recomendação
        assert.equal(acao({ grupo: '', vale: 'inteiro', relev: 1, paginas: 9 }), 'Ler inteiro (9 páginas)');
        assert.equal(vale('', ''), null);                                   // a IA ainda não leu
        """
        r = subprocess.run(["node", "-e", roteiro], capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_cada_artigo_esta_em_um_so_bloco(self):
        js = ler("dados_blocos.js")
        blocos = json.loads(js[js.index("{"):js.rindex("}") + 1])["blocos"]
        codigos = [c for b in blocos for c in b["codigos"]]
        self.assertEqual([c for c in set(codigos) if codigos.count(c) > 1], [])
        self.assertEqual(len({b["id"] for b in blocos}), len(blocos))
        self.assertTrue(all(b["nome"] and b["codigos"] for b in blocos))

    def test_todas_as_telas_seguem_a_leitura_ativa(self):
        for nome in ("ajudante_tutor.js", "leitura_comentada.js", "perguntas.js", "estudo_escrever.js"):
            js = ler(nome)
            self.assertIn("window.pandoraFoco", js, nome)
            self.assertIn("addEventListener('pandora:foco'", js, nome)

    def test_ajudante_abre_primeiro_e_a_escolha_carrega_antes_das_telas(self):
        html = ler("index.html")
        self.assertIn('<div id="estudoAjudante">', html)
        for nome in ("marcas.js", "estudo_agentes.js", "perguntas.js", "ajudante_tutor.js", "leitura_comentada.js"):
            self.assertLess(html.index('src="estudo_foco.js?v='), html.index(f'src="{nome}?v='), nome)

    def test_estudo_e_uma_tela_so_na_ordem_dos_passos(self):
        html = ler("index.html")
        # primeiro ele (PDF e explicação), depois a IA; a escrita e o Tutor vêm em seguida
        ordem = ['id="estudoFoco"', 'id="ajudanteConteudo"', 'id="ajudanteNotas"', 'id="secResumo"', 'id="secPerguntas"',
                 'id="evidenciaLeitura"', 'id="secPergunta"', 'id="secRascunho"', 'id="secComparar"', 'id="secTutor"',
                 'id="ajudanteLista"']
        self.assertEqual([html.index(x) for x in ordem], sorted(html.index(x) for x in ordem))

    def test_telas_sem_uso_foram_apagadas(self):
        html = ler("index.html")
        for resto in ("data-estudo-ver", "ferramentas_guia.js", '"leitura.js', "estudoGuia", "estudoPainel", "agConteudo"):
            self.assertNotIn(resto, html)
        for arq in ("leitura.js", "ferramentas_guia.js"):
            self.assertFalse((RAIZ / arq).exists(), arq)

    def test_proposta_usa_os_campos_que_o_acervo_tem(self):
        inventario, ajudante = ler("dados_inventario.js"), ler("ajudante_tutor.js")
        for campo in ("porQueLer", "comoUsar", "cautelas", "tipoEstudo"):
            self.assertIn(f'"{campo}"', inventario)
            self.assertIn(f"item.{campo}", ajudante)

if __name__ == "__main__":
    unittest.main()
