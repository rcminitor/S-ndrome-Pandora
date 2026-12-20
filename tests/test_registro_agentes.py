import copy
import json
import hashlib
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "painel_local"))
from registro_agentes import integrar, integrar_fichamentos


class RegistroAgentes(unittest.TestCase):
    def test_auditoria_preserva_humano_e_rejeita_ficha_alterada(self):
        with tempfile.TemporaryDirectory() as tmp:
            r = Path(tmp)
            (r/'Leitura').mkdir()
            (r/'Fichamentos').mkdir()
            f = r/'Fichamentos'/'N102.md'
            f.write_text('fichamento', encoding='utf-8')
            item = dict(codigo='N102', confirmado=True, etapas_leitura=[1], resultados_leitura=[{'step':2}], transcript_sha256='a'*64, fichamento=f.name, fichamento_sha256=hashlib.sha256(f.read_bytes()).hexdigest(), data_registro='2026-12-19T22:10:00Z', paginas_declaradas='1–10; referências ausentes')
            arq = r/'Leitura'/'Registros agentes conferidos.json'
            arq.write_text(json.dumps({'schema_version':1,'registros':[item]}),encoding='utf-8')
            base = dict(codigo='N102',fichamento_confirmado=True,eu_li='2026-12-19',eu_li_estado='parte',eu_li_paginas='1–3',relevantes=None)
            saida = [copy.deepcopy(base)]
            with patch('registro_agentes.codigos_ativos',return_value={'N102'}):
                self.assertEqual(integrar_fichamentos(saida,Mock(raiz=r),r),[])
                self.assertEqual(integrar_fichamentos(saida,Mock(raiz=r),r),[])
                self.assertEqual(len(saida),1)
                for k,v in base.items(): self.assertEqual(saida[0][k],v)
                self.assertEqual(saida[0]['ia_fichamento_data_registro'],'2026-12-19')
                self.assertNotIn('sessao',saida[0])
                self.assertNotIn('transcript_sha256',saida[0])
                f.write_text('alterado',encoding='utf-8')
                nova = [copy.deepcopy(base)]
                self.assertTrue(integrar_fichamentos(nova,Mock(raiz=r),r))
                self.assertNotIn('ia_fichamento_confirmada',nova[0])

    def test_uniao_idempotente_sem_modificar_marcacoes_ou_inventar_dados(self):
        with tempfile.TemporaryDirectory() as tmp:
            site = Path(tmp)
            (site / 'dados_leitura.js').write_text('window.DADOS_LEITURA = {};')
            cofre = Mock(raiz=site)
            cofre.todas.return_value = [dict(codigo=c, titulo=c, status='', pdf=c+'.pdf') for c in ['51','50','3','4']]
            base = dict(codigo='51', eu_li='2026-09-27', eu_li_estado='parte', eu_li_paginas='1–3', ia_status='ok', ia_fim='2026-12-16', relevantes=54)
            saida = [copy.deepcopy(base)]
            itens = [dict(codigo=c, leitura_completa=True, mapa_paginas='1–10', observacoes='Leitura registrada', nao_confirmado=['limitação']) for c in ['51','50','3','3','4']]
            itens[-1]['leitura_completa'] = False
            with patch('registro_agentes.ler_comentarios', return_value=(itens, ['inválido rejeitado'])), patch('registro_agentes.codigos_ativos', return_value={'51','50','3','4'}):
                avisos = integrar(saida, cofre, site)
                integrar(saida, cofre, site)
            self.assertEqual(len(saida), 2)
            self.assertTrue(any('duplicados' in a for a in avisos))
            self.assertTrue(any('insuficiente' in a for a in avisos))
            for k,v in base.items():
                self.assertEqual(saida[0][k], v)
            self.assertTrue(saida[0]['ia_agentes_confirmada'])
            nova = saida[1]
            for campo in ['eu_li', 'ia_fim', 'ia_inicio', 'ia_agentes_data']:
                self.assertEqual(nova[campo], '')
            for campo in ['ia_vezes','relevantes','citadas','baixadas']:
                self.assertIsNone(nova[campo])


if __name__ == '__main__':
    unittest.main()
