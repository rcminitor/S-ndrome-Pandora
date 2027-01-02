# -*- coding: utf-8 -*-
"""Aba Estudo: modos Ler e Escrever, e o Tutor respondendo na mesma tela."""
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "painel_ia"))
import tutor_prompt  # noqa: E402


@pytest.mark.skipif(not shutil.which("node"), reason="Node não instalado")
def test_regras_do_tutor_na_tela():
    js = (RAIZ / "estudo_escrever.js").read_text(encoding="utf-8")
    regras = js[js.index("  function lerEventos"):js.index("  // --- fim das regras")]
    roteiro = "const assert = require('node:assert/strict');\n" + regras + r"""
    const a = lerEventos('event: chunk\ndata: {"texto":"oi"}\n\nevent: do');
    assert.deepEqual(a.eventos, [{ nome: 'chunk', dados: { texto: 'oi' } }]);
    assert.equal(a.sobra, 'event: do');                                     // o pedaço cortado espera o resto
    assert.equal(lerEventos(a.sobra + 'ne\ndata: {}\n\n').eventos[0].nome, 'done');
    const bloco = { pergunta: 'P?', texto: '  ', roteiro: '', devolutiva: '', sessao: null };
    assert.equal(pedido('escrever', null, '', bloco), null);
    bloco.texto = ' Meu texto. '; bloco.roteiro = 'R';
    assert.deepEqual(pedido('escrever', null, '', bloco), { modo: 'revisao', rascunho: 'Meu texto.', historico_tutor: 'R' });
    assert.deepEqual(pedido('escrever', null, '', { ...bloco, sessao: 7 }), { modo: 'revisao', rascunho: 'Meu texto.', sessao_id: 7 });
    assert.equal(pedido('ler', null, '', bloco), null);
    const p = pedido('ler', { titulo: 'T', autor: 'Silva', ano: 2020 }, 'minha nota', { ...bloco, texto: 'rascunho que não vai' });
    assert.equal(p.modo, 'banca');
    assert.ok(p.rascunho.includes('minha nota') && !p.rascunho.includes('rascunho que não vai'));
    const c = contestacao({ titulo: 'T', autor: 'Silva', ano: 2020 }, '1. Que dado sustenta isso?', 'Acho que é a tabela 1.');
    assert.ok(c.modo === 'banca' && c.rascunho.includes('“T” (Silva, 2020)') && c.rascunho.includes('Conteste'));
    assert.deepEqual([c.historico_tutor, c.resposta_aluno], ['1. Que dado sustenta isso?', 'Acho que é a tabela 1.']);
    """
    r = subprocess.run(["node", "-e", roteiro], capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0, r.stderr


@pytest.mark.skipif(not shutil.which("node"), reason="Node não instalado")
def test_bloco_so_fecha_com_roteiro_texto_e_devolutiva():
    js = (RAIZ / "estudo_escrever.js").read_text(encoding="utf-8")
    regras = js[js.index("  function lerEventos"):js.index("  // --- fim das regras")]
    roteiro = "const assert = require('node:assert/strict');\n" + regras + r"""
    const b = { tema: '', roteiro: '', texto: '', devolutiva: '' };
    assert.match(faltaNoBloco(b), /escolher o bloco/);
    b.tema = 'origem';
    assert.match(faltaNoBloco(b), /roteiro/);
    b.roteiro = 'R'; b.texto = '   ';
    assert.match(faltaNoBloco(b), /seu texto/);                             // sem escrita não fecha
    b.texto = 'Meu texto.';
    assert.match(faltaNoBloco(b), /orientações/);
    b.devolutiva = 'D';
    assert.equal(faltaNoBloco(b), '');
    b.texto = '';
    assert.match(faltaNoBloco(b), /seu texto/);                             // apagou o texto: volta a faltar
    const r = pedidoRoteiro('Origem e conceito', ' O que mudou de FUS a Pandora? ', ['Evidência · 51 — Título\nPágina: p. 3']);
    assert.ok(!r.auto_evidencias && !r.rascunho.includes('—'));                // só as evidências dele, sem aviso de estilo pelo cartão
    assert.ok(pedidoRoteiro('T', 'P?', []).auto_evidencias);                 // sem nenhuma, procura no acervo
    assert.equal(r.modo, 'roteiro');
    assert.ok(r.rascunho.includes('O que mudou de FUS a Pandora?') && r.rascunho.includes('p. 3') && r.rascunho.includes('Origem e conceito'));
    console.log(r.rascunho);
    console.log(pedidoRoteiro('T', 'P?', []).rascunho);
    """
    r = subprocess.run(["node", "-e", roteiro], capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0, r.stderr
    # O pedido de roteiro não pode cair na trava de "escreva para mim" do Tutor.
    assert tutor_prompt.verificar_pedido_escrita(r.stdout) == []


@pytest.mark.skipif(not shutil.which("node"), reason="Node não instalado")
def test_roteiro_pronto_so_com_original_e_pagina():
    js = (RAIZ / "estudo_escrever.js").read_text(encoding="utf-8")
    regras = js[js.index("  function lerEventos"):js.index("  // --- fim das regras")]
    dados = "".join((RAIZ / f).read_text(encoding="utf-8") + "\n" for f in ("dados_roteiros.js", "dados_blocos.js", "dados_pdfs.js"))
    roteiro = "const assert = require('node:assert/strict'); const window = {};\n" + dados + regras + r"""
    const prontos = window.DADOS_ROTEIROS.itens;
    const pdfs = new Set(window.DADOS_PDFS.map((p) => p.arquivo));
    assert.ok(prontos.every((r) => r.id) && new Set(prontos.map((r) => r.id)).size === prontos.length);
    for (const r of prontos) {
      const bloco = window.DADOS_BLOCOS.blocos.find((b) => b.id === r.bloco);
      assert.ok(bloco && r.pergunta && r.pergunta.length <= 300, r.bloco);
      for (const a of r.ler) assert.ok(bloco.codigos.includes(a.codigo) && pdfs.has(a.arquivo) && /p\. \d/.test(a.paginas), a.codigo);
      for (const p of r.partes) assert.ok(/, \d{4}, p\. \d/.test(p.fonte), p.ideia);
      assert.ok(!/\bapud\b/i.test(JSON.stringify(r)), 'apud');
      assert.ok(textoDoRoteiro(r).length <= LIMITE);                              // o Tutor lê o roteiro inteiro
    }
    const r = prontos[0], vazio = { tema: r.bloco, pergunta: '', texto: '', roteiro: '', devolutiva: '' };
    assert.equal(comPronto(vazio, prontos).roteiro, textoDoRoteiro(r));
    assert.match(faltaNoBloco(comPronto(vazio, prontos)), /seu texto/);           // o roteiro já conta
    assert.equal(comPronto({ ...vazio, pergunta: 'Outra?' }, prontos).roteiro, '');
    assert.equal(comPronto({ ...vazio, roteiro: 'Do Tutor' }, prontos).roteiro, 'Do Tutor');
    assert.equal(comPronto({ ...vazio, tema: 'sem-roteiro' }, prontos).roteiro, '');
    const doBloco = prontos.filter((p) => p.bloco === r.bloco);                   // fechado o primeiro, vem o segundo
    assert.equal(comPronto(vazio, doBloco.slice(1)).pergunta, doBloco[1].pergunta);
    """.replace("LIMITE", str(tutor_prompt.MAX_CHARS_HISTORICO))
    r = subprocess.run(["node", "-"], input=roteiro, capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0, r.stderr
    html = (RAIZ / "index.html").read_text(encoding="utf-8")
    assert 'id="escPronto"' in html
    assert html.index('src="dados_roteiros.js') < html.index('src="estudo_escrever.js')


@pytest.mark.skipif(not shutil.which("node"), reason="Node não instalado")
def test_paragrafo_vai_para_notas_tese_so_com_o_texto_dele():
    """O nome passa inteiro pelo servidor (sem dois blocos no mesmo arquivo) e a contagem só vê o que ele escreveu."""
    import json
    import re
    sys.path.insert(0, str(RAIZ / "painel_local"))
    from progresso import contar_palavras
    js = (RAIZ / "estudo_escrever.js").read_text(encoding="utf-8")
    regras = js[js.index("  function lerEventos"):js.index("  // --- fim das regras")]
    roteiro = "const assert = require('node:assert/strict'); const window = {};\n" + (RAIZ / "dados_blocos.js").read_text(encoding="utf-8") + regras + r"""
    const b = { pergunta: 'Por que "mudou"?', texto: '  Meu texto.\n\n---\n\nSegundo parágrafo.  ' };
    const md = paraArquivo(b, 'Origem: nomes');
    assert.equal(doArquivo(md), b.texto.trim());
    assert.equal(doArquivo('Escrito no Obsidian, sem cabeçalho.'), 'Escrito no Obsidian, sem cabeçalho.');
    let p = palavrasDeHoje(null, '2027-01-02', 0);                          // primeiro uso: conta a partir de agora
    p = palavrasDeHoje(p, '2027-01-02', 120); assert.equal(p.total - p.antes, 120);
    p = palavrasDeHoje(p, '2027-01-03', 200); assert.equal(p.total - p.antes, 80);   // dia novo: só o que entrou hoje
    p = palavrasDeHoje(p, '2027-01-03', 50); assert.equal(p.total - p.antes, 0);     // apagou rascunho velho: não fica negativo
    console.log(JSON.stringify({ md, conta: contar(process.argv[2]), nomes: window.DADOS_BLOCOS.blocos.flatMap((x) => [1, 2, 12].map((n) => nomeDoArquivo(x.nome, n))) }));
    """
    exemplo = 'Em 1984, o guarda-chuva "FUS" — só isso.\n\n- d’água (Osborne et al., 1984, p. 409)'
    r = subprocess.run(["node", "-", exemplo], input=roteiro, capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0, r.stderr
    saida = json.loads(r.stdout)
    assert saida["conta"] == contar_palavras(exemplo) == 16
    assert contar_palavras(saida["md"]) == 4
    assert "ultimaGravacao + INTERVALO_SALVAR" in js      # cada gravação roda todos os testes no computador dele
    assert len(set(saida["nomes"])) == len(saida["nomes"])
    proibidos = re.search(r"c not in '(.+?)'\)\.strip\(\)\[:(\d+)\]", (RAIZ / "painel_local" / "servidor.py").read_text(encoding="utf-8"))
    for nome in saida["nomes"]:
        assert len(nome) <= int(proibidos[2]) and not set(nome) & set(proibidos[1].replace("\\\\", "\\")), nome


def test_dois_modos_e_tutor_na_mesma_tela():
    html = (RAIZ / "index.html").read_text(encoding="utf-8")
    for trecho in ('data-estudo-modo="ler"', 'data-estudo-modo="escrever"', 'id="tutorSaida"', 'id="evidenciasEscrita"',
                   'id="escRoteiroPedir"', 'id="escRoteiro"', 'id="escSalvo"', 'id="escHoje"', 'id="escFechar"', 'id="escDaLeitura"', 'id="escBloco"'):
        assert trecho in html, trecho
    assert html.index('src="caderno_escrita.js') < html.index('src="estudo_escrever.js')
    assert "data-modo=" in (RAIZ / "painel.css").read_text(encoding="utf-8")
