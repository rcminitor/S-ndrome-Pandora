"""Regressões do vínculo da cópia e da situação visível para todos os PDFs."""
import json
from pathlib import Path
import subprocess
import sys
import unittest

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "painel_local"))
from cofre import Cofre

class SituacaoFichamento(unittest.TestCase):
    def test_alias_exato_sem_associar_outros_pdfs(self):
        cofre = Cofre(Path("inexistente"), Path("inexistente"))
        fonte = {"codigo": "51"}
        cofre.fontes_por_pdf = lambda: {"tony-buffington-et-al-2014-from-fus-to-pandora-syndrome.pdf": fonte}
        self.assertIs(cofre.fonte_do_pdf("01_Buffington_2014_FUS_to_Pandora_copia_EuropePMC.pdf"), fonte)
        self.assertIsNone(cofre.fonte_do_pdf("2005_jablonka.pdf"))
        self.assertIsNone(cofre.fonte_do_pdf("outro_Buffington.pdf"))

    def test_estados_e_vinculo_na_interface(self):
        html = (RAIZ / "painel_local/index.html").read_text(encoding="utf-8")
        funcoes = html[html.index("function vincularCopias("):html.index("async function carregar()")]
        codigo = "const assert = require('node:assert/strict'); const esc = s => String(s);\n" + funcoes + r"""
assert.equal(situacaoFichamento({status:'fichamento concluido'}), 'fichamento concluído');
assert.equal(situacaoFichamento({status:'fichamento incompleto'}), 'fichamento incompleto');
assert.equal(situacaoFichamento({status:'leitura concluída'}), 'fichamento pendente');
assert.match(seloFichamento(null), /pendente de verificação.*sem vínculo/);
assert.equal(situacaoFichamento({status:'utilizado no texto'}), 'situação do fichamento não confirmada');
const copia = {nome:'01_Buffington_2014_FUS_to_Pandora_copia_EuropePMC', fonte:null};
const outro = {nome:'2005_jablonka', fonte:null};
const dados = {lido:[copia,outro], acervo:[{nome:'original',fonte:{codigo:'51',status:'fichamento concluido'}}]};
vincularCopias(dados);
assert.equal(copia.fonte.codigo,'51');
assert.equal(outro.fonte,null);
const url = 'https://drive.google.com/file/d/12345678901234567890/view';
const canonico = {nome:'tony-buffington-et-al-2014-from-fus-to-pandora-syndrome',traducao_pdf:url};
vincularCopias({lido:[copia,outro],acervo:[canonico]});
assert.equal(copia.traducao_pdf,url);
assert.equal(outro.traducao_pdf,undefined);
copia.traducao_pdf = 'traducao previamente cadastrada';
vincularCopias({lido:[copia],acervo:[canonico]});
assert.equal(copia.traducao_pdf,'traducao previamente cadastrada');

assert.match(seloFichamento(copia.fonte), /#51 · fichamento concluído/);
vincularCopias({lido:[{nome:'01_Buffington_2014_FUS_to_Pandora_copia_EuropePMC'}]});
"""
        subprocess.run(["node", "-e", codigo], check=True, capture_output=True, text=True)
        self.assertIn('${seloFichamento(i.fonte)}', html)
        self.assertIn('${seloFichamento(atual.fonte)}', html)
