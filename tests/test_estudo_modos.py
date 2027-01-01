# -*- coding: utf-8 -*-
"""Aba Estudo: modos Ler e Escrever, e o Tutor respondendo na mesma tela."""
import shutil
import subprocess
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parent.parent


@pytest.mark.skipif(not shutil.which("node"), reason="Node não instalado")
def test_regras_do_tutor_na_tela():
    js = (RAIZ / "estudo_escrever.js").read_text(encoding="utf-8")
    regras = js[js.index("  function lerEventos"):js.index("  // --- fim das regras")]
    roteiro = "const assert = require('node:assert/strict');\n" + regras + r"""
    const a = lerEventos('event: chunk\ndata: {"texto":"oi"}\n\nevent: do');
    assert.deepEqual(a.eventos, [{ nome: 'chunk', dados: { texto: 'oi' } }]);
    assert.equal(a.sobra, 'event: do');                                     // o pedaço cortado espera o resto
    assert.equal(lerEventos(a.sobra + 'ne\ndata: {}\n\n').eventos[0].nome, 'done');
    assert.equal(pedido('escrever', null, '', '  '), null);
    assert.deepEqual(pedido('escrever', null, '', ' Meu texto. '), { modo: 'revisao', rascunho: 'Meu texto.' });
    assert.equal(pedido('ler', null, '', ''), null);
    const p = pedido('ler', { titulo: 'T', autor: 'Silva', ano: 2020 }, 'minha nota', 'rascunho que não vai');
    assert.equal(p.modo, 'banca');
    assert.ok(p.rascunho.includes('minha nota') && !p.rascunho.includes('rascunho que não vai'));
    const c = contestacao({ titulo: 'T', autor: 'Silva', ano: 2020 }, '1. Que dado sustenta isso?', 'Acho que é a tabela 1.');
    assert.ok(c.modo === 'banca' && c.rascunho.includes('“T” (Silva, 2020)') && c.rascunho.includes('Conteste'));
    assert.deepEqual([c.historico_tutor, c.resposta_aluno], ['1. Que dado sustenta isso?', 'Acho que é a tabela 1.']);
    """
    r = subprocess.run(["node", "-e", roteiro], capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0, r.stderr


def test_dois_modos_e_tutor_na_mesma_tela():
    html = (RAIZ / "index.html").read_text(encoding="utf-8")
    for trecho in ('data-estudo-modo="ler"', 'data-estudo-modo="escrever"', 'id="tutorSaida"', 'id="evidenciasEscrita"'):
        assert trecho in html, trecho
    assert html.index('src="caderno_escrita.js') < html.index('src="estudo_escrever.js')
    assert "data-modo=" in (RAIZ / "painel.css").read_text(encoding="utf-8")
