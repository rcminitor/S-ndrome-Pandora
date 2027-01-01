/* Aba Estudo: os modos Ler e Escrever, o rascunho dele e o Tutor respondendo nesta mesma tela.
   Regra de aprendizado: primeiro ele, depois a IA. Nada aqui escreve texto da qualificação, da tese ou dos artigos.
   O rascunho fica neste navegador; só vai ao Tutor do computador dele quando ele clica. */
(function () {
  'use strict';
  const pane = document.getElementById('tab-agentes');
  if (!pane) return;

  // --- regras (sem tela, testadas em tests/test_estudo_modos.py) -------------------------------
  // Fluxo de eventos do Tutor: devolve os eventos completos e a sobra que ainda está chegando.
  function lerEventos(buffer) {
    const blocos = buffer.replace(/\r\n/g, '\n').split('\n\n');
    const sobra = blocos.pop();
    const eventos = [];
    for (const bloco of blocos) {
      let nome = 'message', dados = '';
      for (const linha of bloco.split('\n')) {
        if (linha.startsWith('event:')) nome = linha.slice(6).trim();
        else if (linha.startsWith('data:')) dados += linha.slice(5).trim();
      }
      if (dados) eventos.push({ nome, dados: JSON.parse(dados) });
    }
    return { eventos, sobra };
  }

  const sobre = (artigo) => {
    const quem = [artigo.autor, artigo.ano].filter(Boolean).join(', ');
    return `Estou estudando só este artigo: “${artigo.titulo}”${quem ? ` (${quem})` : ''}. `;
  };

  // O que vai ao Tutor em cada modo; null quando ainda não há o que mandar.
  function pedido(modo, artigo, anotacao, rascunho) {
    if (modo === 'escrever') return rascunho.trim() ? { modo: 'revisao', rascunho: rascunho.trim() } : null;
    if (!artigo) return null;
    return {
      modo: 'banca',
      rascunho: sobre(artigo)
        + 'Faça perguntas sobre ele, uma de cada vez, e espere a minha resposta.'
        + (anotacao.trim() ? `\n\nO que anotei, com as minhas palavras:\n${anotacao.trim()}` : ''),
    };
  }

  // SOS "Li e não guardei": as perguntas da IA vão como orientação anterior, e a resposta dele é contestada.
  function contestacao(artigo, perguntas, resposta) {
    return {
      modo: 'banca',
      rascunho: sobre(artigo) + 'Li e não guardei. Conteste a minha resposta: diga o que o artigo não sustenta, '
        + 'em que página eu confiro cada ponto, e termine com uma pergunta mais difícil.',
      historico_tutor: perguntas,
      resposta_aluno: resposta,
    };
  }
  // --- fim das regras ---------------------------------------------------------------------------

  const TUTOR = 'http://127.0.0.1:8000';
  const CHAVE_MODO = 'pandora_estudo_modo';
  const CHAVE_RASCUNHO = 'pandora_escrita_rascunho_v1';
  const $ = (id) => document.getElementById(id);
  const esc = (t) => String(t ?? '').replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
  const avisar = (msg) => window.pandoraToast?.(msg);
  const ler = (chave) => { try { return localStorage.getItem(chave); } catch (e) { return null; } };
  const gravar = (chave, valor) => { try { localStorage.setItem(chave, valor); } catch (e) { window.pandoraNaoGravou?.(); } };

  let modo = ler(CHAVE_MODO) === 'escrever' ? 'escrever' : 'ler';
  const conversas = { ler: null, escrever: null };     // uma conversa por modo: { sessao, pedido, html }
  let ocupado = false;

  // --- modos ------------------------------------------------------------------------------------
  function mudarModo(novo) {
    modo = novo;
    gravar(CHAVE_MODO, modo);
    mostrarModo();
  }
  function mostrarModo() {
    pane.dataset.modo = modo;
    pane.querySelectorAll('[data-estudo-modo]').forEach((b) => {
      const ativo = b.dataset.estudoModo === modo;
      b.classList.toggle('active', ativo);
      b.setAttribute('aria-pressed', String(ativo));
    });
    $('tutorTitulo').textContent = modo === 'ler' ? 'Extra: o Tutor me pergunta sobre o artigo' : '4. Conferir com o Tutor';
    $('tutorPedir').textContent = modo === 'ler' ? 'Pedir perguntas' : 'Conferir meu texto';
    mostrarConversa();
    if (modo === 'escrever') carregarPlano();
  }
  pane.querySelectorAll('[data-estudo-modo]').forEach((b) => { b.onclick = () => mudarModo(b.dataset.estudoModo); });
  window.pandoraEstudoModo = (novo) => { if (novo !== modo) mudarModo(novo); };

  // Explicar com o PDF fechado e escrever com as evidências fechadas.
  const fecharAoAbrir = (abre, fecha) => pane.addEventListener('click', (e) => {
    const passo = e.target.closest('summary')?.parentElement;
    if (passo?.id === abre && !passo.open && $(fecha)) $(fecha).open = false;
  });
  fecharAoAbrir('secNotas', 'secPdf');
  fecharAoAbrir('secRascunho', 'secPergunta');

  // --- evidências: guardadas em Ler, usadas em Escrever -----------------------------------------
  let artigoDaEvidencia = null;
  function mostrarEvidencia() {
    const a = window.pandoraFoco?.artigo();
    if (!a || a.codigo === artigoDaEvidencia) return;      // não apaga o que ele está preenchendo
    artigoDaEvidencia = a.codigo;
    window.pandoraEscrita.montar($('evidenciaLeitura'), String(a.codigo), a.titulo, true);
  }
  window.pandoraEscrita.montar($('evidenciasEscrita'), '', '', true);

  // --- rascunho ---------------------------------------------------------------------------------
  const pergunta = $('escPergunta'), texto = $('escTexto');
  try {
    const salvo = JSON.parse(ler(CHAVE_RASCUNHO)) || {};
    pergunta.value = salvo.pergunta || '';
    texto.value = salvo.texto || '';
  } catch (e) { /* rascunho ilegível: começa vazio */ }
  const salvarRascunho = () => gravar(CHAVE_RASCUNHO, JSON.stringify({ pergunta: pergunta.value, texto: texto.value }));
  pergunta.oninput = salvarRascunho;
  texto.oninput = salvarRascunho;
  $('escCopiar').onclick = async () => {
    if (!texto.value.trim()) { avisar('O parágrafo ainda está vazio.'); return; }
    try { await navigator.clipboard.writeText(texto.value); avisar('Copiado. Cole em Notas/Tese, no cofre.'); }
    catch (e) { avisar('Não foi possível copiar automaticamente.'); }
  };
  $('escNovo').onclick = () => {
    if ((pergunta.value || texto.value) && !confirm('Limpar a pergunta e o parágrafo? Copie antes o que quiser guardar.')) return;
    pergunta.value = '';
    texto.value = '';
    salvarRascunho();
    conversas.escrever = null;
    mostrarConversa();
  };

  // As perguntas do capítulo da vez vêm do Plano mestre, pelo Tutor ligado.
  let planoLido = false;
  async function carregarPlano() {
    if (planoLido || !pane.classList.contains('active')) return;
    planoLido = true;
    try {
      const r = await fetch(TUTOR + '/tutor/como-escrever', { signal: AbortSignal.timeout(4000), targetAddressSpace: 'loopback' });
      if (!r.ok) throw new Error(String(r.status));
      const capitulos = (await r.json()).capitulos || [];
      if (!capitulos.length) return;
      $('escPlano').innerHTML = capitulos.map((c) => `<p class="pn-m0"><strong>${esc(c.titulo)}</strong></p>
        <div class="pn-actions pn-wrap">${c.perguntas.map((p) => `<button type="button" class="pn-btn pn-btn-sm es-quebra" data-esc-pergunta="${esc(p)}">${esc(p)}</button>`).join('')}</div>`).join('');
      $('escAjuda').innerHTML = capitulos[0].paragrafo.map((p) => `<li><strong>${esc(p.nome)}:</strong> ${esc(p.pergunta)}</li>`).join('');
      $('escAjudaCaixa').hidden = false;
    } catch (e) { planoLido = false; }                      // Tutor desligado: tenta de novo depois
  }
  $('escPlano').onclick = (e) => {
    const b = e.target.closest('[data-esc-pergunta]');
    if (b) { pergunta.value = b.dataset.escPergunta; salvarRascunho(); }
  };

  // --- Tutor nesta tela -------------------------------------------------------------------------
  const saida = $('tutorSaida');

  // A resposta vem de um modelo: HTML vira texto, e link só se for de página.
  function formatar(md) {
    const t = document.createElement('template');
    t.innerHTML = window.pandoraMdHtml(String(md).replace(/&/g, '&amp;').replace(/</g, '&lt;'));
    t.content.querySelectorAll('img').forEach((i) => i.remove());
    t.content.querySelectorAll('a').forEach((a) => { if (!/^https?:/i.test(a.getAttribute('href') || '')) a.removeAttribute('href'); });
    return t.innerHTML;
  }
  const avisosHtml = (avisos) => (avisos?.length ? `<p class="pn-muted">${avisos.map((a) => '⚠ ' + esc(a)).join('<br>')}</p>` : '');

  function mostrarConversa() {
    const c = conversas[modo];
    saida.innerHTML = c ? c.html : '';
    $('tutorResponder').hidden = !(c && c.sessao);
  }

  async function perguntar(corpo) {
    if (ocupado) return;
    const daqui = modo;                                     // ele pode trocar de modo enquanto espera
    const conversa = { sessao: corpo.sessao_id || null, pedido: { modo: corpo.modo, rascunho: corpo.rascunho }, html: '' };
    conversas[daqui] = conversa;
    const pintar = (html) => { conversa.html = html; if (modo === daqui && conversas[daqui] === conversa) saida.innerHTML = html; };
    ocupado = true;
    $('tutorPedir').disabled = $('tutorEnviar').disabled = true;
    pintar('<p class="pn-muted">O Tutor está lendo…</p>');
    let acumulado = '', fim = false;
    const falhou = (motivo) => pintar(`<p role="alert">${acumulado ? 'Resposta incompleta. ' : ''}${esc(motivo)}</p>${acumulado ? formatar(acumulado) : ''}`);
    try {
      const r = await fetch(TUTOR + '/tese/pre-banca/stream', {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(corpo), targetAddressSpace: 'loopback',
      });
      if (!r.ok) { falhou((await r.json().catch(() => ({}))).detail || `O Tutor recusou o pedido (${r.status}).`); return; }
      const leitor = r.body.getReader(), dec = new TextDecoder();
      let buffer = '';
      while (!fim) {
        const { value, done } = await leitor.read();
        if (done) break;
        const lido = lerEventos(buffer + dec.decode(value, { stream: true }));
        buffer = lido.sobra;
        for (const ev of lido.eventos) {
          if (ev.dados.sessao_id) conversa.sessao = ev.dados.sessao_id;
          if (ev.nome === 'chunk') { acumulado += ev.dados.texto || ''; pintar(`<div style="white-space:pre-wrap">${esc(acumulado)}</div>`); }
          else if (ev.nome === 'done') { fim = true; acumulado = ev.dados.avaliacao || acumulado; pintar(avisosHtml(ev.dados.avisos) + formatar(acumulado)); }
          else if (ev.nome === 'error') { fim = true; falhou(ev.dados.detail || 'O Tutor falhou no meio da resposta.'); }
        }
      }
      if (!fim) falhou('A ligação com o Tutor caiu. Peça de novo.');
    } catch (e) {
      falhou('Não consegui falar com o Tutor. Ele só responde no computador, com o Tutor ligado (botão acima).');
    } finally {
      ocupado = false;
      $('tutorPedir').disabled = $('tutorEnviar').disabled = false;
      if (modo === daqui) $('tutorResponder').hidden = !conversa.sessao;
    }
  }

  $('tutorPedir').onclick = () => {
    const corpo = pedido(modo, window.pandoraFoco?.artigo(), $('ajComentEstudo')?.value || '', texto.value);
    if (!corpo) { avisar(modo === 'escrever' ? 'Escreva o parágrafo no passo 2 primeiro.' : 'Escolha um artigo primeiro.'); return; }
    perguntar(corpo);
  };
  window.pandoraContestar = (perguntas, resposta) => {       // leitura_comentada.js
    const artigo = window.pandoraFoco?.artigo();
    if (!artigo) return;
    if (ocupado) { avisar('O Tutor ainda está respondendo. Espere terminar.'); return; }
    window.pandoraEstudoModo('ler');
    $('secTutor').open = true;
    $('secTutor').scrollIntoView({ block: 'start' });
    perguntar(contestacao(artigo, perguntas, resposta));
  };
  $('tutorResponder').onsubmit = (e) => {
    e.preventDefault();
    const c = conversas[modo], resposta = $('tutorResposta').value.trim();
    if (!c || !resposta || ocupado) return;
    $('tutorResposta').value = '';
    // No modo Escrever vai o texto de agora: ele pode ter corrigido depois da primeira conferência.
    const atual = modo === 'escrever' ? pedido(modo, null, '', texto.value) : null;
    perguntar({ ...(atual || c.pedido), resposta_aluno: resposta, sessao_id: c.sessao });
  };

  document.addEventListener('pandora:foco', () => {
    conversas.ler = null;                                   // outro artigo, outra conversa
    mostrarEvidencia();
    if (modo === 'ler') mostrarConversa();
  });
  document.addEventListener('pandora:tutor-ligado', () => { if (modo === 'escrever') carregarPlano(); });
  mostrarEvidencia();
  mostrarModo();
})();
