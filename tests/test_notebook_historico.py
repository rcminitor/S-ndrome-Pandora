import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "painel_local"))
from flask import Flask
import base_local
import notebook_bridge as nb


class Historico(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        # Sem isto, importar um áudio de mentira indexava o cofre verdadeiro e ligava o Whisper na placa.
        sincronia = patch.object(base_local, 'disparar_sync_background')
        self.sincronia = sincronia.start()
        self.addCleanup(sincronia.stop)
        self.raiz = Path(tmp.name)
        self.app = Flask(__name__)
        self.app.config['NOTEBOOKLM_HISTORICO'] = str(self.raiz / 'historico')
        self.app.register_blueprint(nb.bp)
        self.client = self.app.test_client()
        self.url = {'base_url': 'http://127.0.0.1:8765'}
        self.caderno = '12345678-1234-1234-1234-123456789abc'
        self.resposta = {'answer': 'Resposta com acentuação [1]',
                         'references': [{'source_id': 'fonte', 'citation_number': 1}],
                         'conversation_id': 'conversa'}

    def perguntar(self, caderno=None):
        with patch.object(nb, 'autenticar'), patch.object(nb, 'CONFIG', self.raiz / 'notebooklm.json'), \
                patch.object(nb, 'executar', return_value=dict(self.resposta)):
            return self.client.post('/api/notebooklm/perguntar', json={
                'conta': 'pro', 'prompt': 'Pergunta?', 'caderno': self.caderno if caderno is None else caderno}, **self.url)

    def test_recente_pega_o_ultimo_aberto(self):
        lista = {'notebooks': [{'id': 'a', 'title': 'Velho', 'last_viewed_at': '2026-12-01T10:00:00+00:00'},
                               {'id': 'b', 'title': 'Novo', 'last_viewed_at': '2026-12-11T10:00:00+00:00'}]}
        with patch.object(nb, 'autenticar'), patch.object(nb, 'executar', return_value=lista):
            r = self.client.post('/api/notebooklm/recente', json={'conta': 'plus'}, **self.url)
        self.assertEqual(r.json['caderno']['id'], 'b')

    def test_caderno_apagado_sai_do_historico(self):
        import json
        self.assertEqual(self.perguntar().status_code, 200)
        with patch.object(nb, 'autenticar'), patch.object(nb, 'CONFIG', self.raiz / 'notebooklm.json'), \
                patch.object(nb, 'executar', side_effect=nb.CadernoSumiu('Esse caderno não existe mais')):
            r = self.client.post('/api/notebooklm/perguntar', json={
                'conta': 'pro', 'prompt': 'P?', 'caderno': self.caderno}, **self.url)
        self.assertEqual(r.status_code, 404)
        self.assertEqual(json.loads((self.raiz / 'notebooklm.json').read_text())['usados']['pro'], [])

    def test_exige_caderno_escolhido(self):
        self.assertEqual(self.perguntar(caderno='').status_code, 400)

    def test_lembra_ultimo_caderno_usado(self):
        self.assertEqual(self.perguntar().status_code, 200)
        import json
        self.assertEqual(json.loads((self.raiz / 'notebooklm.json').read_text())['cadernos']['pro'], self.caderno)

    def test_salva_e_recupera_sem_nova_chamada(self):
        r = self.perguntar()
        self.assertEqual(r.status_code, 200)
        ident = r.json['historico_id']
        with patch.object(nb, 'executar') as executar:
            itens = self.client.get('/api/notebooklm/historico?conta=pro', **self.url).json['itens']
            salvo = self.client.get('/api/notebooklm/historico/' + ident, **self.url).json
            executar.assert_not_called()
        self.assertEqual(len(itens), 1)
        self.assertEqual(salvo['references'], self.resposta['references'])
        self.assertEqual(salvo['prompt'], 'Pergunta?')
        self.assertEqual(salvo['caderno'], self.caderno)
        self.assertIn(self.resposta['answer'], (self.raiz/'historico'/ident/'Consulta.md').read_text(encoding='utf-8'))
        self.assertEqual(self.client.get('/api/notebooklm/historico?conta=plus', **self.url).json['itens'], [])

    def test_repetidas_nao_sobrescrevem(self):
        self.assertNotEqual(self.perguntar().json['historico_id'], self.perguntar().json['historico_id'])

    def test_falha_disco_preserva_resposta(self):
        with patch.object(nb, 'salvar_consulta', side_effect=OSError('disco cheio')):
            r = self.perguntar()
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json['answer'], self.resposta['answer'])
        self.assertIn('aviso', r.json)

    def test_identificador_invalido(self):
        self.assertEqual(self.client.get('/api/notebooklm/historico/invalido', **self.url).status_code, 400)

    def test_importacao_preserva_id_e_nao_repete_download(self):
        material = {'id': self.caderno, 'status': 'completed', 'type_id': 'audio', 'title': 'Áudio'}
        def baixar(conta, args):
            self.assertEqual(args[0:2], ['download', 'audio'])
            self.assertEqual(args[args.index('-a')+1], material['id'])
            Path(args[2]).write_bytes(b'audio')
            return {}
        with self.app.app_context(), patch.object(nb, 'executar', side_effect=baixar) as executar:
            primeiro = nb.importar_material('pro', self.caderno, material)
            segundo = nb.importar_material('pro', self.caderno, material, {'chave':'abc','nome':'Artigo'})
            self.assertEqual(primeiro['id'], segundo['id'])
            executar.assert_called_once()
        r = self.client.get('/api/notebooklm/importados?artigo=abc', **self.url)
        self.assertEqual(len(r.json['itens']), 1)
        with self.client.get('/api/notebooklm/importados/'+primeiro['id'], **self.url) as r:
            self.assertEqual(r.data, b'audio')

    def test_lista_marca_material_ja_salvo(self):
        outro = '87654321-4321-4321-4321-cba987654321'
        material = {'id': self.caderno, 'status': 'completed', 'type_id': 'audio', 'title': 'Áudio'}
        def baixar(conta, args):
            Path(args[2]).write_bytes(b'audio')
            return {}
        with self.app.app_context(), patch.object(nb, 'executar', side_effect=baixar):
            nb.importar_material('pro', self.caderno, material)
        lista = {'artifacts': [material, {**material, 'id': outro}]}
        with patch.object(nb, 'autenticar'), patch.object(nb, 'CONFIG', self.raiz / 'notebooklm.json'), \
                patch.object(nb, 'executar', return_value=lista):
            r = self.client.post('/api/notebooklm/materiais', json={'conta': 'pro', 'caderno': self.caderno}, **self.url)
        self.assertEqual([m['salvo'] for m in r.json['itens']], [True, False])

    def test_verificar_avisa_login_vencido_sem_trava(self):
        nb.TRAVAS['plus'].acquire()
        try:
            with patch.object(nb, 'autenticar', side_effect=nb.LoginExpirado('Faça login nesta conta')):
                r = self.client.post('/api/notebooklm/verificar', json={'conta': 'plus'}, **self.url)
        finally:
            nb.TRAVAS['plus'].release()
        self.assertEqual(r.status_code, 401)
        self.assertTrue(r.json['login'])

    def test_fontes_ganham_nome_do_documento(self):
        respostas = [dict(self.resposta), {'sources': [{'id': 'fonte', 'title': 'Buffington 2006.pdf'}]}]
        with patch.object(nb, 'autenticar'), patch.object(nb, 'CONFIG', self.raiz / 'notebooklm.json'), \
                patch.object(nb, 'executar', side_effect=respostas):
            r = self.client.post('/api/notebooklm/perguntar', json={
                'conta': 'pro', 'prompt': 'P?', 'caderno': self.caderno}, **self.url)
        self.assertEqual(r.json['references'][0]['titulo'], 'Buffington 2006.pdf')
        md = next((self.raiz / 'historico').glob('*/Consulta.md')).read_text(encoding='utf-8')
        self.assertIn('Fonte 1: Buffington 2006.pdf', md)

    def test_fontes_sem_nome_se_lista_falhar(self):
        respostas = [dict(self.resposta), RuntimeError('falhou')]
        with patch.object(nb, 'autenticar'), patch.object(nb, 'CONFIG', self.raiz / 'notebooklm.json'), \
                patch.object(nb, 'executar', side_effect=respostas):
            r = self.client.post('/api/notebooklm/perguntar', json={
                'conta': 'pro', 'prompt': 'P?', 'caderno': self.caderno}, **self.url)
        self.assertEqual(r.status_code, 200)
        self.assertNotIn('titulo', r.json['references'][0])

    def test_fonte_liga_ao_pdf_do_acervo(self):
        self.app.config['NOTEBOOKLM_PDF'] = lambda nome: 'acervo:Relevantes/' + nome if nome == 'Buffington 2006.pdf' else None
        respostas = [{**self.resposta, 'references': [{'source_id': 'fonte', 'citation_number': 1},
                                                       {'source_id': 'outra', 'citation_number': 2}]},
                     {'sources': [{'id': 'fonte', 'title': 'Buffington 2006.pdf'}, {'id': 'outra', 'title': 'Sem par.pdf'}]}]
        with patch.object(nb, 'autenticar'), patch.object(nb, 'CONFIG', self.raiz / 'notebooklm.json'), \
                patch.object(nb, 'executar', side_effect=respostas):
            r = self.client.post('/api/notebooklm/perguntar', json={
                'conta': 'pro', 'prompt': 'P?', 'caderno': self.caderno}, **self.url)
        refs = r.json['references']
        self.assertEqual(refs[0]['pdf'], 'acervo:Relevantes/Buffington 2006.pdf')
        self.assertNotIn('pdf', refs[1])

    def test_fonte_ligada_mostra_codigo_do_inventario(self):
        self.app.config['NOTEBOOKLM_PDF'] = lambda nome: 'acervo:P/' + nome
        self.app.config['NOTEBOOKLM_FONTE'] = lambda nome: {'codigo': '51', 'status': 'fichamento concluido'}
        respostas = [dict(self.resposta), {'sources': [{'id': 'fonte', 'title': 'B.pdf'}]}]
        with patch.object(nb, 'autenticar'), patch.object(nb, 'CONFIG', self.raiz / 'notebooklm.json'), \
                patch.object(nb, 'executar', side_effect=respostas):
            r = self.client.post('/api/notebooklm/perguntar', json={
                'conta': 'pro', 'prompt': 'P?', 'caderno': self.caderno}, **self.url)
        self.assertEqual(r.json['references'][0]['fonte']['codigo'], '51')
        md = next((self.raiz / 'historico').glob('*/Consulta.md')).read_text(encoding='utf-8')
        self.assertIn('Fonte 1: B.pdf (nº 51 · fichamento concluido)', md)

    def test_fonte_com_fichamento_ganha_link(self):
        self.app.config['NOTEBOOKLM_PDF'] = lambda nome: 'acervo:P/' + nome
        self.app.config['NOTEBOOKLM_FONTE'] = lambda nome: {'codigo': '51', 'status': 'fichamento concluido',
                                                            'fichamento': 'Fichamentos/51 — Fichamento — X'}
        respostas = [dict(self.resposta), {'sources': [{'id': 'fonte', 'title': 'B.pdf'}]}]
        with patch.object(nb, 'autenticar'), patch.object(nb, 'CONFIG', self.raiz / 'notebooklm.json'), \
                patch.object(nb, 'executar', side_effect=respostas):
            self.client.post('/api/notebooklm/perguntar', json={
                'conta': 'pro', 'prompt': 'P?', 'caderno': self.caderno}, **self.url)
        md = next((self.raiz / 'historico').glob('*/Consulta.md')).read_text(encoding='utf-8')
        self.assertIn('[[Fichamentos/51 — Fichamento — X|fichamento]]', md)

    def test_abre_fichamento_pelo_codigo(self):
        ficha = self.raiz / '51 — Fichamento.md'
        ficha.write_text('# Fichamento — acentuação', encoding='utf-8')
        self.app.config['NOTEBOOKLM_FICHAMENTO'] = lambda c: ficha if c == '51' else None
        r = self.client.get('/api/notebooklm/fichamento/51', **self.url)
        self.assertEqual(r.status_code, 200)
        self.assertIn('acentuação', r.get_data(as_text=True))
        r.close()
        self.assertEqual(self.client.get('/api/notebooklm/fichamento/52', **self.url).status_code, 404)
        self.assertEqual(self.client.get('/api/notebooklm/fichamento/abc', **self.url).status_code, 400)

    def test_busca_no_historico_ignora_acento_e_filtra_caderno(self):
        self.assertEqual(self.perguntar().status_code, 200)
        outro = '87654321-4321-4321-4321-cba987654321'
        self.assertEqual(self.perguntar(caderno=outro).status_code, 200)
        busca = lambda q: self.client.get('/api/notebooklm/historico?conta=pro&' + q, **self.url).json['itens']
        self.assertEqual(len(busca('busca=ACENTUACAO')), 2)
        self.assertEqual(len(busca('busca=inexistente')), 0)
        self.assertEqual([i['caderno'] for i in busca('caderno=' + outro)], [outro])

    def test_material_incompleto_nao_baixa(self):
        with self.app.app_context(), patch.object(nb, 'executar') as executar:
            with self.assertRaises(ValueError):
                nb.importar_material('pro', self.caderno, {'id':self.caderno,'status':'in_progress','type_id':'audio'})
            executar.assert_not_called()

    def test_download_falho_nao_aparece_como_importado(self):
        with self.app.app_context(), patch.object(nb, 'executar', side_effect=RuntimeError('rede')):
            with self.assertRaises(RuntimeError):
                nb.importar_material('pro', self.caderno, {'id':self.caderno,'status':'completed','type_id':'audio'})
            self.assertEqual(list(nb.pasta_importados().iterdir()), [])

    def test_filtro_por_artigo_preserva_historico_antigo(self):
        with self.app.app_context():
            nb.salvar_consulta('pro', self.caderno, 'Antiga', self.resposta)
            ident = nb.salvar_consulta('pro', self.caderno, 'Vinculada', self.resposta,
                                      {'chave': 'abc', 'nome': 'Artigo'})
            nb.salvar_consulta('pro', self.caderno, 'Outro', self.resposta,
                               {'chave': 'def', 'nome': 'Outro'})
        itens = self.client.get('/api/notebooklm/historico?conta=pro&artigo=abc', **self.url).json['itens']
        self.assertEqual([i['id'] for i in itens], [ident])
        self.assertEqual(len(self.client.get('/api/notebooklm/historico?conta=pro', **self.url).json['itens']), 3)


if __name__ == '__main__':
    unittest.main()
