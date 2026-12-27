# -*- coding: utf-8 -*-
"""Perguntas automáticas: montagem a partir do fichamento e repetição espaçada."""
import shutil
import subprocess
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent


@unittest.skipUnless(shutil.which("node"), "Node não instalado")
class PerguntasAutomaticas(unittest.TestCase):
    def test_monta_das_secoes_e_agenda_a_volta(self):
        js = (RAIZ / "perguntas.js").read_text(encoding="utf-8")
        regras = js[js.index("  const TIPOS = ["):js.index("  // --- fim das regras")]
        roteiro = "const assert = require('node:assert/strict');\n" + regras + r"""
        const md = '# F\n\n## 1. Referência\np. 1\n\n## 2. Problema e objetivo\nobj (p. 3)\n\n> [!note] Interpretação minha\n> palpite (p. 4)\n\n'
          + '## 3. Método\nsem página\n\n## 4. Resultados — com página\n| Achado | Página |\n|---|---|\n| a | 7 |\n| b (conta da IA) | 8 |\n\n'
          + '## 5. Conclusão\nsó a soma da IA (p. 9)\n\n## 9. Onde entra na tese\np. 2\n';
        const p = montarPerguntas([{ codigo: '50', titulo: 'T', nucleo: '1', md }]);
        assert.deepEqual(p.map((x) => x.id), ['50:objetivo', '50:resultados']);   // sem página não vira pergunta
        assert.equal(p[0].resposta, 'obj (p. 3)');
        assert.ok(p[1].resposta.includes('| a | 7 |') && !p[1].resposta.includes('IA'));
        const sabia = marcar(undefined, true, '2026-12-31');
        assert.deepEqual(sabia, { nivel: 1, volta: '2027-01-01' });
        assert.equal(marcar(sabia, true, '2027-01-01').volta, '2027-01-08');
        assert.deepEqual(marcar(sabia, false, '2027-01-01'), { nivel: 0, volta: '2027-01-01' });
        const notas = { '50:objetivo': sabia };
        assert.deepEqual(fila(p, notas, '2026-12-31').map((x) => x.id), ['50:resultados']);
        assert.deepEqual(fila(p, notas, '2027-01-01').map((x) => x.id), ['50:objetivo', '50:resultados']);
        """
        r = subprocess.run(["node", "-e", roteiro], capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_esta_ligado_na_aba_estudo(self):
        html = (RAIZ / "index.html").read_text(encoding="utf-8")
        estudo = (RAIZ / "estudo_agentes.js").read_text(encoding="utf-8")
        self.assertIn('id="secPerguntas"', html)      # passo 3 da tela de estudo
        self.assertIn('id="perguntasConteudo"', html)
        self.assertIn('src="perguntas.js?v=', html)
        self.assertIn("secPerguntas", estudo)


if __name__ == "__main__":
    unittest.main()
