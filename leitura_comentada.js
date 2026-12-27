/* ==========================================================================
   Leitura comentada pela IA (aba Estudo, botão próprio) — para cada artigo do
   acervo, a IA leu o PDF inteiro e deixou: impressão, pontos principais com
   página, como usar e onde usar (Qualificação / Artigos 1–3 e a seção:
   introdução, revisão, metodologia, resultados, discussão, conclusão).

   É preparação de leitura, não texto da tese: os exemplos descrevem o uso.
   Os dados vêm de dados_leitura_comentada.js (gerado por
   painel_local/leitura_comentada.py a partir dos JSON do cofre). O guia de
   leitura (leitura.js) não é alterado por este arquivo.
   ========================================================================== */
(function () {
  'use strict';

  const box = document.getElementById('comentadaConteudo');
  if (!box) return;

  const GUIA = (window.DADOS_LEITURA && Array.isArray(window.DADOS_LEITURA.pdfs)) ? window.DADOS_LEITURA.pdfs : [];
  let DADOS, ITENS, SECOES, TOTAL;
  function usar(dados) {
    DADOS = dados && typeof dados === 'object' ? dados : {};
    ITENS = Array.isArray(DADOS.itens) ? DADOS.itens : [];
    SECOES = Array.isArray(DADOS.secoes) ? DADOS.secoes : [];
    TOTAL = DADOS.total_acervo || GUIA.length;
  }
  usar(window.DADOS_LEITURA_COMENTADA);
  // Releituras pedidas pelo Romulo (dados_releituras.js): só o que é novo, por código.
  const RELEITURAS = new Map(((window.DADOS_RELEITURAS && window.DADOS_RELEITURAS.itens) || []).map((r) => [String(r.codigo), r]));

  const DESTINO_ROTULO = { Q: 'Qualificação', A1: 'Artigo 1', A2: 'Artigo 2', A3: 'Artigo 3' };
  const GRUPO_ORDEM = { A: 1, B: 2, C: 3, D: 4 };
  const RELEV_ORDEM = { alta: 1, 'média': 2, baixa: 3 };

  const filtro = { destino: 'todos', secao: 'todas', relevancia: 'todas', grupo: 'todos', busca: '' };

  const esc = (t) => String(t ?? '').replace(/[&<>"']/g, (c) => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
  }[c]));
  const norm = (s) => String(s || '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();
  const dataBR = (iso) => { const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(iso || '')); return m ? `${m[3]}/${m[2]}/${m[1]}` : ''; };
  const avisar = (msg) => { if (typeof window.pandoraToast === 'function') window.pandoraToast(msg); };

  const leituraAtiva = () => (window.pandoraFoco ? window.pandoraFoco.artigo() : null);

  function usosVisiveis(item) {
    if (leituraAtiva()) return item.onde_usar || [];
    return (item.onde_usar || []).filter((u) =>
      (filtro.destino === 'todos' || u.destino === filtro.destino)
      && (filtro.secao === 'todas' || u.secao === filtro.secao));
  }

  function passa(item) {
    if (filtro.relevancia !== 'todas' && item.relevancia !== filtro.relevancia) return false;
    if (filtro.grupo !== 'todos' && item.grupo !== filtro.grupo) return false;
    if ((filtro.destino !== 'todos' || filtro.secao !== 'todas') && !usosVisiveis(item).length) return false;
    if (filtro.busca) {
      const alvo = norm([item.codigo, item.referencia_curta, item.titulo, item.impressao,
        (item.pontos_principais || []).map((p) => p.ponto).join(' '),
        ((RELEITURAS.get(String(item.codigo)) || {}).achados || []).map((a) => a.texto).join(' ')].join(' '));
      if (!norm(filtro.busca).split(/\s+/).every((w) => alvo.includes(w))) return false;
    }
    return true;
  }

  function pagBtn(item, p) {
    if (!p) return '';
    return `<button type="button" class="lc-pag" data-lc-arquivo="${esc(item.arquivo)}" data-lc-pagina="${esc(p)}" title="Abrir o PDF na página ${esc(p)}">p. ${esc(p)}</button>`;
  }

  function lista(titulo, valores, classe) {
    if (!valores || !valores.length) return '';
    return `<h4 class="lc-sub ${classe || ''}">${esc(titulo)}</h4><ul class="lc-lista">${valores.map((v) => `<li>${esc(v)}</li>`).join('')}</ul>`;
  }

  function releitura(item) {
    const r = RELEITURAS.get(String(item.codigo));
    if (!r) return '';
    const achados = (r.achados || []).map((a) => `<li>${esc(a.texto)} ${pagBtn(item, a.pagina_pdf)}${a.pagina_impressa ? ` <span class="pn-muted">(p. ${esc(a.pagina_impressa)} impressa)</span>` : ''}</li>`).join('');
    return `<h4 class="lc-sub">Releitura em ${esc(dataBR(r.data))}: o que há de novo</h4>
          <p class="pn-muted">${esc(r.agente)} · ${r.fonte_lida ? `leu o ${esc(r.fonte_lida)}; as páginas abaixo são as do PDF da revista, pelo fichamento` : `páginas ${esc(r.paginas_pdf_lidas)} do PDF`} (${esc(r.mapa_paginas)}). Avaliação da IA; confira no PDF antes de citar.</p>
          <ul class="lc-lista">${achados}</ul>
          ${lista('NÃO CONFIRMADO na releitura', r.nao_confirmado, 'lc-alerta')}`;
  }

  function cartao(item) {
    const usos = usosVisiveis(item);
    const filtrando = !leituraAtiva() && (filtro.destino !== 'todos' || filtro.secao !== 'todas');
    const pontos = (item.pontos_principais || []).map((p) => `<li>${esc(p.ponto)} ${pagBtn(item, p.pagina_pdf)}${p.pagina_impressa ? ` <span class="pn-muted">(p. ${esc(p.pagina_impressa)} impressa)</span>` : ''}</li>`).join('');
    const linhasUso = usos.map((u) => `
      <tr>
        <td><span class="leitura-dest-pill">${esc(DESTINO_ROTULO[u.destino] || u.destino)}</span></td>
        <td>${esc(u.secao)}</td>
        <td>${esc(u.para_que)}</td>
        <td>${esc(u.exemplo)}</td>
        <td>${(u.paginas_pdf || []).map((p) => pagBtn(item, p)).join(' ')}</td>
      </tr>`).join('');
    return `
      <details class="content-card leitura-recolhivel lc-cartao" data-lc-codigo="${esc(item.codigo)}">
        <summary class="leitura-recolhivel-sum lc-sum">
          <span class="leitura-codigo">${esc(item.codigo)}</span>
          <span class="lc-ref"><strong>${esc(item.referencia_curta)}</strong> — ${esc(item.titulo)}</span>
          <span class="leitura-meta-pill lc-rel lc-rel-${esc(norm(item.relevancia))}">relevância ${esc(item.relevancia)}</span>
          <span class="leitura-meta-pill">${item.grupo ? `grupo ${esc(item.grupo)}` : 'fora do guia'}</span>
          ${item.lido_por_ia ? `<span class="leitura-meta-pill" title="${esc(item.lido_por_ia.agente || '')}">lido por IA em ${esc(dataBR(item.lido_por_ia.data))}</span>` : ''}
          ${RELEITURAS.has(String(item.codigo)) ? `<span class="leitura-meta-pill">relido por IA em ${esc(dataBR(RELEITURAS.get(String(item.codigo)).data))}</span>` : ''}
        </summary>
        <div class="leitura-recolhivel-corpo lc-corpo">
          <p class="pn-muted">${esc(item.tipo_estudo || '')}${item.paginas_pdf ? ` · ${esc(item.paginas_pdf)} páginas` : ''}${item.mapa_paginas ? ` · ${esc(item.mapa_paginas)}` : ''}</p>
          <h4 class="lc-sub">Impressão</h4>
          <p>${esc(item.impressao)}</p>
          <h4 class="lc-sub">Pontos principais</h4>
          <ul class="lc-lista">${pontos}</ul>
          ${lista('Como usar', item.como_usar)}
          <h4 class="lc-sub">Onde usar${filtrando ? ' <span class="pn-muted">(só os usos do filtro)</span>' : ''}</h4>
          <div class="pn-table-wrap"><table class="week-table lc-tabela">
            <thead><tr><th>Destino</th><th>Seção</th><th>Para quê</th><th>Exemplo de uso</th><th>Páginas</th></tr></thead>
            <tbody>${linhasUso}</tbody>
          </table></div>
          ${item.conferencia_visual ? lista(`Conferência visual (${dataBR(item.conferencia_visual.data)}) — páginas ${item.conferencia_visual.paginas_pdf_examinadas}`, [...(item.conferencia_visual.achados || []), ...(item.conferencia_visual.nao_examinado ? ['NÃO EXAMINADO: ' + item.conferencia_visual.nao_examinado] : [])]) : ''}
          ${releitura(item)}
          ${lista('Cuidados', item.cuidados)}
          ${lista('Dialoga com', item.dialoga_com)}
          ${lista('Divergências com o fichamento', item.divergencias_fichamento, 'lc-alerta')}
          ${lista('NÃO CONFIRMADO', item.nao_confirmado, 'lc-alerta')}
          ${item.observacoes ? `<p class="pn-muted">${esc(item.observacoes)}</p>` : ''}
        </div>
      </details>`;
  }

  function pills(nome, atual, opcoes) {
    return `<div class="pill-filters" role="group" aria-label="Filtrar por ${esc(nome)}">${opcoes.map(([id, rot]) =>
      `<button type="button" class="filter-pill ${atual === id ? 'active' : ''}" data-lc-filtro="${esc(nome)}" data-lc-valor="${esc(id)}" aria-pressed="${atual === id}">${esc(rot)}</button>`).join('')}</div>`;
  }

  function render() {
    const ativa = leituraAtiva();
    if (ativa) {
      const item = ITENS.find((i) => String(i.codigo) === ativa.codigo);
      box.innerHTML = item
        ? `<p class="pn-muted">Material de preparação feito pela IA. O texto é seu; antes de citar, confira no PDF.</p>${cartao(item)}`
        : '<div class="content-card"><p>Este artigo ainda não tem leitura comentada pela IA.</p></div>';
      const d = box.querySelector('details[data-lc-codigo]');
      if (d) d.open = true;
      return;
    }
    const lidos = new Set(ITENS.map((i) => String(i.codigo)));
    const faltam = GUIA.filter((p) => !lidos.has(String(p.codigo)));
    const mostrados = ITENS.filter(passa).sort((a, b) =>
      (GRUPO_ORDEM[a.grupo] || 9) - (GRUPO_ORDEM[b.grupo] || 9)
      || (RELEV_ORDEM[a.relevancia] || 9) - (RELEV_ORDEM[b.relevancia] || 9)
      || String(a.referencia_curta).localeCompare(String(b.referencia_curta), 'pt-BR'));
    const focoId = document.activeElement && document.activeElement.id;
    const abertos = new Set([...box.querySelectorAll('details[open][data-lc-codigo]')].map((d) => d.dataset.lcCodigo));

    box.innerHTML = `
      <section class="content-card pn-sec pn-sec-indigo">
        <div class="pn-card-head"><h3 class="card-title">Leitura comentada pela IA</h3>
          <span class="pn-muted">${ITENS.length} de ${TOTAL} artigos lidos${DADOS.atualizado ? ` · atualizado em ${esc(String(DADOS.atualizado).replace('T', ' '))}` : ''}</span></div>
        <p>A IA leu o PDF inteiro de cada artigo e deixou a impressão, os pontos principais com página, como usar e onde usar: em qual trabalho (Qualificação ou Artigos 1 a 3) e em qual seção.</p>
        <p class="pn-muted">É material de preparação. Os exemplos descrevem o uso; o texto é seu. Antes de citar, confira no PDF: as páginas abrem o PDF quando o painel do PC está ligado.</p>
      </section>
      <section class="filter-bar leitura-filtros" aria-label="Filtros da leitura comentada">
        <div class="search-box">
          <span class="search-icon" aria-hidden="true"><svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/></svg></span>
          <input type="text" class="search-input" id="lcBusca" value="${esc(filtro.busca)}" placeholder="Buscar por autor, título ou assunto..." aria-label="Buscar na leitura comentada">
        </div>
        <div class="leitura-filtro-linha"><span class="leitura-filtro-rotulo">Destino:</span>
          ${pills('destino', filtro.destino, [['todos', 'Todos'], ...Object.entries(DESTINO_ROTULO)])}</div>
        <div class="leitura-filtro-linha"><span class="leitura-filtro-rotulo">Seção:</span>
          ${pills('secao', filtro.secao, [['todas', 'Todas'], ...SECOES.map((s) => [s, s])])}</div>
        <div class="leitura-filtro-linha"><span class="leitura-filtro-rotulo">Relevância:</span>
          ${pills('relevancia', filtro.relevancia, [['todas', 'Todas'], ['alta', 'Alta'], ['média', 'Média'], ['baixa', 'Baixa']])}</div>
        <div class="leitura-filtro-linha"><span class="leitura-filtro-rotulo">Grupo:</span>
          ${pills('grupo', filtro.grupo, [['todos', 'Todos'], ['A', 'A'], ['B', 'B'], ['C', 'C'], ['D', 'D']])}</div>
        <div class="results-info"><span>${mostrados.length} artigo(s) mostrados</span></div>
      </section>
      <section aria-label="Artigos comentados">
        ${mostrados.length ? mostrados.map(cartao).join('') : '<div class="content-card"><p class="pn-muted">Nenhum artigo comentado corresponde aos filtros.</p></div>'}
      </section>
      ${faltam.length ? `
        <details class="content-card leitura-recolhivel">
          <summary class="leitura-recolhivel-sum">Ainda sem leitura comentada (${faltam.length})</summary>
          <div class="leitura-recolhivel-corpo"><ul class="lc-lista">${faltam.map((p) => `<li><span class="leitura-codigo">${esc(p.codigo)}</span> ${esc(p.autor)} (${esc(p.ano)}) — ${esc(p.titulo)}</li>`).join('')}</ul></div>
        </details>` : ''}
    `;
    box.querySelectorAll('details[data-lc-codigo]').forEach((d) => { if (abertos.has(d.dataset.lcCodigo)) d.open = true; });
    if (focoId) {
      const el = document.getElementById(focoId);
      if (el) { el.focus(); if (el.setSelectionRange) el.setSelectionRange(el.value.length, el.value.length); }
    }
  }

  async function abrirPdf(arquivo, pagina) {
    const pg = Number(pagina) > 0 ? Number(pagina) : 1;
    const ligado = typeof window.painelLocalLigado === 'function' ? await window.painelLocalLigado() : false;
    if (!ligado) {
      const item = GUIA.find((p) => p.arquivo === arquivo);
      const pub = typeof window.linkPublicoDoPdf === 'function' ? window.linkPublicoDoPdf(arquivo, item && item.titulo) : null;
      avisar(`O PDF fica só no seu cofre. Ligue o Painel de Estudo no PC para abrir direto na p. ${pg}.${pub ? ' Abrindo a referência pública.' : ''}`);
      if (pub && pub.url) window.open(pub.url, '_blank', 'noopener');
      return;
    }
    if (window.pandoraPaginaNoTutor && window.pandoraPaginaNoTutor(arquivo, pg)) return;   // leitura ativa: abre no Ajudante
    if (typeof window.cofreUrl === 'function') window.open(`${window.cofreUrl(arquivo)}#page=${pg}`, '_blank', 'noopener');
  }

  // No site publicado os textos são baixados aqui, na primeira vez que a pessoa abre esta tela.
  async function mostrar() {
    if (DADOS.textos) box.innerHTML = '<div class="content-card"><p class="pn-muted" role="status">Baixando a leitura comentada…</p></div>';
    try {
      usar(await window.pandoraBaixarTextos('DADOS_LEITURA_COMENTADA'));
      pronto = true;
      render();
    } catch (erro) {
      box.innerHTML = `<div class="content-card"><p role="alert">${esc(erro.message)}</p><button type="button" class="pn-btn" data-lc-tentar>Tentar de novo</button></div>`;
    }
  }

  box.addEventListener('click', (e) => {
    if (e.target.closest('[data-lc-tentar]')) { mostrar(); return; }
    const f = e.target.closest('[data-lc-filtro]');
    if (f) { filtro[f.dataset.lcFiltro] = f.dataset.lcValor; render(); return; }
    const p = e.target.closest('[data-lc-pagina]');
    if (p) { e.preventDefault(); abrirPdf(p.dataset.lcArquivo, p.dataset.lcPagina); }
  });
  box.addEventListener('input', (e) => {
    if (e.target.id === 'lcBusca') { filtro.busca = e.target.value; render(); }
  });

  const badge = document.getElementById('comentadaCount');
  if (badge) badge.textContent = String(ITENS.length);

  // São quase 200 artigos com tabelas: só desenha quando a pessoa abre este botão do Estudo.
  let desenhado = false;
  let pronto = false;     // textos já baixados
  const desenhar = () => { if (!desenhado) { desenhado = true; mostrar(); } };
  document.addEventListener('pandora:estudo-ver', (e) => { if (e.detail === 'comentada') desenhar(); });
  document.addEventListener('pandora:foco', () => { if (pronto) render(); });
  if (!box.closest('[hidden]')) desenhar();
})();
