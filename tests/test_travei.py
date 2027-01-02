# -*- coding: utf-8 -*-
"""“Li e travei”, na aba Estudo: depois do PDF, pergunta o que travou e explica só aquilo, sem escrever por ele."""
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "painel_ia"))
import tutor_evidencias  # noqa: E402
import tutor_prompt  # noqa: E402
import tutor_sessoes  # noqa: E402


def test_travei_abre_ao_lado_da_leitura_e_pergunta_o_que_travou():
    html = (RAIZ / "index.html").read_text(encoding="utf-8")
    ini = html.index('<aside id="secTravei"')
    bloco = html[ini:html.index("</aside>", ini)]
    assert all(f'id="{i}"' in bloco for i in ("traveiOpcoes", "traveiCampos", "traveiSaida", "traveiFechar", "naoGuardeiConteudo", "naoGuardeiSaida"))
    # Um botão em cada lugar onde ele lê: a janela do PDF ou da tradução, o passo "Ler o PDF" e logo depois dele.
    janela = html[html.index('id="modalPdf"'):ini]
    assert 'id="pdfTravei"' in janela and "data-travei>" in janela
    assert "data-travei>" in html[html.index('id="ajudanteConteudo"'):html.index('id="ajudanteNotas"')]
    assert "data-travei>" in (RAIZ / "ajudante_tutor.js").read_text(encoding="utf-8")
    # A janela diz qual artigo está aberto; a gaveta não abre outra janela.
    assert "$('#pdfTravei').dataset.arquivo = pdf" in (RAIZ / "painel.js").read_text(encoding="utf-8")
    assert "window.open" not in (RAIZ / "estudo_travei.js").read_text(encoding="utf-8")
    assert html.index('src="estudo_escrever.js') < html.index('src="estudo_travei.js')
    # O que não é dúvida de leitura saiu (pedido do Romulo, 02/01/2027); "vale ler" virou informação da barra do topo.
    for resto in ("Não sei se vale ler", "Abri fontes demais", "Página em branco", "Não sei a ordem", "Corrijo em vez de escrever", "Acho que falta ler mais"):
        assert resto not in html, resto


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


@pytest.mark.skipif(not shutil.which("node"), reason="Node não instalado")
def test_pedido_de_cada_trava_ao_tutor():
    js = (RAIZ / "estudo_travei.js").read_text(encoding="utf-8")
    escrever = (RAIZ / "estudo_escrever.js").read_text(encoding="utf-8")
    regras = (js[js.index("  const TRAVAS = {"):js.index("  // --- fim das regras")]
              + escrever[escrever.index("  function ligarPaginas"):escrever.index("  // SOS \"Li e não guardei\"")])
    roteiro = "const assert = require('node:assert/strict');\n" + regras + r"""
    const artigo = { titulo: 'Adrenais', ano: 2003 }, leitura = { impressao: 'I.', pontos_principais: [{ ponto: 'P.', pagina_pdf: 2 }] };
    assert.equal(pedidoTrava('metodo', ' ', 'algo', artigo, null), null);    // sem trecho e sem leitura da IA
    const p = pedidoTrava('numeros', ' OR 3,2 ', '', artigo, leitura);
    assert.deepEqual([p.modo, p.resposta_aluno], ['explicar', undefined]);
    for (const parte of ['“Adrenais” (2003)', 'a estatística', 'Trecho em que ele travou:\nOR 3,2', '- P. (p. 2 do PDF)']) assert.ok(p.rascunho.includes(parte), parte);
    const q = pedidoTrava('palavra', 'CIF', ' É uma doença. ', artigo, leitura);      // o que ele entendeu vai para o Tutor conferir
    assert.deepEqual([q.historico_tutor, q.resposta_aluno], ['O que você entendeu até aí?', 'É uma doença.']);
    assert.ok(!pedidoTrava('conclusao', '', '', artigo, leitura).rascunho.includes('Trecho em que'));
    for (const [id, t] of Object.entries(TRAVAS)) assert.ok(id === 'guardar' || (t.pergunta.includes('?') && t.pede), id);
    const ev = [{ arquivo: 'a (1).pdf', pagina: 3, codigo: '51', url_pdf: 'http://127.0.0.1:8765/pdf?id=a%20(1).pdf#page=3' }];
    const gpu = (...nomes) => ({ tarefas: nomes.map((nome) => ({ nome, tipo: nome === 'reranker' ? 'pequeno' : 'grande', inicio: '22:19:55' })) });
    assert.match(avisoDaFila(gpu('reranker', 'tradução de artigo (Marker + Ollama)')), /ocupada com outra tarefa: tradução de artigo, desde 22:19\./);
    assert.deepEqual([gpu('pré-banca (stream)'), gpu('reranker'), gpu(), undefined].map(avisoDaFila), ['', '', '', '']);      // a vez é do Tutor
    assert.equal(ligarPaginas('ver [a (1).pdf | p. 3] e [b.pdf | p. 3]', ev),
      'ver [#51, p. 3 do PDF](http://127.0.0.1:8765/pdf?id=a%20%281%29.pdf#page=3) e [b.pdf | p. 3]');
    """
    r = subprocess.run(["node", "-e", roteiro], capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0, r.stderr


@pytest.mark.skipif(not shutil.which("node"), reason="Node não instalado")
def test_fonte_do_filtro_so_vai_para_o_cofre_depois_de_conferida():
    roteiro = r"""
    const assert = require('node:assert/strict');
    const el = new Proxy(function () {}, { get: (t, k) => (k === 'dataset' ? {} : k === Symbol.toPrimitive ? () => '' : el), set: () => true, apply: () => el });
    global.document = { createElement: () => el, getElementById: () => el, querySelectorAll: () => [] };
    const ouvintes = {}, envios = [];
    global.window = { addEventListener: (nome, f) => { ouvintes[nome] = f; } };
    const guarda = {};
    Object.defineProperties(guarda, { getItem: { value: (k) => guarda[k] ?? null }, setItem: { value: (k, v) => { guarda[k] = v; } } });
    global.localStorage = guarda;
    global.fetch = async (u, o) => { envios.push(JSON.parse(o.body).codigo); return { ok: true, json: async () => ({ ok: true, versao: 'v', nota: 'n' }) }; };
    require('./caderno_escrita.js');
    const caderno = window.pandoraEscrita, chave = 'pandora.escrita.1.a';
    const r = { id: 'a', tipo: 'evidencia', codigo: '51', titulo: 'T', tema: 'b1', secao: 'Bloco', local: 'p. 3 do PDF', destino: 'Artigo 3',
      afirmacao: 'NÃO CONFIRMADO. O Tutor indicou esta página: mede o sono', limite: 'NÃO CONFIRMADO', manuscrito: '', cofreSalvo: false, erroCofre: '' };
    guarda[chave] = JSON.stringify(r);                                       // registro antigo, já no navegador dele
    (async () => {
      await ouvintes.online();
      assert.deepEqual([envios, caderno.comEvidencias('ficha', '51')], [[], 'ficha']);
      guarda[chave] = JSON.stringify({ ...r, afirmacao: 'O que ele leu na página.' });
      await ouvintes.online();
      assert.deepEqual(envios, ['51']);
      assert.ok(caderno.comEvidencias('ficha', '51').includes('O que ele leu na página.'));
    })().catch((e) => { console.error(e); process.exit(1); });
    """
    r = subprocess.run(["node", "-e", roteiro], cwd=RAIZ, capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0, r.stderr


def test_modos_do_travei_usam_regras_curtas_e_nao_escrevem():
    assert 'reservar("pré-banca (stream)"' in (RAIZ / "painel_ia" / "api.py").read_text(encoding="utf-8")      # o nome que avisoDaFila conhece
    for modo in tutor_prompt.MODOS_TRAVEI:
        assert modo in tutor_sessoes.MODOS_VALIDOS
        sistema, usuario, avisos = tutor_prompt.montar_prompt_pre_banca("T1. a\nT2. b", modo=modo)
        assert "NÃO escreve a tese" in sistema and "NÃO CONFIRMADO" in sistema, modo
        assert "Analise em camadas" not in sistema and not avisos, modo
        if modo != "base":                                     # sem nada lido, "base" usa o formato de quem ainda não tem
            assert tutor_prompt.FORMATOS_POR_MODO[modo] in usuario, modo
    assert "Analise em camadas" in tutor_prompt.montar_prompt_pre_banca("Texto.")[0]
    # Trecho de artigo em inglês não é pedido de escrita; pedido em português continua recusado.
    avisos = tutor_prompt.montar_prompt_pre_banca("We rewrite the loss.", modo="explicar")[2]
    assert not tutor_prompt.pede_escrita(avisos)
    for modo in tutor_prompt.MODOS_TRAVEI:
        assert tutor_prompt.pede_escrita(tutor_prompt.montar_prompt_pre_banca("Escreva o parágrafo.", modo=modo)[2]), modo


def test_tutor_confere_o_que_ele_entendeu_antes_de_explicar():
    montar = lambda **k: tutor_prompt.montar_prompt_pre_banca("RR = 3,2", modo="explicar", **k)[1]
    sem, com = montar(), montar(historico_tutor="O que você entendeu até aí?", resposta_aluno="É a porcentagem de doentes.")
    assert tutor_prompt.FORMATO_EXPLICAR in sem and tutor_prompt.FORMATO_CONFERIR not in sem
    assert tutor_prompt.FORMATO_CONFERIR in com and tutor_prompt.FORMATO_EXPLICAR not in com
    assert "É a porcentagem de doentes." in com and "Corrija também o português" not in com      # aqui a dúvida é o artigo, não a escrita
    formato = tutor_prompt.FORMATO_CONFERIR                     # compara antes de concluir: com o veredito na frente, o modelo errava
    assert formato.index("- Você disse:") < formato.index("- O texto diz:") < formato.index("- Conclusão:")


def test_conferencia_da_trava_acusa_pagina_de_fora_e_topico_esquecido():
    conferir = lambda *a: tutor_prompt.conferir_trava(*a)[1]
    prompt = "- [a.pdf | p. 3] (página física do PDF): texto\nT1. um\nT2. dois\nT10. dez"
    assert conferir("base", "[a.pdf | p. 3]", prompt) == []
    assert "a.pdf | p. 9" in conferir("base", "[a.pdf | p. 9]", prompt)[0]
    assert conferir("topicos", "[Evidência · 50 | p. 2]", prompt) == []          # o cartão dele não é arquivo do acervo
    assert conferir("ordem", "T2, T1 e T10", prompt) == []
    assert "T1." in conferir("ordem", "T2 e T10", prompt)[0]
    assert "glândula adrenal" in conferir("explicar", "Os rins produzem cortisol.", "small adrenal glands")[0]
    assert conferir("explicar", "Os rins filtram.", "the kidney filters") == []
    termos = "**Feline interstitial cystitis (FIC)** → x\n**Interdisciplinary cystitis (IC)** → y"
    assert conferir("explicar", termos, "cats with feline interstitial cystitis") == [
        "Não achei no texto: Interdisciplinary cystitis. Confira esse termo no artigo."]


def test_fonte_que_nao_responde_sai_da_lista():
    resposta = "1. **Fique com estas**\n- [a.pdf | p. 1] → descreve sensores → já lida\n- [b.pdf | p. 2] → fala de estresse, mas não menciona sensores → já lida\n\n2. **Pode fechar**\nx\n\n3. **Comece por**\ny"
    nova, avisos = tutor_prompt.conferir_trava("fontes", resposta, "- AINDA NÃO LIDA [a.pdf | p. 1] (x): t\n- JÁ LIDA [b.pdf | p. 2] (x): t")
    assert "b.pdf" not in nova and "Pode fechar" in nova and "1 fonte(s)" in avisos[0]
    assert "[a.pdf | p. 1] → descreve sensores → ler só esta página" in nova


def test_fonte_nao_lida_nao_conta_como_base():
    prompt = "- JÁ LIDA [a.pdf | p. 1] (x): t\n- AINDA NÃO LIDA [b (1).pdf | p. 2] (x): t"
    resposta = "1. **Resposta**: Sim.\n\n2. **O que você já tem**:\n- [a.pdf | p. 1] → sustenta\n- [b (1).pdf | p. 2] → sustenta\n\n3. **Até**: x\n\n4. **O que falta**: [b (1).pdf | p. 2]"
    nova, avisos = tutor_prompt.conferir_trava("base", resposta, prompt)
    assert nova == resposta.replace("- [b (1).pdf | p. 2] → sustenta\n", "") and "1 fonte(s)" in avisos[0]


def test_filtro_de_fontes_prefere_lidas_e_lista_ouro_sem_trocar_de_assunto(tmp_path):
    (tmp_path / "Notas").mkdir()
    assert tutor_evidencias.lista_ouro(tmp_path) == set()
    (tmp_path / "Notas" / "Lista Ouro — Q.md").write_text(
        "- [x] **1. `#51`** — A\n- [ ] **12. `N175`** — B\n*(Fora dos 20: **`N58`**)*\n", encoding="utf-8")
    ouro = tutor_evidencias.lista_ouro(tmp_path)
    assert ouro == {"51", "N175"}
    trechos = [{"codigo": c, "titulo_artigo": "", "abnt": "REF", "texto": "gato", "pagina": p, "score": s} for c, p, s in
               (("N1", 1, .70), ("51", 2, .66), ("51", 9, .65), ("N175", 3, .64), ("", 1, .64), ("N2", 4, .63), ("N58", 5, .50))]
    r = tutor_evidencias.melhores_fontes(trechos, {"51", "N58"}, ouro, 3, .70)
    assert [(t["codigo"], t["pagina"]) for t in r] == [("51", 2), ("N1", 1), ("N175", 3)]       # N58: lida, mas de outro assunto
    assert (r[0]["situacao"], r[0]["lida"], r[1]["lida"]) == ("fonte #51, REF; Lista Ouro", True, False)
    # A tradução em português puxa a fonte, mas a página é a do original.
    mapa = {"liu 2018 - wavelet.pdf": {"codigo": "N2"}}
    assert tutor_evidencias.codigo_da_traducao("Liu 2018 - Wave — tradução.pdf", mapa) == "N2"
    assert tutor_evidencias.codigo_da_traducao("Liu 2018 - Wavelet.pdf", mapa) == ""
    topo = [dict(trechos[5], score=.72, pagina=99, traducao=True), *trechos]
    r = tutor_evidencias.melhores_fontes(topo, {"51"}, ouro, 3, .72)
    assert ("N2", 4) in [(t["codigo"], t["pagina"]) for t in r]


def test_base_separa_o_que_ele_leu_do_que_falta_ler():
    t = [{"arquivo": "a.pdf", "pagina": 1, "texto": "x", "lida": True, "situacao": "fonte #1"},
         {"arquivo": "b.pdf", "pagina": 2, "texto": "y", "lida": False, "situacao": "fonte #2"}]
    usuario = tutor_prompt.montar_prompt_pre_banca("Afirmo.", trechos=t, modo="base")[1]
    assert "- JÁ LIDA [a.pdf | p. 1]" in usuario and "- AINDA NÃO LIDA [b.pdf | p. 2]" in usuario
    assert tutor_prompt.FORMATO_BASE in usuario
    usuario = tutor_prompt.montar_prompt_pre_banca("Afirmo.", trechos=t[1:], modo="base")[1]
    assert tutor_prompt.FORMATO_BASE_FALTA in usuario                 # quem diz que falta é o código, não o modelo
    assert "Falta uma referência." in tutor_prompt.ABERTURA_SEM_BASE
