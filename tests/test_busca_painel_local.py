"""Testes isolados da busca no Painel de Estudo (código, nome, autor, assunto e outras abas)."""
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "painel_local"))
from cofre import Cofre


class BuscaPainelLocal(unittest.TestCase):
    def test_ler_fonte_extrai_campos_de_assunto(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            fontes = base / "Fontes"
            fontes.mkdir()
            nota = fontes / "N31 Aspectos psiconeuroendócrinos da Síndrome de Pandora.md"
            nota.write_text(
                "---\n"
                'codigo: "N31"\n'
                "ano: 2019\n"
                'titulo: "Síndrome de Pandora: aspectos psiconeuroendócrinos"\n'
                'nucleo: "Núcleo 1"\n'
                'fase: "A classificar"\n'
                'status: "fichamento concluido"\n'
                'tema: "Aspectos psiconeuroendócrinos da Síndrome de Pandora"\n'
                'tipo_de_estudo: "revisão narrativa"\n'
                "---\n\n"
                "## Arquivo\n"
                "- **PDF:** [[PDF/Primeiras Leituras/06_Síndrome de Pandora.pdf]]\n\n"
                "## Referência (ABNT)\n\n"
                "> TEIXEIRA, Kelly Cristina; VIEIRA, Mayara Zanini. Síndrome de Pandora, 2019.\n\n"
                "*Procedência:* 🟡 **parcialmente confirmada**.\n\n"
                "## Por que ler\n\n"
                "Fundamentação clínica e fisiológica introdutória.\n",
                encoding="utf-8",
            )
            cofre = Cofre(base, base / "Leitura")
            d = cofre.fonte_do_pdf("06_Síndrome de Pandora.pdf")
            self.assertIsNotNone(d)
            self.assertEqual(d["codigo"], "N31")
            self.assertEqual(d["tema"], "Aspectos psiconeuroendócrinos da Síndrome de Pandora")
            self.assertEqual(d["tipo_de_estudo"], "revisão narrativa")
            self.assertIn("TEIXEIRA", d["referencia"])
            self.assertEqual(d["por_que_ler"], "Fundamentação clínica e fisiológica introdutória.")

    def test_busca_por_codigo_nome_assunto_e_outras_abas(self):
        html = (RAIZ / "painel_local/index.html").read_text(encoding="utf-8")
        bloco = html[html.index("function normBusca("):html.index("function renderItemLista(")]
        codigo_js = (
            "const assert = require('node:assert/strict');\n"
            "const GUIA = { A: 'ler inteiro', B: 'ler trechos', C: 'consulta', D: 'fora do foco' };\n"
            "const situacaoFichamento = (f) => f ? 'fichamento concluído' : 'pendente';\n"
            "let estado = {};\n"
            "const listaDaAba = (a) => ({ ler: estado.para_ler, lido: estado.lido, acervo: estado.acervo })[a] || [];\n"
            + bloco
            + r"""
const n31 = {
  id: 'acervo:Primeiras Leituras/06_Sindrome.pdf',
  nome: '06_Síndrome de Pandora',
  pasta: 'Primeiras Leituras',
  fonte: {
    codigo: 'N31',
    titulo: 'Síndrome de Pandora: aspectos psiconeuroendócrinos',
    ano: '2019',
    nucleo: 'Núcleo 1',
    fase: 'A classificar',
    status: 'fichamento concluido',
    tema: 'Aspectos psiconeuroendócrinos da Síndrome de Pandora',
    tipo_de_estudo: 'revisão narrativa',
    referencia: 'TEIXEIRA, Kelly Cristina; VIEIRA, Mayara Zanini, 2019.',
    por_que_ler: 'Fundamentação clínica e fisiológica introdutória.',
  },
  guia: 'B',
  guia_meta: {
    autor: 'Teixeira et al.',
    ano: '2019',
    motivo: 'Revisão introdutória sobre eixo HHA',
    temas: ['T2 Fisiopatologia: estresse, eixo HHA, simpático'],
    destinos: ['Q Qualificação (fundamentação)'],
  },
};
const adrenal = {
  id: 'ler:02_SMALL ADRENAL GLANDS.pdf',
  nome: '02_SMALL ADRENAL GLANDS IN CATS',
  pasta: '',
  fonte: { codigo: '5', titulo: 'Small adrenal glands in cats with FIC', nucleo: 'Núcleo 1', status: 'arquivo obtido' },
};
const buf = {
  id: 'lido:51_buffington.pdf',
  nome: 'tony-buffington-2014',
  pasta: '',
  fonte: { codigo: '51', titulo: 'From FUS to Pandora syndrome', ano: '2014', status: 'fichamento concluido' },
};
estado = { para_ler: [adrenal], lido: [buf], acervo: [n31, adrenal, buf] };

// 1. Código com e sem #
assert.equal(filtrarOrdenar([adrenal, n31], '#N31')[0].id, n31.id);
assert.equal(filtrarOrdenar([adrenal, n31], 'n31')[0].id, n31.id);
// 2. Código exato tem prioridade sobre prefixo (#5 antes de #51)
assert.equal(filtrarOrdenar([buf, adrenal], '#5')[0].id, adrenal.id);
// 3. Sem acento e multi-termo por assunto/autor/tema/guia
assert.equal(filtrarOrdenar([adrenal, n31], 'psiconeuroendocrino teixeira').length, 1);
assert.equal(filtrarOrdenar([adrenal, n31], 'eixo hha qualificacao').length, 1);
assert.equal(filtrarOrdenar([adrenal, n31], 'revisao narrativa').length, 1);
// 4. Na aba "Para ler", buscar #N31 encontra em outras abas (Acervo)
const emLer = filtrarOrdenar(listaDaAba('ler'), '#N31');
assert.equal(emLer.length, 0);
const outras = buscarOutrasAbas('ler', '#N31', []);
assert.equal(outras.length, 1);
assert.equal(outras[0].abaOrigem, 'acervo');
assert.equal(outras[0].item.id, n31.id);
// 5. Filtros rápidos (chips)
assert.equal(filtrarOrdenar([adrenal, n31, buf], '', new Set(['gB'])).length, 1);
assert.equal(filtrarOrdenar([adrenal, n31, buf], '', new Set(['n1', 'gB'])).length, 1);
assert.equal(filtrarOrdenar([adrenal, n31, buf], '', new Set(['n2'])).length, 0);
"""
        )
        subprocess.run(["node", "-e", codigo_js], check=True, capture_output=True, text=True)
        self.assertIn('id="filtrosLista"', html)
        self.assertIn('id="buscaLimpar"', html)
        self.assertIn('class="cod-tag"', html)

    def test_selo_e_filtro_ia_reconhecem_leitura_de_agentes(self):
        html = (RAIZ / "painel_local/index.html").read_text(encoding="utf-8")
        bloco_filtro = html[html.index("function normBusca("):html.index("function renderItemLista(")]
        bloco_selo = html[html.index("function seloIA("):html.index("const dataBR =")]
        codigo_js = (
            "const assert = require('node:assert/strict');\n"
            "const GUIA = { A: 'ler inteiro', B: 'ler trechos', C: 'consulta', D: 'fora do foco' };\n"
            "const situacaoFichamento = () => 'fichamento concluído';\n"
            "let estado = {};\n"
            "const listaDaAba = () => [];\n"
            + bloco_filtro
            + "\n"
            + bloco_selo
            + r"""
const lidoAgentes = {
  id: 'ler:Vehtari_2021_Rhat_Bayesian_Analysis.pdf',
  nome: 'Vehtari_2021_Rhat_Bayesian_Analysis',
  leitura: false,
  leitura_ia_agentes: { agente: 'Claude Code', data: '2026-12-19' },
  fonte: { codigo: 'M10', titulo: 'R-hat', status: 'fichamento concluido' },
};
const naoLido = {
  id: 'ler:novo.pdf',
  nome: 'novo',
  leitura: false,
  leitura_ia_agentes: null,
  fonte: { codigo: 'X1', titulo: 'Novo', status: 'arquivo obtido' },
};
assert.ok(seloIA(lidoAgentes).includes('lido por IA (agentes)'));
assert.ok(seloIA(naoLido).includes('IA: não leu'));
assert.equal(filtrarOrdenar([lidoAgentes, naoLido], '', new Set(['ia'])).length, 1);
assert.equal(filtrarOrdenar([lidoAgentes, naoLido], '', new Set(['ia']))[0].id, lidoAgentes.id);
"""
        )
        subprocess.run(["node", "-e", codigo_js], check=True, capture_output=True, text=True)


if __name__ == "__main__":
    unittest.main()
