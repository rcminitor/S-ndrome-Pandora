# -*- coding: utf-8 -*-
"""Botão "Travei" da aba Estudo: um passo por trava; em "vale ler" e "não guardei", quem responde é a IA."""
import re
import shutil
import subprocess
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parent.parent


def test_travei_fica_na_aba_estudo_com_um_passo_por_trava():
    html = (RAIZ / "index.html").read_text(encoding="utf-8")
    ini = html.index('id="secTravei"')
    assert html.index('id="tab-agentes"') < ini < html.index('id="ajudanteConteudo"')
    bloco = html[ini:html.index('id="ajudanteConteudo"')]
    itens = re.findall(r'<details name="travei" class="es-trava"><summary>[^<]+</summary><p>[^<]+</p></details>', bloco)
    assert len(itens) == 6
    assert '<summary>Não sei se vale ler</summary><div id="valeLerConteudo"></div>' in bloco   # leitura_comentada.js
    assert 'id="naoGuardeiConteudo"' in bloco and 'id="naoGuardeiResposta"' in bloco
    assert "diga a ideia central em uma frase" not in bloco       # a pergunta solta que não ajudava


@pytest.mark.skipif(not shutil.which("node"), reason="Node não instalado")
def test_li_e_nao_guardei_questiona_cada_artigo_com_o_que_a_ia_anotou():
    js = (RAIZ / "leitura_comentada.js").read_text(encoding="utf-8")
    regras = js[js.index("  const DESTINO_ROTULO"):js.index("  // --- fim das regras")]
    roteiro = "const assert = require('node:assert/strict');\n" + regras + r"""
    const ponto = (texto, pagina_pdf) => ({ ponto: texto, pagina_pdf });
    const item = { cuidados: ['Amostra pequena.'], onde_usar: [{ destino: 'Q', secao: 'Introdução', para_que: 'situar o tema', paginas_pdf: [1, 2] }],
      pontos_principais: [ponto('Dado secundário: aumento em outro estudo.', 1), ponto('Limitações: amostra que não mostrou tudo.', 2),
        ponto('Amostra de 20 gatos.', 3), ponto('O risco aumentou 3,2 vezes.', 4)] };
    const [prova, limite, uso] = questionar(item);
    assert.deepEqual(prova.paginas, [4]);                                   // "amostra" não é "mostra"
    assert.ok(prova.base.includes('“O risco aumentou 3,2 vezes”') && /outra explicação/.test(prova.pergunta));
    assert.ok(limite.base.includes('“Amostra pequena”') && uso.base.includes('Qualificação, Introdução'));
    assert.match(questionar({ pontos_principais: [ponto('Rede com atalhos.', 5)] })[0].pergunta, /escolheram este caminho/);
    assert.deepEqual(questionar({}), []);

    global.window = {};
    require('./dados_leitura_comentada.js');
    for (const a of window.DADOS_LEITURA_COMENTADA.itens) {
      const q = questionar(a);
      assert.ok(q.length >= 2, a.codigo);
      assert.ok(q.every((x) => x.pergunta.endsWith('?') && !/undefined|null/.test(x.base.replace(/“[^”]*”/g, ''))), a.codigo);
      assert.ok(q.map((x) => x.pergunta + x.base).join().length < 2900, a.codigo);      // cabe no histórico do Tutor sem corte
      const anotado = [...a.pontos_principais.map((p) => p.ponto), ...a.cuidados, ...(a.onde_usar || []).map((u) => u.para_que)];
      for (const x of q) assert.ok(anotado.some((t) => x.base.includes(t.trim().replace(/[.;]$/, ''))), a.codigo);
    }
    """
    r = subprocess.run(["node", "-e", roteiro], cwd=RAIZ, capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0, r.stderr
