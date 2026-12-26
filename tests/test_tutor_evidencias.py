"""Índice sintético e embeddings simulados: nenhum acesso à GPU ou aos PDFs reais."""
import json
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'painel_ia'))
import tutor_evidencias as te
import tutor_prompt as tp


class EvidenciasTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = Path(self.tmp.name) / 'index.db'
        self.fontes = {
            '51': dict(codigo='51', ano='2014', abnt='BUFFINGTON, A.',
                       pdf_rel='PDF/Original.pdf', status='fichamento concluido', procedencia='✔️'),
            '53': dict(codigo='53', ano='2011', abnt='STELLA, A.',
                       pdf_rel='PDF/Outro.pdf', status='', procedencia='⚠️'),
        }
        with sqlite3.connect(self.db) as c:
            c.executescript('''CREATE TABLE documentos(id INTEGER, arquivo TEXT, caminho_relativo TEXT, categoria TEXT);
                CREATE TABLE chunks(id INTEGER, doc_id INTEGER, pagina INTEGER, texto TEXT, embedding BLOB);''')
            for i, arq, rel, cat, pag, txt in [
                (1, 'Original.pdf', 'PDF/Original.pdf', 'PDF', 7, 'Estresse e ambiente: resultado original.'),
                (2, '51 — Fichamento.md', 'Fichamentos/51.md', 'Fichamento', 1, 'Estresse e ambiente no fichamento.'),
                (3, 'Outro.pdf', 'PDF/Outro.pdf', 'PDF', 9, 'Eventos e comportamentos incomuns.'),
            ]:
                c.execute('INSERT INTO documentos VALUES(?,?,?,?)', (i, arq, rel, cat))
                c.execute('INSERT INTO chunks VALUES(?,?,?,?,?)', (i, i, pag, txt, np.array([1, 0], dtype=np.float32).tobytes()))
        c.close()

    def buscar(self, texto, anexos=None, embed=None):
        return te.recuperar(texto, anexos or [], self.db, self.fontes, embed or (lambda _: np.array([1, 0])))

    def test_nao_traz_outra_obra_de_mesmo_autor_e_ano(self):
        self.fontes['51']['titulo'] = 'From FUS to Pandora syndrome'
        obra = dict(chave='b', autores=['Buffington'], ano='2014', titulo='Machining energy in steel turning')
        def buscar(obras):
            return te.recuperar('O ambiente produz estresse (Buffington, 2014).', [], self.db, self.fontes,
                                lambda _: np.array([1, 0]), obras=obras)
        _, avisos = buscar([obra])
        self.assertTrue(any('não é #51' in a for a in avisos), avisos)
        itens, avisos = buscar([obra | {'titulo': 'From FUS to Pandora Syndrome: where are we'}])
        self.assertEqual({i['codigo'] for i in itens}, {'51'})
        self.assertFalse(any('não é #51' in a for a in avisos))

    def test_quatro_anexos_nao_bloqueiam_autor_ano(self):
        anexos = [dict(arquivo=f'Manual{i}.pdf', pagina=1, texto='Manual') for i in range(4)]
        itens, _ = self.buscar('O ambiente produz estresse (Buffington, 2014).', anexos)
        self.assertGreater(len(itens), 4)
        self.assertEqual({t['codigo'] for t in itens[4:]}, {'51'})
        self.assertEqual(itens[4]['categoria'], 'PDF')
        self.assertTrue(any(t['categoria'] == 'Fichamento' for t in itens[4:]))
        self.assertTrue(any(te.url_pdf(t).endswith('#page=7') for t in itens))

    def test_prefere_pdf_corpo_sobre_pagina_de_referencias(self):
        with sqlite3.connect(self.db) as c:
            c.execute(
                'INSERT INTO chunks VALUES(?,?,?,?,?)',
                (99, 1, 10,
                 'References\n1. Buffington et al. 2011; 13:120-125. 2. Stella et al. 2011; 238:67-73. '
                 '3. Westropp et al. 2006; 67:731-736. 4. Cameron et al. 2004; estresse e ambiente.',
                 np.array([1, 0], dtype=np.float32).tobytes()),
            )
        c.close()
        itens, _ = self.buscar('O ambiente produz estresse (Buffington, 2014).')
        pdfs = [t for t in itens if t['categoria'] == 'PDF']
        self.assertEqual(pdfs[0]['pagina'], 7)
        sistema, _, _ = tp.montar_prompt_pre_banca('Texto.', trechos=itens)
        self.assertIn('prefira citar o PDF original', sistema)
        self.assertIn('Não peça ao Romulo para localizar', sistema)

    def test_codigo_exato_nao_confunde_numeros_amostra(self):
        itens, _ = self.buscar('Foram 53 animais com estresse #51.')
        self.assertEqual({t['codigo'] for t in itens}, {'51'})

    def test_reconhece_todos_os_codigos_do_inventario(self):
        self.assertEqual(te.codigos('Ver #51, N92, S1, M4 e #M10.'), {'51', 'N92', 'S1', 'M4', 'M10'})
        self.assertEqual(te.codigos('Placa Cortex-M4 com 53 animais.'), set())

    def test_codigo_m_recupera_o_fichamento(self):
        with sqlite3.connect(self.db) as c:
            c.execute('INSERT INTO documentos VALUES(?,?,?,?)', (4, 'M4 — Fichamento.md', 'Fichamentos/M4.md', 'Fichamento'))
            c.execute('INSERT INTO chunks VALUES(?,?,?,?,?)', (4, 4, 1, 'Ausência de dados.', np.array([1, 0], dtype=np.float32).tobytes()))
        c.close()
        itens, _ = self.buscar('A ausência de dados segue M4.')
        self.assertEqual({t['codigo'] for t in itens}, {'M4'})

    def test_multiplas_afirmacoes_e_citacoes(self):
        itens, _ = self.buscar('Há estresse (Buffington, 2014). Eventos alteram comportamentos (Stella, 2011).')
        self.assertEqual({t['codigo'] for t in itens}, {'51', '53'})
        self.assertEqual(te.citacoes('(Buffington et al., 2014; Stella, 2011)'), [('Buffington', '2014'), ('Stella', '2011')])
        self.assertEqual(te.citacoes('(Buffington; Westropp; Chew, 2014)'), [('Buffington', '2014')])
        self.assertEqual(te.citacoes('Buffington e Westropp (2014, p. 3)'), [('Buffington', '2014')])

    def test_autor_exato_ano_e_ambiguidade(self):
        _, avisos = self.buscar('Estresse (Buff, 2014).')
        self.assertTrue(any('correspondência exata ausente' in a for a in avisos))
        self.fontes['99'] = dict(self.fontes['51'], codigo='99')
        _, avisos = self.buscar('Estresse (Buffington, 2014).')
        self.assertTrue(any('mais de uma obra' in a for a in avisos))
        _, avisos = self.buscar('Estresse (Buffington, 2014a).')
        self.assertTrue(any('correspondência exata ausente' in a for a in avisos))

    def test_falha_semantica_preserva_busca_local(self):
        def falha(_):
            raise RuntimeError('offline')
        itens, avisos = self.buscar('Estresse e ambiente (Buffington, 2014).', embed=falha)
        self.assertTrue(itens)
        self.assertTrue(any('bge-m3 indisponível' in a for a in avisos))

    def test_indice_ausente_nao_cria_banco(self):
        db = Path(self.tmp.name) / 'ausente.db'
        itens, avisos = te.recuperar('Texto', [], db, {}, None)
        self.assertFalse(db.exists())
        self.assertFalse(itens)
        self.assertIn('índice ausente', avisos[0])

    def test_links_sem_inventar_paginas(self):
        self.assertEqual(te.url_pdf(dict(caminho_relativo='Fichamentos/a.md', pagina=1)), '')
        for rel in ('PDF/../fora.pdf', 'PDF/C:/fora.pdf', '/PDF/a.pdf'):
            self.assertEqual(te.url_pdf(dict(caminho_relativo=rel, pagina=1)), '')
        url = te.url_pdf(dict(caminho_relativo='PDF/Artigo & ação.pdf', pagina=7))
        self.assertIn('id=acervo%3AArtigo%20%26%20a', url)
        self.assertTrue(url.endswith('#page=7'))

    def test_prompt_so_reporta_evidencias_que_couberam(self):
        trechos = [dict(arquivo=f'{i}.pdf', pagina=i+1, texto='palavra ' * 200) for i in range(12)]
        usados = []
        with patch.object(tp, 'TOKENS_MAX_PROMPT', 4300):
            _, usuario, _ = tp.montar_prompt_pre_banca('Texto de teste.', trechos=trechos,
                max_trechos=12, evidencias_selecionadas=usados)
        self.assertLess(len(usados), 12)
        for t in usados:
            self.assertIn(f"[{t['arquivo']} | p. {t['pagina']}]", usuario)
        for t in trechos[len(usados):]:
            self.assertNotIn(f"[{t['arquivo']} | p. {t['pagina']}]", usuario)

    def test_javascript_linka_so_pagina_recuperada_sem_fuzzy(self):
        html = (ROOT / 'painel_ia/static/index.html').read_text(encoding='utf-8')
        funcoes = html[html.index('    function montarMapaEvidencias'):html.index('    function extrairSecoesNumeradas')]
        ev = dict(arquivo='Artigo & ação.pdf', pagina=7, caminho_relativo='PDF/Artigo & ação.pdf')
        ev['url_pdf'] = te.url_pdf(ev)
        js = '''const assert = require('node:assert/strict');
        function escapeHtml(s) {return String(s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;').replace(/'/g,'&#39;');}
        let location = {hostname: '127.0.0.1'};
        ''' + funcoes + '\nconst ev = ' + json.dumps(ev) + ''';
        assert.match(formatarTextoComLinks('[Artigo & ação.pdf | p. 7]', [ev]), /<a /);
        assert.doesNotMatch(formatarTextoComLinks('[Artigo & ação.pdf | p. 8]', [ev]), /<a /);
        assert.doesNotMatch(formatarTextoComLinks('[Artigo | p. 7]', [ev]), /<a /);
        assert.doesNotMatch(formatarTextoComLinks('[Artigo & ação.pdf | p. 7]', [ev, {...ev, caminho_relativo:'PDF/outro.pdf'}]), /<a /);
        assert.doesNotMatch(renderizarEvidenciasChips([{...ev,url_pdf:'javascript:alert(1)'}]), /<a /);
        assert.match(formatarTextoComLinks('[Artigo & ação.pdf | p. 7]', [ev]), /href="http:\\/\\/127\\.0\\.0\\.1:8765\\/pdf/);
        location = {hostname: 'meu-pc.minha-rede.ts.net'};
        assert.match(formatarTextoComLinks('[Artigo & ação.pdf | p. 7]', [ev]), /href="https:\\/\\/meu-pc\\.minha-rede\\.ts\\.net\\/pdf/);
        '''
        r = subprocess.run(['node', '-e', js], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_integracao_preparo_api_com_e_sem_busca(self):
        pytest.importorskip("requests", reason="api.py precisa de requests (ausente no CI)")
        import api
        with patch.object(api, 'DB_PATH', self.db), \
             patch.object(api, 'carregar_fontes', return_value=self.fontes), \
             patch.object(api, 'gerar_embedding', return_value=np.array([1, 0])), \
             patch.object(api.tutor_sessoes, 'obter_sessao', return_value={'id': 1, 'turnos': []}), \
             patch.object(api.tutor_prompt, 'carregar_perfil', return_value=''):
            req = api.PreBancaReq(rascunho='O ambiente produz estresse (Buffington, 2014).', sessao_id=1)
            prep = api._preparar_chamada_tutor(req)
            self.assertTrue(prep['evidencias_usadas'])
            self.assertTrue(any(e['url_pdf'].endswith('#page=7') for e in prep['evidencias_usadas']))
            self.assertIn('NÃO é página do PDF', prep['prompt_usuario'])
            req.auto_evidencias = False
            self.assertEqual(api._preparar_chamada_tutor(req)['evidencias_usadas'], [])


if __name__ == '__main__':
    unittest.main()
