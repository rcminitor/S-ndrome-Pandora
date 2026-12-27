/* Perguntas automáticas (aba Estudo): treino por botões, sem IA e sem digitar.
   Cada pergunta é uma seção de um fichamento do cofre; a resposta é copiada dela, só com o que cita página.
   O que ele marca ("Sei" / "Não sei") fica só neste navegador e decide quando a pergunta volta. */
(function () {
  'use strict';

  // --- regras (sem tela, testadas em tests/test_perguntas.py) ----------------------------------
  const TIPOS = [
    { id: 'objetivo', nome: 'Objetivo', secao: /^(Problema|Objetivo)/i,
      pergunta: 'Qual problema e qual objetivo os autores declaram?' },
    { id: 'metodo', nome: 'Método', secao: /^M[eé]todo/i,
      pergunta: 'Qual é o delineamento, a amostra e a análise?' },
    { id: 'resultados', nome: 'Resultados', secao: /^Resultados/i,
      pergunta: 'Quais são os principais resultados, com números?' },
    { id: 'conclusao', nome: 'Conclusão', secao: /^Conclus/i,
      pergunta: 'O que os autores concluem?' },
    { id: 'limitacoes', nome: 'Limitações', secao: /^Limita/i,
      pergunta: 'Que limitações os próprios autores apontam?' },
  ];
  const DIAS = [1, 7, 30, 90];   // cada "Sei" empurra a pergunta para o próximo intervalo

  // Só o que é do artigo e dá para conferir: sai o que o fichamento marca como interpretação ou conta
  // (dele ou da IA), e sem número de página a pergunta nem é criada.
  const DE_FORA = /(interpretação|leitura|inferência|proposta|tradução|conta|observação|ressalva) minha|(contas?|contagem|busca|leitura|soma|observação|ressalva) da IA\b|pela IA\b|é minha\b/i;

  function limpar(texto) {
    return texto.split(/\n\s*\n/)
      .filter((bloco) => !(bloco.trimStart().startsWith('>') && DE_FORA.test(bloco)))   // nota inteira
      .map((bloco) => bloco.split('\n').filter((linha) => !DE_FORA.test(linha)).join('\n'))
      .join('\n\n').trim();
  }

  function temPagina(texto) {
    return /\bpp?\.\s*\d/i.test(texto)
      || (/\|[^\n]*P[aá]g/i.test(texto) && /\|\s*\d[\d\s,;–-]*\|\s*$/m.test(texto));   // coluna "Página"
  }

  function montarPerguntas(fichamentos) {
    const lista = [];
    fichamentos.forEach((f) => {
      String(f.md || '').split(/^## +/m).slice(1).forEach((parte) => {
        const fim = parte.indexOf('\n');
        if (fim < 0) return;
        const titulo = parte.slice(0, fim).replace(/^\d+\.\s*/, '').trim();
        const resposta = limpar(parte.slice(fim + 1));
        const tipo = TIPOS.find((t) => t.secao.test(titulo));
        if (!tipo || !temPagina(resposta)) return;
        const id = `${f.codigo}:${tipo.id}`;
        if (lista.some((p) => p.id === id)) return;
        lista.push({ id, tipo: tipo.id, pergunta: tipo.pergunta, resposta,
          codigo: String(f.codigo), artigo: f.titulo, nucleo: String(f.nucleo || '') });
      });
    });
    return lista;
  }

  function somarDias(dia, n) {
    const d = new Date(`${dia}T12:00:00Z`);
    d.setUTCDate(d.getUTCDate() + n);
    return d.toISOString().slice(0, 10);
  }

  function marcar(anterior, sabia, hoje) {
    if (!sabia) return { nivel: 0, volta: hoje };
    const nivel = Math.min((anterior ? anterior.nivel : 0) + 1, DIAS.length);
    return { nivel, volta: somarDias(hoje, DIAS[nivel - 1]) };
  }

  // Primeiro as vencidas (inclui o que ele não sabia), depois as novas; o resto espera o dia.
  function fila(perguntas, notas, hoje, sortear = Math.random) {
    const embaralhar = (v) => v.map((p) => [sortear(), p]).sort((a, b) => a[0] - b[0]).map((x) => x[1]);
    const vencidas = perguntas.filter((p) => notas[p.id] && notas[p.id].volta <= hoje);
    const novas = perguntas.filter((p) => !notas[p.id]);
    return [...embaralhar(vencidas), ...embaralhar(novas)];
  }
  // --- fim das regras ---------------------------------------------------------------------------

  const box = document.getElementById('perguntasConteudo');
  if (!box) return;

  const CHAVE = 'pandora_perguntas_v1';
  const NUCLEOS = [['', 'Todos'], ['1', 'Núcleo 1'], ['2', 'Núcleo 2']];
  const esc = (t) => String(t ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

  let todas = [];
  let restantes = [];
  let notas = {};
  let nucleo = '';
  let tipo = '';
  let aberta = false;     // a resposta da pergunta atual está à mostra
  let sabidas = 0;
  let respondidas = 0;
  let desenhado = false;
  let pronto = false;     // perguntas já montadas

  function hoje() {
    const d = new Date();
    return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
  }

  function lerNotas() {
    try {
      const v = JSON.parse(localStorage.getItem(CHAVE));
      return v && typeof v === 'object' ? v : {};
    } catch (e) { return {}; }
  }

  function salvarNotas() {
    try { localStorage.setItem(CHAVE, JSON.stringify(notas)); }
    catch (e) { window.pandoraNaoGravou?.(); }
  }

  const leituraAtiva = () => (window.pandoraFoco ? window.pandoraFoco.artigo() : null);

  // Com uma leitura ativa, só as perguntas dela; o filtro de núcleo deixa de valer.
  function doFiltro() {
    const ativa = leituraAtiva();
    return todas.filter((p) => (ativa ? p.codigo === ativa.codigo : !nucleo || p.nucleo === nucleo) && (!tipo || p.tipo === tipo));
  }

  function vazio() {
    if (!leituraAtiva()) return 'Nenhuma pergunta para hoje com este filtro. Escolha outro botão acima ou volte amanhã.';
    const volta = doFiltro().map((p) => notas[p.id] && notas[p.id].volta).filter(Boolean).sort()[0];
    return volta
      ? `Você já respondeu as perguntas desta leitura. A próxima volta em ${volta.split('-').reverse().join('/')}.`
      : 'O fichamento desta leitura não tem trecho com página para virar pergunta neste filtro.';
  }

  function sortearFila() {
    restantes = fila(doFiltro(), notas, hoje());
    aberta = false;
  }

  const botao = (dado, valor, rotulo, ligado) =>
    `<button type="button" class="pn-btn pn-btn-sm${ligado ? ' pn-btn-primary' : ''}" data-${dado}="${esc(valor)}" aria-pressed="${ligado}">${esc(rotulo)}</button>`;

  function desenhar() {
    const p = restantes[0];
    const filtros = `
      ${leituraAtiva() ? '' : `<div class="pn-actions pn-wrap" role="group" aria-label="Núcleo">${NUCLEOS.map(([v, r]) => botao('pg-nucleo', v, r, nucleo === v)).join('')}</div>`}
      <div class="pn-actions pn-wrap" role="group" aria-label="Tipo de pergunta" style="margin-top:8px">${[['', 'Todas'], ...TIPOS.map((t) => [t.id, t.nome])].map(([v, r]) => botao('pg-tipo', v, r, tipo === v)).join('')}</div>
      <p class="pn-muted" style="margin:12px 0">Para hoje: <b>${restantes.length}</b> · nesta rodada você sabia <b>${sabidas}</b> de <b>${respondidas}</b></p>`;

    if (!p) {
      box.innerHTML = `<div class="content-card">${filtros}<p>${esc(vazio())}</p></div>`;
      return;
    }

    const resposta = !aberta ? `
      <div class="pn-actions pn-wrap">
        <button type="button" class="pn-btn pn-btn-primary" data-pg="mostrar">Mostrar resposta</button>
        <button type="button" class="pn-btn" data-pg="pular">Pular</button>
      </div>` : `
      <article class="fi-texto">${window.pandoraMdHtml ? window.pandoraMdHtml(p.resposta) : `<pre style="white-space:pre-wrap">${esc(p.resposta)}</pre>`}</article>
      <p class="pn-muted">Copiado do fichamento, sem IA respondendo. O fichamento pode ter erro: confira a página no PDF antes de citar.</p>
      <div class="pn-actions pn-wrap">
        <button type="button" class="pn-btn pn-btn-primary" data-pg="sei">Sei</button>
        <button type="button" class="pn-btn" data-pg="naosei">Não sei</button>
        <button type="button" class="pn-btn" data-pg="artigo">Abrir o artigo</button>
      </div>`;

    box.innerHTML = `<div class="content-card">${filtros}
      <p class="pn-muted pn-m0">#${esc(p.codigo)} — ${esc(p.artigo)}</p>
      <h3 class="card-title">${esc(p.pergunta)}</h3>
      ${resposta}</div>`;
  }

  async function iniciar() {
    box.innerHTML = '<p class="pn-muted">Montando as perguntas a partir dos fichamentos…</p>';
    try {
      await window.pandoraBaixarTextos('DADOS_FICHAMENTOS');
    } catch (erro) {
      desenhado = false;   // abrir de novo tenta outra vez
      box.innerHTML = `<p class="pn-muted">${esc(erro.message)}</p>`;
      return;
    }
    const lista = window.PANDORA_ACERVO.fichamentos().map((f) => {
      let local = null;
      try { local = localStorage.getItem('pandora_fich_' + f.codigo); } catch (e) { /* sem armazenamento */ }
      return local ? { ...f, md: local } : f;
    });
    todas = montarPerguntas(lista);
    notas = lerNotas();
    sortearFila();
    desenhar();
    pronto = true;
  }

  box.addEventListener('click', (e) => {
    const b = e.target.closest('button');
    if (!b) return;
    if (b.dataset.pgNucleo !== undefined) { nucleo = b.dataset.pgNucleo; sortearFila(); }
    else if (b.dataset.pgTipo !== undefined) { tipo = b.dataset.pgTipo; sortearFila(); }
    else if (b.dataset.pg === 'mostrar') aberta = true;
    else if (b.dataset.pg === 'pular') restantes.push(restantes.shift());
    else if (b.dataset.pg === 'artigo') { window.pandoraAbrirAjudante?.(restantes[0].codigo); return; }
    else if (b.dataset.pg === 'sei' || b.dataset.pg === 'naosei') {
      const p = restantes.shift();
      const sabia = b.dataset.pg === 'sei';
      notas[p.id] = marcar(notas[p.id], sabia, hoje());
      salvarNotas();
      respondidas += 1;
      if (sabia) sabidas += 1; else restantes.push(p);   // volta no fim da rodada
      aberta = false;
    } else return;
    desenhar();
  });

  function aoAbrir(modo) {
    if (modo !== 'perguntas') return;
    if (!desenhado) { desenhado = true; iniciar(); }
  }
  const secao = box.closest('details');                 // passo 3 da tela de estudo
  secao?.addEventListener('toggle', () => { if (secao.open) aoAbrir('perguntas'); });
  document.addEventListener('pandora:foco', () => {
    if (!pronto) return;
    sabidas = 0;
    respondidas = 0;
    sortearFila();
    desenhar();
  });
})();
