/* ==========================================================================
   Guia de leitura (dentro da aba Estudo; antes era a aba "Leitura") — ordem
   sugerida, páginas por tema, referências/lacunas e a marcação do Romulo.
   O grupo (A ler inteiro, B trechos, C consulta, D fora do foco) é só
   orientação. Quem decide o que leu é ele: não li / li uma parte (páginas) /
   li inteiro. A marcação fica no cofre, pelo painel do PC (/api/leitura/marcar);
   sem o painel, o guia mostra a última marcação publicada (dados_leituras.js).
   Os metadados vêm de dados_leitura.js (público, sem trechos de artigos).
   Os começos de parágrafos e a abertura de PDF na página só aparecem quando
   o Painel de Estudo local está ligado (/api/ping → /api/leitura/trechos).
   ========================================================================== */
(function () {
  'use strict';

  const box = document.getElementById('leituraConteudo');
  if (!box) return;

  const DADOS = (window.DADOS_LEITURA && typeof window.DADOS_LEITURA === 'object')
    ? window.DADOS_LEITURA
    : { temas: [], destinos: [], pdfs: [], referencias_faltantes: [], lacunas: [] };

  const PDFS = Array.isArray(DADOS.pdfs) ? DADOS.pdfs : [];
  const TEMAS = Array.isArray(DADOS.temas) ? DADOS.temas : [];
  const DESTINOS = Array.isArray(DADOS.destinos) ? DADOS.destinos : [];
  const REFS_FALTANTES = Array.isArray(DADOS.referencias_faltantes) ? DADOS.referencias_faltantes : [];
  const LACUNAS = Array.isArray(DADOS.lacunas) ? DADOS.lacunas : [];
  const POR_DESTINO = Array.isArray(DADOS.por_destino) ? DADOS.por_destino : [];
  const RESUMO = DADOS.resumo && typeof DADOS.resumo === 'object' ? DADOS.resumo : { grupos: [], lacunas: '' };

  const TEMA_NOME = Object.fromEntries(TEMAS.map((t) => [t.id, t.nome]));
  const DESTINO_ROTULO = {
    Q: 'Qualificação',
    A1: 'Artigo 1',
    A2: 'Artigo 2',
    A3: 'Artigo 3',
  };
  const DESTINO_NOME = Object.fromEntries(DESTINOS.map((d) => [d.id, d.nome]));
  const GRUPO_LABEL = {
    A: 'A — ler inteiro',
    B: 'B — ler trechos',
    C: 'C — consulta',
    D: 'D — fora do foco',
  };
  const GRUPO_ORDEM = { A: 1, B: 2, C: 3, D: 4 };
  const ESTADOS_VALIDOS = new Set(['nao_lido', 'lendo', 'lido']);   // marcação antiga, só no navegador
  const ROTULO_MARCA = { nao_lido: 'Não li', parte: 'Li uma parte', inteiro: 'Li inteiro' };
  const CLASSE_MARCA = { nao_lido: 'nao_lido', parte: 'lendo', inteiro: 'lido' };   // classes do painel.css
  const CHAVE_MIGRADO = 'leitura:marcacao-levada-ao-cofre';

  let visaoDestino = (POR_DESTINO[0] && POR_DESTINO[0].destino) || 'Q';
  let filtroDestino = 'todos';
  let filtroGrupo = 'todos';
  let filtroTema = 'todos';
  let buscaTexto = '';

  let painelLigado = false;
  let painelVerificado = false;
  let trechosLocais = {}; // chave -> [{indice, trecho, ...}]
  let marcasCofre = null; // nome do PDF (minúsculo, sem .pdf) -> {estado, paginas_lidas, data}; vem do painel do PC

  // Sem o painel: a última marcação publicada pelo próprio painel (dados_leituras.js, sem notas).
  const marcasPublicas = {};
  (Array.isArray(window.DADOS_LEITURAS) ? window.DADOS_LEITURAS : [])
    .filter((l) => l.eu_li)
    .sort((a, b) => String(a.eu_li).localeCompare(String(b.eu_li)))      // a mais recente prevalece
    .forEach((l) => {
      const m = { estado: l.eu_li_estado === 'parte' ? 'parte' : 'inteiro', paginas_lidas: l.eu_li_paginas || '', data: l.eu_li };
      if (l.pdf) marcasPublicas[String(l.pdf).toLowerCase()] = m;
      if (l.codigo) marcasPublicas[`#${l.codigo}`] = m;
    });

  const esc = (t) => String(t ?? '').replace(/[&<>"']/g, (c) => ({
    '&': '&amp;',
    '<': '&lt;',
    '>': '&gt;',
    '"': '&quot;',
    "'": '&#39;',
  }[c]));

  const normalizar = (s) => String(s || '')
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .toLowerCase();

  function avisar(msg, ms) {
    if (typeof window.pandoraToast === 'function') {
      window.pandoraToast(msg, ms);
    } else {
      console.info('[Leitura]', msg);
    }
  }

  const nomePdf = (item) => String(item.arquivo || '').split(/[\\/]/).pop().replace(/\.pdf$/i, '').toLowerCase();

  function marcaDe(item) {
    const fonte = painelLigado && marcasCofre ? marcasCofre : marcasPublicas;
    // pelo nome do arquivo ou pelo código da fonte (uma cópia com outro nome é o mesmo artigo)
    const m = fonte[nomePdf(item)] || (item.codigo ? fonte[`#${item.codigo}`] : null);
    return m && ROTULO_MARCA[m.estado] ? m : { estado: 'nao_lido', paginas_lidas: '' };
  }

  function chaveStorage(item) {
    const id = (item.codigo && String(item.codigo).trim()) || item.chave;
    return `leitura:${id}`;
  }

  function lerProgresso(item) {
    const padrao = { estado: 'nao_lido', marcados: [] };
    try {
      const bruto = localStorage.getItem(chaveStorage(item));
      if (!bruto) return padrao;
      const obj = JSON.parse(bruto);
      if (!obj || typeof obj !== 'object') return padrao;
      const estado = ESTADOS_VALIDOS.has(obj.estado) ? obj.estado : 'nao_lido';
      const marcados = Array.isArray(obj.marcados)
        ? [...new Set(obj.marcados.map(Number).filter((n) => Number.isInteger(n) && n >= 0))]
        : [];
      return { estado, marcados };
    } catch (e) {
      return padrao;
    }
  }

  function salvarProgresso(item, estado, marcados) {
    const limpo = {
      estado: ESTADOS_VALIDOS.has(estado) ? estado : 'nao_lido',
      marcados: [...new Set((marcados || []).map(Number).filter((n) => Number.isInteger(n) && n >= 0))].sort((a, b) => a - b),
    };
    try {
      localStorage.setItem(chaveStorage(item), JSON.stringify(limpo));
    } catch (e) { window.pandoraNaoGravou?.(); }
  }

  function exportarProgressoJson() {
    const registros = {};
    PDFS.forEach((item) => {
      const p = lerProgresso(item);
      if (p.estado !== 'nao_lido' || p.marcados.length > 0) {
        registros[chaveStorage(item)] = p;
      }
    });
    const payload = {
      formato: 'pandora-leitura-v1',
      exportado_em: new Date().toISOString(),
      itens: registros,
    };
    const blob = new Blob([JSON.stringify(payload, null, 2)], { type: 'application/json;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `progresso-leitura-pandora-${new Date().toISOString().slice(0, 10)}.json`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
    avisar(`Progresso exportado (${Object.keys(registros).length} artigo(s) com marcação).`);
  }

  function importarProgressoJson(texto) {
    let dados;
    try {
      dados = JSON.parse(texto);
    } catch (e) {
      avisar('Arquivo JSON inválido.');
      return;
    }
    const origem = (dados && typeof dados === 'object' && dados.itens && typeof dados.itens === 'object')
      ? dados.itens
      : dados;
    if (!origem || typeof origem !== 'object' || Array.isArray(origem)) {
      avisar('Formato de arquivo de progresso não reconhecido.');
      return;
    }
    const chavesValidas = new Map(PDFS.map((item) => [chaveStorage(item), item]));
    let importados = 0;
    Object.entries(origem).forEach(([chave, valor]) => {
      const k = chave.startsWith('leitura:') ? chave : `leitura:${chave}`;
      const item = chavesValidas.get(k);
      if (!item || !valor || typeof valor !== 'object') return;
      const estado = ESTADOS_VALIDOS.has(valor.estado) ? valor.estado : 'nao_lido';
      const marcados = Array.isArray(valor.marcados) ? valor.marcados : [];
      salvarProgresso(item, estado, marcados);
      importados += 1;
    });
    renderTudo();
    avisar(`Progresso importado (${importados} registro(s) atualizado(s)).`);
  }

  function basePainelLocal() {
    return window.PAINEL_LOCAL_URL || 'http://127.0.0.1:8765';
  }

  async function checarPainelECarregarTrechos(forcar) {
    if (painelVerificado && !forcar) return;
    painelVerificado = true;
    const pingFn = typeof window.painelLocalLigado === 'function'
      ? window.painelLocalLigado
      : async () => {
        try {
          const r = await fetch(`${basePainelLocal()}/api/ping`, { signal: AbortSignal.timeout(1500) });
          return r.ok;
        } catch (e) { return false; }
      };

    painelLigado = await pingFn();
    if (painelLigado) {
      await carregarMarcas();
      try {
        const resp = await fetch(`${basePainelLocal()}/api/leitura/trechos`, { signal: AbortSignal.timeout(3000) });
        if (resp.ok) {
          const json = await resp.json();
          if (json && json.ok && json.trechos && typeof json.trechos === 'object') {
            trechosLocais = json.trechos;
          }
        }
      } catch (e) {
        trechosLocais = {};
      }
    } else {
      trechosLocais = {};
      marcasCofre = null;
    }
    renderTudo();
    levarMarcacaoAntigaAoCofre();
  }

  async function abrirPdfNaPagina(arquivo, pagina) {
    const pg = Number(pagina) > 0 ? Number(pagina) : 1;
    const pingFn = typeof window.painelLocalLigado === 'function'
      ? window.painelLocalLigado
      : async () => false;
    const ligadoAgora = await pingFn();
    painelLigado = ligadoAgora;
    if (!ligadoAgora) {
      // Mesmo comportamento do resto do site: o PDF fica só no cofre; sem o painel, abre o DOI ou a busca do título.
      const pub = typeof window.linkPublicoDoPdf === 'function' ? window.linkPublicoDoPdf(arquivo) : null;
      avisar(`Painel de Estudo desligado.${pub ? ` Abrindo o PDF pelo seu Drive: vá até a p. ${pg}.` : ' Ligue-o no PC para abrir o PDF.'}`);
      if (pub && pub.url) window.open(pub.url, '_blank', 'noopener');
      return;
    }
    if (window.pandoraPaginaNoTutor && window.pandoraPaginaNoTutor(arquivo, pg)) return;   // leitura ativa: abre no Ajudante
    const urlBase = typeof window.cofreUrl === 'function'
      ? window.cofreUrl(arquivo)
      : `${basePainelLocal()}/pdf?id=${encodeURIComponent('acervo:' + String(arquivo).replace(/\\/g, '/').replace(/^PDF\//, ''))}`;
    const url = `${urlBase}#page=${pg}`;
    window.open(url, '_blank', 'noopener');
  }

  function abrirFichamento(item) {
    if (!item.fichamento) return;
    if (item.codigo && typeof window.abrirEditorFichamento === 'function') {
      const codigosAcervo = new Set(
        (window.PANDORA_ACERVO ? window.PANDORA_ACERVO.inventario() : (window.DADOS_INVENTARIO || []))
          .map((a) => String(a.codigo))
      );
      if (codigosAcervo.has(String(item.codigo))) {
        window.abrirEditorFichamento(item.codigo, item.titulo);
        return;
      }
    }
    if (typeof window.pandoraIrPara === 'function') {
      window.pandoraIrPara('tab-fichamentos');
      avisar(`Fichamento no cofre: ${item.fichamento}`);
    } else {
      avisar(`Fichamento: ${item.fichamento}`);
    }
  }

  function formatarCitacao(item) {
    const autor = item.autor || '(?)';
    const ano = item.ano || '?';
    return autor === '(?)' ? '(?)' : `${autor} (${ano})`;
  }

  function formatarPagina(pg) {
    return pg.impressa ? `p. ${pg.pdf} (impr. ${pg.impressa})` : `p. ${pg.pdf}`;
  }

  function primeiraPaginaSugerida(item) {
    if (item.paragrafos && item.paragrafos.length > 0) return item.paragrafos[0].pdf;
    if (item.paginas_por_tema && item.paginas_por_tema.length > 0) {
      const pags = item.paginas_por_tema[0].paginas;
      if (pags && pags.length > 0) return pags[0].pdf;
    }
    return 1;
  }

  function itemPassaFiltros(item, ignorarGrupo) {
    if (!ignorarGrupo && filtroGrupo !== 'todos' && item.grupo !== filtroGrupo) return false;
    if (filtroDestino !== 'todos' && !(item.destinos || []).includes(filtroDestino)) return false;
    if (filtroTema !== 'todos') {
      const temNoTema = (item.paginas_por_tema || []).some((pt) => pt.tema === filtroTema)
        || (item.paragrafos || []).some((p) => (p.temas || []).includes(filtroTema));
      if (!temNoTema) return false;
    }
    if (buscaTexto.trim()) {
      const q = normalizar(buscaTexto.trim());
      const alvo = normalizar(`${item.autor} ${item.ano} ${item.titulo} ${item.codigo}`);
      if (!alvo.includes(q)) return false;
    }
    return true;
  }

  function contadores() {
    const c = { A: 0, B: 0, C: 0, D: 0, inteiro: 0, parte: 0 };
    PDFS.forEach((item) => {
      if (c[item.grupo] != null) c[item.grupo] += 1;
      const m = marcaDe(item);
      if (c[m.estado] != null) c[m.estado] += 1;
    });
    return c;
  }

  function renderTopo(c) {
    return `
      <div class="leitura-aviso-fixo" role="note">
        <strong>Aviso de paginação:</strong> Página = página do PDF; a impressa foi detectada automaticamente: confira no PDF antes de citar.
      </div>

      <div class="leitura-status-local ${painelLigado ? 'is-on' : 'is-off'}" role="status">
        <div>
          ${painelLigado
            ? '<strong>Painel de Estudo local ligado:</strong> trechos iniciais dos parágrafos carregados do cofre, abertura do PDF na página e marcação de leitura gravada no cofre.'
            : '<strong>Painel de Estudo local desligado:</strong> mostrando as páginas, os temas e a última marcação publicada. Ligue o Painel de Estudo no PC para marcar a leitura, ver o começo de cada parágrafo e abrir o PDF na página.'}
        </div>
        <button type="button" class="pn-btn pn-btn-sm" id="leituraReconectar" aria-label="Verificar conexão com o Painel de Estudo local">
          ${painelLigado ? 'Atualizar trechos' : 'Tentar conectar'}
        </button>
      </div>

      <div class="leitura-kpis" aria-label="Contadores de leitura">
        <div class="leitura-kpi">
          <span class="leitura-kpi-num">${c.A}</span>
          <span class="leitura-kpi-label">Ler inteiro (A)</span>
        </div>
        <div class="leitura-kpi">
          <span class="leitura-kpi-num">${c.B}</span>
          <span class="leitura-kpi-label">Ler trechos (B)</span>
        </div>
        <div class="leitura-kpi">
          <span class="leitura-kpi-num">${c.C}</span>
          <span class="leitura-kpi-label">Consulta (C)</span>
        </div>
        <div class="leitura-kpi">
          <span class="leitura-kpi-num">${c.D}</span>
          <span class="leitura-kpi-label">Fora do foco (D)</span>
        </div>
        <div class="leitura-kpi leitura-kpi-destaque">
          <span class="leitura-kpi-num" id="leituraKpiLidos">${c.inteiro} <small>/ ${PDFS.length}</small></span>
          <span class="leitura-kpi-label">Li inteiro (${c.parte} em parte)</span>
        </div>
      </div>

      <div class="leitura-progresso-acoes">
        <span class="pn-muted">O grupo é só orientação; você marca se leu inteiro, uma parte ou nada. A marcação vai para a nota do artigo no cofre (precisa do painel do PC ligado). As caixinhas de parágrafo ficam neste navegador.</span>
        <div class="pn-actions pn-wrap">
          <button type="button" class="pn-btn pn-btn-sm" id="leituraExportarBtn" aria-label="Exportar progresso de leitura em JSON">Exportar parágrafos marcados (JSON)</button>
          <button type="button" class="pn-btn pn-btn-sm" id="leituraImportarBtn" aria-label="Importar progresso de leitura de um arquivo JSON">Importar parágrafos marcados (JSON)</button>
          <input type="file" id="leituraImportarInput" accept="application/json,.json" hidden aria-label="Selecionar arquivo JSON de progresso">
        </div>
      </div>
    `;
  }

  // Por destino (seção 3 da nota): para cada trabalho — qualificação e os três artigos, com a revista —
  // o que ler inteiro, o que ler só em trechos (com os temas e páginas daquele trabalho) e, pela ficha de
  // cada PDF ("Serve a"), o que é só consulta e o que fica fora do foco. Para não gastar tempo à toa.
  function renderPorDestino() {
    if (!POR_DESTINO.length) return '';
    const bloco = POR_DESTINO.find((b) => b.destino === visaoDestino) || POR_DESTINO[0];
    const porChave = Object.fromEntries(PDFS.map((p) => [p.chave, p]));
    const naTabela = new Set(bloco.itens.map((i) => i.chave));
    const servem = PDFS.filter((p) => (p.destinos || []).includes(bloco.destino) && !naTabela.has(p.chave));
    const consulta = servem.filter((p) => p.grupo === 'C');
    const outrosAB = servem.filter((p) => p.grupo === 'A' || p.grupo === 'B');
    const fora = PDFS.filter((p) => p.grupo === 'D');

    const linha = (i) => {
      const ficha = porChave[i.chave] || {};
      const marca = ficha.arquivo ? marcaDe(ficha) : null;
      const cit = formatarCitacao(i);
      const temas = (i.temas || []).map((t) => `<span class="leitura-tema-chip" title="${esc(t.tema)} — ${esc(TEMA_NOME[t.tema] || t.tema)}"><strong>${esc(t.tema)}</strong> ${esc(TEMA_NOME[t.tema] || '')}: ${
        t.paginas.map((n) => ficha.arquivo
          ? `<button type="button" class="leitura-pag-btn" data-leitura-abrir="${esc(ficha.arquivo)}" data-leitura-pagina="${n}" aria-label="Abrir ${esc(cit)} na página ${n}">p. ${n}</button>`
          : `p. ${n}`).join(', ')}</span>`).join('');
      return `
        <li class="leitura-destino-item ${marca ? 'is-' + CLASSE_MARCA[marca.estado] : ''}">
          <div class="leitura-ordem-cab">
            <strong>${esc(cit)}</strong> — ${esc(i.titulo)} <span class="leitura-codigo">(${esc(i.codigo)})</span>
            ${ficha.ordem ? `<span class="leitura-ordem-badge">Ordem #${esc(ficha.ordem)}</span>` : ''}
            ${ficha.paginas_pdf ? `<span class="leitura-meta-pill">${esc(ficha.paginas_pdf)} p.</span>` : ''}
            ${marca && marca.estado !== 'nao_lido' ? `<span class="leitura-meta-pill">${esc(ROTULO_MARCA[marca.estado])}</span>` : ''}
            ${i.chave ? `<a href="#leitura-card-${esc(i.chave)}" class="leitura-ordem-link" aria-label="Ver o cartão completo de ${esc(cit)}">ver cartão e trechos</a>` : ''}
            ${ficha.arquivo ? botaoTraducao(ficha.arquivo, cit) : ''}
          </div>
          <div class="leitura-temas-lista">${temas}</div>
        </li>`;
    };
    const listaSimples = (itens) => itens.map((p) => `<li><a href="#leitura-card-${esc(p.chave)}">${esc(formatarCitacao(p))} — ${esc(p.titulo)}</a> <span class="leitura-codigo">(${esc(p.codigo || '—')})</span></li>`).join('');
    const inteiro = bloco.itens.filter((i) => i.grupo === 'A');
    const trechos = bloco.itens.filter((i) => i.grupo !== 'A');

    return `
      <section class="content-card leitura-destino-sec" aria-labelledby="leituraDestinoTitulo">
        <h2 id="leituraDestinoTitulo" class="card-title">Por destino — o que ler para a qualificação e para cada artigo</h2>
        ${RESUMO.grupos.length ? `
        <div class="pn-table-wrap"><table class="week-table leitura-tabela">
          <thead><tr><th>Classe</th><th>Quantos</th><th>O que fazer</th></tr></thead>
          <tbody>${RESUMO.grupos.map((g) => `<tr><td><strong>${esc(g.grupo)}</strong></td><td>${esc(g.quantos)}</td><td>${esc(g.o_que_fazer)}</td></tr>`).join('')}</tbody>
        </table></div>` : ''}
        ${RESUMO.lacunas ? `<p class="leitura-aviso-item"><strong>O acervo não cobre:</strong> ${esc(RESUMO.lacunas)}</p>` : ''}
        <div class="pill-filters" role="group" aria-label="Escolher a qualificação ou o artigo">
          ${POR_DESTINO.map((b) => `<button type="button" class="filter-pill ${b.destino === bloco.destino ? 'active' : ''}" data-leitura-visao="${esc(b.destino)}" aria-pressed="${b.destino === bloco.destino}" title="${esc(DESTINO_NOME[b.destino] || b.destino)}">${esc(DESTINO_ROTULO[b.destino] || b.destino)}</button>`).join('')}
        </div>
        <h3 class="leitura-destino-nome">${esc(DESTINO_NOME[bloco.destino] || bloco.destino)}</h3>
        <p class="pn-muted">Os temas e páginas abaixo são os que servem a este trabalho (seção 3 do guia). O guia só orienta: quem decide o que lê é você.</p>
        ${inteiro.length ? `<h4>Ler inteiro (${inteiro.length})</h4><ol class="leitura-destino-lista">${inteiro.map(linha).join('')}</ol>` : ''}
        ${trechos.length ? `<h4>Ler só os trechos destas páginas (${trechos.length})</h4><ol class="leitura-destino-lista">${trechos.map(linha).join('')}</ol>` : ''}
        ${outrosAB.length ? `<details class="leitura-recolhivel"><summary class="leitura-recolhivel-sum">Também servem a este trabalho, fora da lista principal (${outrosAB.length})</summary><ul>${listaSimples(outrosAB)}</ul></details>` : ''}
        ${consulta.length ? `<details class="leitura-recolhivel"><summary class="leitura-recolhivel-sum">Só consulta: abrir quando o assunto aparecer na escrita (${consulta.length})</summary><ul>${listaSimples(consulta)}</ul></details>` : ''}
        ${fora.length ? `<details class="leitura-recolhivel"><summary class="leitura-recolhivel-sum">Não ler agora: fora do foco dos três artigos (${fora.length})</summary><ul>${listaSimples(fora)}</ul></details>` : ''}
      </section>`;
  }

  function renderFiltros(totalFiltrado) {
    const destinosBotoes = [
      { id: 'todos', label: 'Todos' },
      ...['Q', 'A1', 'A2', 'A3'].map((id) => ({
        id,
        label: DESTINO_ROTULO[id] || id,
        title: DESTINO_NOME[id] || id,
      })),
    ];
    const gruposBotoes = [
      { id: 'todos', label: 'Todos' },
      { id: 'A', label: 'A — Ler inteiro' },
      { id: 'B', label: 'B — Ler trechos' },
      { id: 'C', label: 'C — Consulta' },
      { id: 'D', label: 'D — Fora do foco' },
    ];
    const temasBotoes = [
      { id: 'todos', label: 'Todos', title: 'Mostrar todos os temas' },
      ...TEMAS.map((t) => ({ id: t.id, label: t.id, title: `${t.id} — ${t.nome}` })),
    ];

    return `
      <section class="filter-bar leitura-filtros" aria-label="Filtros do guia de leitura">
        <div class="search-box">
          <span class="search-icon" aria-hidden="true"><svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/></svg></span>
          <input
            type="text"
            class="search-input"
            id="leituraBusca"
            value="${esc(buscaTexto)}"
            placeholder="Buscar por autor ou título..."
            aria-label="Buscar PDFs por autor ou título"
          >
        </div>

        <div class="leitura-filtro-linha">
          <span class="leitura-filtro-rotulo">Destino:</span>
          <div class="pill-filters" role="group" aria-label="Filtrar por destino">
            ${destinosBotoes.map((b) => `<button type="button" class="filter-pill ${filtroDestino === b.id ? 'active' : ''}" data-leitura-destino="${esc(b.id)}" aria-pressed="${filtroDestino === b.id}" aria-label="Filtrar por destino ${esc(b.label)}" ${b.title ? `title="${esc(b.title)}"` : ''}>${esc(b.label)}</button>`).join('')}
          </div>
        </div>

        <div class="leitura-filtro-linha">
          <span class="leitura-filtro-rotulo">Grupo:</span>
          <div class="pill-filters" role="group" aria-label="Filtrar por grupo de leitura">
            ${gruposBotoes.map((b) => `<button type="button" class="filter-pill ${filtroGrupo === b.id ? 'active' : ''}" data-leitura-grupo="${esc(b.id)}" aria-pressed="${filtroGrupo === b.id}" aria-label="Filtrar por grupo ${esc(b.label)}">${esc(b.label)}</button>`).join('')}
          </div>
        </div>

        <div class="leitura-filtro-linha">
          <span class="leitura-filtro-rotulo">Tema:</span>
          <div class="pill-filters" role="group" aria-label="Filtrar por tema">
            ${temasBotoes.map((b) => `<button type="button" class="filter-pill ${filtroTema === b.id ? 'active' : ''}" data-leitura-tema="${esc(b.id)}" aria-pressed="${filtroTema === b.id}" aria-label="Filtrar por tema ${esc(b.title || b.label)}" title="${esc(b.title || b.label)}">${esc(b.label)}</button>`).join('')}
          </div>
        </div>

        <div class="results-info">
          <span id="leituraContagem">${totalFiltrado} de ${PDFS.length} PDFs exibidos</span>
          ${(filtroDestino !== 'todos' || filtroGrupo !== 'todos' || filtroTema !== 'todos' || buscaTexto.trim())
            ? '<button type="button" class="pn-btn pn-btn-sm" id="leituraLimparFiltros" aria-label="Limpar todos os filtros">Limpar filtros</button>'
            : '<span>Passe o mouse sobre T1–T12 para ver o nome completo do tema</span>'}
        </div>
      </section>
    `;
  }

  function renderSecaoLerInteiro() {
    if (filtroGrupo !== 'todos' && filtroGrupo !== 'A') return '';
    const grupoA = PDFS
      .filter((item) => item.grupo === 'A' && itemPassaFiltros(item, true))
      .sort((a, b) => (a.ordem || 999) - (b.ordem || 999));

    if (!grupoA.length) return '';

    return `
      <section class="content-card leitura-ordem-sec" aria-labelledby="leituraOrdemTitulo">
        <div class="pn-card-head pn-mb-12">
          <div>
            <h2 id="leituraOrdemTitulo" class="card-title">Grupo A — o guia sugere ler inteiro <small class="pn-muted">(${grupoA.length})</small></h2>
            <p class="pn-muted">Ordem sugerida, do conceito para o método. É orientação: você decide se lê tudo, uma parte ou nada, e marca aqui o que leu.</p>
          </div>
        </div>
        <ol class="leitura-ordem-lista">
          ${grupoA.map((item) => {
            const marca = marcaDe(item);
            const cit = formatarCitacao(item);
            const pgIni = primeiraPaginaSugerida(item);
            return `
              <li class="leitura-ordem-item is-${CLASSE_MARCA[marca.estado]}">
                <span class="leitura-ordem-num" aria-label="Ordem ${esc(item.ordem)}">${esc(item.ordem)}</span>
                <div class="leitura-ordem-corpo">
                  <div class="leitura-ordem-cab">
                    <a href="#leitura-card-${esc(item.chave)}" class="leitura-ordem-link">
                      <strong>${esc(cit)}</strong> — ${esc(item.titulo)}
                    </a>
                    ${item.codigo ? `<span class="leitura-codigo">(${esc(item.codigo)})</span>` : ''}
                    ${item.paginas_pdf ? `<span class="leitura-meta-pill">${esc(item.paginas_pdf)} p.</span>` : ''}
                    ${(item.destinos || []).map((d) => `<span class="leitura-dest-pill" title="${esc(DESTINO_NOME[d] || d)}">${esc(d)}</span>`).join('')}
                  </div>
                  ${item.motivo ? `<p class="leitura-motivo">${esc(item.motivo)}</p>` : ''}
                </div>
                <div class="leitura-ordem-acoes">
                  ${seletorMarca(item, cit)}
                  <button type="button" class="pn-btn pn-btn-sm" data-leitura-estudar="${esc(item.arquivo)}" aria-label="Estudar ${esc(cit)} no painel">Estudar no painel</button>
                  <button
                    type="button"
                    class="pn-btn pn-btn-sm"
                    data-leitura-abrir="${esc(item.arquivo)}"
                    data-leitura-pagina="${pgIni}"
                    aria-label="Abrir PDF de ${esc(cit)} na página ${pgIni}"
                  >Abrir PDF</button>
                  ${botaoTraducao(item.arquivo, cit)}
                </div>
              </li>
            `;
          }).join('')}
        </ol>
      </section>
    `;
  }

  // Tradução no Drive privado (dados_traducoes.js); artigo já em português é avisado como tal.
  function botaoTraducao(arquivo, cit) {
    const id = typeof window.traducaoDoPdf === 'function' ? window.traducaoDoPdf(arquivo) : '';
    if (id) return `<a class="pn-btn pn-btn-sm" href="https://drive.google.com/file/d/${esc(id)}/view" target="_blank" rel="noopener" aria-label="Ler a tradução de ${esc(cit)}">Ler tradução ↗</a>`;
    const emPortugues = ((window.DADOS_ORIGINAIS && window.DADOS_ORIGINAIS.portugues) || []).includes(arquivo);
    return `<span class="pn-muted">${emPortugues ? 'Original em português' : 'Sem tradução registrada'}</span>`;
  }

  function seletorMarca(item, cit) {
    const m = marcaDe(item);
    const dica = painelLigado
      ? 'A escolha é sua: o guia só orienta. Grava na nota do artigo no cofre.'
      : 'Ligue o painel do PC para marcar (a marcação fica no cofre).';
    return `
      <select
        class="leitura-estado-select is-${CLASSE_MARCA[m.estado]}"
        data-leitura-estado="${esc(item.chave)}"
        aria-label="O que você leu de ${esc(cit)}"
        title="${esc(dica)}"
        ${painelLigado ? '' : 'disabled'}
      >
        ${Object.entries(ROTULO_MARCA).map(([v, r]) => `<option value="${v}" ${m.estado === v ? 'selected' : ''}>${r}${v === 'parte' && m.estado === 'parte' && m.paginas_lidas ? ' (p. ' + esc(m.paginas_lidas) + ')' : ''}</option>`).join('')}
      </select>`;
  }

  async function marcar(item, estado, paginas) {
    if (!painelLigado) {
      avisar('Ligue o painel do PC para marcar: a marcação fica no cofre.');
      renderTudo();
      return false;
    }
    try {
      const r = await fetch(`${basePainelLocal()}/api/leitura/marcar`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ arquivo: item.arquivo, estado, paginas: paginas || '' }),
        targetAddressSpace: 'loopback',
      });
      const json = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(json.erro || `O painel respondeu ${r.status}.`);
      if (!marcasCofre) marcasCofre = {};
      // a marcação pode estar guardada pelo nome do arquivo e pelo código: as duas mudam juntas
      [nomePdf(item), item.codigo ? `#${item.codigo}` : ''].filter(Boolean).forEach((k) => {
        if (json.marca) marcasCofre[k] = json.marca;
        else delete marcasCofre[k];
      });
      return true;
    } catch (e) {
      avisar(`Não consegui gravar a marcação: ${e.message}`);
      return false;
    } finally {
      renderTudo();
    }
  }

  async function carregarMarcas() {
    try {
      const r = await fetch(`${basePainelLocal()}/api/leitura/marcas`, { signal: AbortSignal.timeout(3000), targetAddressSpace: 'loopback' });
      const json = r.ok ? await r.json() : null;
      marcasCofre = json && json.ok && json.marcas && typeof json.marcas === 'object' ? json.marcas : null;
    } catch (e) {
      marcasCofre = null;
    }
    if (!marcasCofre) avisar('Não consegui ler as suas marcações no cofre. A lista mostra as últimas publicadas no site.', 9000);
  }

  // Uma vez só: o que ele marcou antes no navegador (Lido/Lendo) vai para o cofre,
  // se o cofre ainda não tiver marcação desse artigo. Lido → li inteiro; Lendo → li uma parte.
  async function levarMarcacaoAntigaAoCofre() {
    if (!painelLigado || !marcasCofre) return;
    try { if (localStorage.getItem(CHAVE_MIGRADO)) return; } catch (e) { return; }
    let levados = 0;
    for (const item of PDFS) {
      const antigo = lerProgresso(item);
      if (antigo.estado === 'nao_lido' || marcasCofre[nomePdf(item)]) continue;
      const ok = await marcar(item, antigo.estado === 'lido' ? 'inteiro' : 'parte', '');
      if (!ok) return;                         // tenta de novo na próxima vez
      salvarProgresso(item, 'nao_lido', antigo.marcados);
      levados += 1;
    }
    try { localStorage.setItem(CHAVE_MIGRADO, new Date().toISOString()); } catch (e) { /* modo privado */ }
    if (levados) avisar(`${levados} marcação(ões) antiga(s) do navegador levada(s) ao cofre. Confira e corrija se precisar.`);
  }

  function renderCartao(item) {
    const prog = lerProgresso(item);
    const marca = marcaDe(item);
    const marcadosSet = new Set(prog.marcados);
    const cit = formatarCitacao(item);
    const pgIni = primeiraPaginaSugerida(item);
    const trechosItem = trechosLocais[item.chave] || [];
    const trechoPorIndice = Object.fromEntries(trechosItem.map((t) => [t.indice, t.trecho]));

    const paginasTemaHtml = (item.paginas_por_tema || []).length
      ? `<div class="leitura-temas-bloco">
          <span class="leitura-subrotulo">Páginas por tema:</span>
          <div class="leitura-temas-lista">
            ${item.paginas_por_tema.map((pt) => {
              const nomeTema = TEMA_NOME[pt.tema] || pt.tema;
              const pags = (pt.paginas || []).map((pg) => `
                <button
                  type="button"
                  class="leitura-pag-btn"
                  data-leitura-abrir="${esc(item.arquivo)}"
                  data-leitura-pagina="${pg.pdf}"
                  title="Abrir PDF na página ${pg.pdf}"
                  aria-label="Abrir ${esc(cit)} na ${esc(formatarPagina(pg))}"
                >${esc(formatarPagina(pg))}</button>
              `).join(', ');
              return `<span class="leitura-tema-chip" title="${esc(pt.tema)} — ${esc(nomeTema)}"><strong>${esc(pt.tema)}</strong>: ${pags}</span>`;
            }).join('')}
          </div>
        </div>`
      : '';

    const paragrafosHtml = (item.paragrafos || []).length
      ? `<div class="leitura-paragrafos-bloco">
          <span class="leitura-subrotulo">Parágrafos para marcar (${prog.marcados.length}/${item.paragrafos.length}):</span>
          <ul class="leitura-paragrafos-lista">
            ${item.paragrafos.map((p) => {
              const marcado = marcadosSet.has(p.indice);
              const trecho = painelLigado ? trechoPorIndice[p.indice] : '';
              return `
                <li class="leitura-paragrafo-item ${marcado ? 'is-marcado' : ''}">
                  <label class="leitura-check-label">
                    <input
                      type="checkbox"
                      data-leitura-marcar="${esc(item.chave)}"
                      data-leitura-indice="${p.indice}"
                      ${marcado ? 'checked' : ''}
                      aria-label="Marquei parágrafo da ${esc(formatarPagina(p))} de ${esc(cit)}"
                    >
                    <span>marquei</span>
                  </label>
                  <div class="leitura-paragrafo-info">
                    <div class="leitura-paragrafo-meta">
                      <button
                        type="button"
                        class="leitura-pag-btn"
                        data-leitura-abrir="${esc(item.arquivo)}"
                        data-leitura-pagina="${p.pdf}"
                        aria-label="Abrir PDF de ${esc(cit)} na página ${p.pdf}"
                      >${esc(formatarPagina(p))}</button>
                      ${(p.temas || []).map((t) => `<span class="leitura-tema-tag" title="${esc(TEMA_NOME[t] || t)}">${esc(t)}</span>`).join('')}
                      ${p.resultado_numerico ? '<span class="leitura-num-tag">traz resultado numérico</span>' : ''}
                    </div>
                    ${trecho
                      ? `<p class="leitura-trecho">“${esc(trecho)}”</p>`
                      : (!painelLigado ? '<p class="leitura-trecho-off">Trecho disponível somente com o Painel de Estudo local ligado.</p>' : '')}
                  </div>
                </li>
              `;
            }).join('')}
          </ul>
        </div>`
      : '';

    return `
      <article class="content-card leitura-card is-${CLASSE_MARCA[marca.estado]}" id="leitura-card-${esc(item.chave)}">
        <header class="leitura-card-head">
          <div class="leitura-card-titulos">
            <div class="leitura-badges">
              <span class="leitura-grupo-badge grupo-${esc(item.grupo)}">${esc(GRUPO_LABEL[item.grupo] || item.grupo)}</span>
              ${item.ordem ? `<span class="leitura-ordem-badge">Ordem #${esc(item.ordem)}</span>` : ''}
              ${(item.destinos || []).map((d) => `<span class="leitura-dest-pill" title="${esc(DESTINO_NOME[d] || d)}">${esc(DESTINO_ROTULO[d] || d)}</span>`).join('')}
              ${item.paginas_pdf ? `<span class="leitura-meta-pill">${esc(item.paginas_pdf)} p.</span>` : ''}
            </div>
            <h3 class="leitura-card-titulo">
              <span class="leitura-autor-ano">${esc(cit)}</span> — ${esc(item.titulo)}
              ${item.codigo ? `<span class="leitura-codigo">(${esc(item.codigo)})</span>` : ''}
            </h3>
          </div>
          <div class="leitura-card-controle">
            ${seletorMarca(item, cit)}
          </div>
        </header>

        ${item.motivo ? `<p class="leitura-motivo"><strong>Orientação do guia:</strong> ${esc(item.motivo)}</p>` : ''}
        ${marca.estado === 'parte' ? `
        <div class="leitura-parte-bloco">
          <label for="leituraPag-${esc(item.chave)}" class="leitura-subrotulo">Páginas do PDF que você leu:</label>
          <input type="text" class="search-input" id="leituraPag-${esc(item.chave)}" value="${esc(marca.paginas_lidas || '')}" placeholder="ex.: 1-5, 9" ${painelLigado ? '' : 'disabled'}>
          <button type="button" class="pn-btn pn-btn-sm" data-leitura-salvar-paginas="${esc(item.chave)}" ${painelLigado ? '' : 'disabled'}>Salvar páginas</button>
        </div>` : ''}
        ${item.aviso ? `<p class="leitura-aviso-item">${esc(item.aviso)}</p>` : ''}

        ${paginasTemaHtml}
        ${paragrafosHtml}

        <footer class="leitura-card-acoes">
          <button
            type="button"
            class="pn-btn pn-btn-primary pn-btn-sm"
            data-leitura-abrir="${esc(item.arquivo)}"
            data-leitura-pagina="${pgIni}"
            aria-label="Abrir PDF de ${esc(cit)} na página ${pgIni}"
          >Abrir PDF (p. ${pgIni})</button>
          ${botaoTraducao(item.arquivo, cit)}
          <button
            type="button"
            class="pn-btn pn-btn-sm"
            data-leitura-estudar="${esc(item.arquivo)}"
            aria-label="Estudar ${esc(cit)} no painel do computador"
          >Estudar no painel</button>
          ${item.fichamento
            ? `<button
                type="button"
                class="pn-btn pn-btn-sm"
                data-leitura-fichamento="${esc(item.chave)}"
                aria-label="Abrir fichamento de ${esc(cit)}"
              >Fichamento</button>`
            : '<span class="pn-muted leitura-sem-fich">Sem fichamento</span>'}
        </footer>
      </article>
    `;
  }

  function renderSecoesFinais() {
    return `
      <details class="content-card leitura-recolhivel">
        <summary class="leitura-recolhivel-sum">
          <span>Referências que faltam no acervo (${REFS_FALTANTES.length})</span>
          <span class="leitura-badge-conferir">⚠️ A CONFERIR</span>
        </summary>
        <div class="leitura-recolhivel-corpo">
          <div class="leitura-aviso-conferir" role="note">
            <strong>⚠️ A CONFERIR:</strong> estas referências foram copiadas das listas de referências dos artigos do acervo (citadas por 4 ou mais PDFs e sem PDF na pasta). Autores, ano, volume e páginas podem vir incorretos no artigo citante — confira sempre no original antes de usar.
          </div>
          <div class="pn-table-wrap">
            <table class="week-table leitura-tabela">
              <thead>
                <tr>
                  <th>Citada por</th>
                  <th>Referência (⚠️ A CONFERIR)</th>
                  <th>Quem cita no acervo</th>
                  <th>Uso provável</th>
                  <th>Obs.</th>
                </tr>
              </thead>
              <tbody>
                ${REFS_FALTANTES.map((r) => `
                  <tr>
                    <td><strong>${esc(r.citada_por)}</strong></td>
                    <td>${esc(r.referencia)}</td>
                    <td>${esc(r.quem_cita)}</td>
                    <td>${esc(r.uso_provavel)}</td>
                    <td>${esc(r.obs)}</td>
                  </tr>
                `).join('')}
              </tbody>
            </table>
          </div>
        </div>
      </details>

      <details class="content-card leitura-recolhivel">
        <summary class="leitura-recolhivel-sum">
          <span>Lacunas sem referência no acervo (${LACUNAS.length})</span>
          <span class="leitura-meta-pill">Strings de busca</span>
        </summary>
        <div class="leitura-recolhivel-corpo">
          <p class="pn-muted pn-mb-12">Assuntos sem referência correspondente no acervo atual. Copie a string para realizar busca registrada em bases científicas.</p>
          <div class="pn-table-wrap">
            <table class="week-table leitura-tabela">
              <thead>
                <tr>
                  <th>Destino</th>
                  <th>Assunto que falta</th>
                  <th>Situação no acervo</th>
                  <th>String de busca sugerida</th>
                  <th>Ação</th>
                </tr>
              </thead>
              <tbody>
                ${LACUNAS.map((l, idx) => `
                  <tr>
                    <td><span class="leitura-dest-pill" title="${esc(DESTINO_NOME[l.destino] || l.destino)}">${esc(l.destino)}</span></td>
                    <td><strong>${esc(l.assunto)}</strong></td>
                    <td>${esc(l.situacao)}</td>
                    <td><code class="leitura-string-busca">${esc(l.string_busca)}</code></td>
                    <td>
                      <button
                        type="button"
                        class="pn-btn pn-btn-sm"
                        data-leitura-copiar="${idx}"
                        aria-label="Copiar string de busca para ${esc(l.assunto)}"
                      >Copiar</button>
                    </td>
                  </tr>
                `).join('')}
              </tbody>
            </table>
          </div>
        </div>
      </details>
    `;
  }

  // Com uma leitura ativa, o guia mostra só o cartão dela.
  function renderFoco(foco) {
    const item = PDFS.find((p) => String(p.codigo) === foco.codigo) || PDFS.find((p) => nomePdf(p) === nomePdf(foco));
    return `
      <div class="leitura-aviso-fixo" role="note">
        <strong>Aviso de paginação:</strong> Página = página do PDF; a impressa foi detectada automaticamente: confira no PDF antes de citar.
      </div>
      ${item ? `<div class="leitura-cards-grid">${renderCartao(item)}</div>`
        : `<div class="content-card"><p>Este artigo está no acervo, mas ainda não entrou no guia de leitura (grupos A a D). Os pontos com página estão na Leitura comentada.</p>
           <button type="button" class="pn-btn pn-btn-primary" data-estudo-ver="comentada">Abrir a Leitura comentada</button></div>`}`;
  }

  function renderTudo() {
    document.dispatchEvent(new CustomEvent('pandora:marcas'));   // a barra e o Ajudante usam as mesmas marcações
    if (!desenhado) return;                                       // marcação feita fora do guia: nada a redesenhar aqui
    const ativo = window.pandoraFoco && window.pandoraFoco.artigo();
    if (ativo) {
      const focado = lembrarFoco();
      box.innerHTML = renderFoco(ativo);
      restaurarFoco(focado);
      return;
    }
    const c = contadores();
    const filtrados = PDFS
      .filter((item) => itemPassaFiltros(item, false))
      .sort((a, b) => {
        const ga = GRUPO_ORDEM[a.grupo] || 9;
        const gb = GRUPO_ORDEM[b.grupo] || 9;
        if (ga !== gb) return ga - gb;
        if (a.grupo === 'A' && b.grupo === 'A') return (a.ordem || 999) - (b.ordem || 999);
        return String(a.autor || '').localeCompare(String(b.autor || ''), 'pt-BR');
      });

    const foco = lembrarFoco();

    box.innerHTML = `
      ${renderTopo(c)}
      ${renderPorDestino()}
      ${renderFiltros(filtrados.length)}
      ${renderSecaoLerInteiro()}
      <section class="leitura-cards-sec" aria-label="Cartões de PDFs">
        <div class="leitura-cards-grid">
          ${filtrados.length
            ? filtrados.map(renderCartao).join('')
            : '<div class="content-card"><p class="pn-muted">Nenhum PDF corresponde aos filtros atuais.</p></div>'}
        </div>
      </section>
      ${renderSecoesFinais()}
    `;

    restaurarFoco(foco);
  }

  // Redesenhar troca todos os elementos. Para quem usa só o teclado não perder o lugar,
  // guarda o controle focado (pelo id ou pelos atributos data-leitura-*, e a posição entre
  // os iguais: o mesmo seletor aparece na lista do grupo A e no cartão) e devolve o foco a ele.
  function lembrarFoco() {
    const el = document.activeElement;
    if (!el || el === box || !box.contains(el)) return null;
    let seletor = el.id ? `#${CSS.escape(el.id)}` : '';
    if (!seletor) {
      seletor = [...el.attributes]
        .filter((a) => a.name.startsWith('data-leitura-'))
        .map((a) => `[${a.name}="${CSS.escape(a.value)}"]`)
        .join('');
    }
    if (!seletor) return null;
    const iguais = [...box.querySelectorAll(seletor)];
    const pos = typeof el.selectionStart === 'number' ? el.selectionStart : null;
    return { seletor, indice: Math.max(0, iguais.indexOf(el)), pos };
  }

  function restaurarFoco(foco) {
    if (!foco) return;
    const iguais = box.querySelectorAll(foco.seletor);
    const el = iguais[foco.indice] || iguais[0];
    if (!el) {                                   // o controle sumiu (ex.: "Limpar filtros"): volta para a busca
      const busca = document.getElementById('leituraBusca');
      if (busca) busca.focus();
      return;
    }
    el.focus({ preventScroll: true });
    if (foco.pos != null && typeof el.setSelectionRange === 'function') {
      try { el.setSelectionRange(foco.pos, foco.pos); } catch (e) { /* select, checkbox */ }
    }
  }

  // "Ver cartão e trechos": o cartão fica na mesma página e pode estar escondido pelos filtros.
  function irParaCartao(id) {
    let alvo = document.getElementById(id);
    if (!alvo) {
      filtroDestino = 'todos';
      filtroGrupo = 'todos';
      filtroTema = 'todos';
      buscaTexto = '';
      renderTudo();
      alvo = document.getElementById(id);
      if (alvo) avisar('Limpei os filtros para mostrar este cartão.');
    }
    if (!alvo) return;
    alvo.setAttribute('tabindex', '-1');
    alvo.focus({ preventScroll: true });
    alvo.scrollIntoView({ block: 'start' });      // salto direto: o guia é longo demais para rolagem suave
  }

  // Eventos delegados na aba Leitura
  box.addEventListener('click', (e) => {
    const linkCartao = e.target.closest('a[href^="#leitura-card-"]');
    if (linkCartao) {
      e.preventDefault();
      irParaCartao(decodeURIComponent(linkCartao.getAttribute('href').slice(1)));
      return;
    }
    const btnVisao = e.target.closest('[data-leitura-visao]');
    if (btnVisao) {
      visaoDestino = btnVisao.dataset.leituraVisao;
      renderTudo();
      return;
    }
    const btnDest = e.target.closest('[data-leitura-destino]');
    if (btnDest) {
      filtroDestino = btnDest.dataset.leituraDestino;
      renderTudo();
      return;
    }
    const btnGrupo = e.target.closest('[data-leitura-grupo]');
    if (btnGrupo) {
      filtroGrupo = btnGrupo.dataset.leituraGrupo;
      renderTudo();
      return;
    }
    const btnTema = e.target.closest('[data-leitura-tema]');
    if (btnTema) {
      filtroTema = btnTema.dataset.leituraTema;
      renderTudo();
      return;
    }
    if (e.target.closest('#leituraLimparFiltros')) {
      filtroDestino = 'todos';
      filtroGrupo = 'todos';
      filtroTema = 'todos';
      buscaTexto = '';
      renderTudo();
      return;
    }
    if (e.target.closest('#leituraReconectar')) {
      checarPainelECarregarTrechos(true);
      return;
    }
    if (e.target.closest('#leituraExportarBtn')) {
      exportarProgressoJson();
      return;
    }
    if (e.target.closest('#leituraImportarBtn')) {
      const inp = document.getElementById('leituraImportarInput');
      if (inp) inp.click();
      return;
    }
    const btnEstudar = e.target.closest('[data-leitura-estudar]');
    if (btnEstudar) {
      if (typeof window.pandoraEstudar === 'function') window.pandoraEstudar(btnEstudar.dataset.leituraEstudar);
      return;
    }
    const btnPag = e.target.closest('[data-leitura-salvar-paginas]');
    if (btnPag) {
      const item = PDFS.find((p) => p.chave === btnPag.dataset.leituraSalvarPaginas);
      const inp = document.getElementById(`leituraPag-${btnPag.dataset.leituraSalvarPaginas}`);
      if (item && inp) marcar(item, 'parte', inp.value).then((ok) => { if (ok) avisar('Páginas salvas no cofre.'); });
      return;
    }
    const btnAbrir = e.target.closest('[data-leitura-abrir]');
    if (btnAbrir) {
      abrirPdfNaPagina(btnAbrir.dataset.leituraAbrir, btnAbrir.dataset.leituraPagina);
      return;
    }
    const btnFich = e.target.closest('[data-leitura-fichamento]');
    if (btnFich) {
      const item = PDFS.find((p) => p.chave === btnFich.dataset.leituraFichamento);
      if (item) abrirFichamento(item);
      return;
    }
    const btnCopiar = e.target.closest('[data-leitura-copiar]');
    if (btnCopiar) {
      const lac = LACUNAS[Number(btnCopiar.dataset.leituraCopiar)];
      if (!lac) return;
      const texto = lac.string_busca;
      const concluir = () => {
        const orig = btnCopiar.textContent;
        btnCopiar.textContent = 'Copiado!';
        avisar('String de busca copiada.');
        setTimeout(() => { btnCopiar.textContent = orig; }, 1600);
      };
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(texto).then(concluir).catch(() => avisar(texto));
      } else {
        const ta = document.createElement('textarea');
        ta.value = texto;
        document.body.appendChild(ta);
        ta.select();
        try { document.execCommand('copy'); concluir(); } catch (err) { avisar(texto); }
        ta.remove();
      }
    }
  });

  box.addEventListener('input', (e) => {
    if (e.target && e.target.id === 'leituraBusca') {
      buscaTexto = e.target.value;
      renderTudo();
    }
  });

  box.addEventListener('change', (e) => {
    const sel = e.target.closest('[data-leitura-estado]');
    if (sel) {
      const item = PDFS.find((p) => p.chave === sel.dataset.leituraEstado);
      if (!item) return;
      const chave = item.chave;
      marcar(item, sel.value, sel.value === 'parte' ? marcaDe(item).paginas_lidas : '').then((ok) => {
        if (ok && sel.value === 'parte') {
          const inp = document.getElementById(`leituraPag-${chave}`);
          if (inp) inp.focus();
          avisar('Marcado: li uma parte. Informe as páginas que você leu e clique em “Salvar páginas”.');
        }
      });
      return;
    }
    const chk = e.target.closest('[data-leitura-marcar]');
    if (chk) {
      const item = PDFS.find((p) => p.chave === chk.dataset.leituraMarcar);
      if (!item) return;
      const idx = Number(chk.dataset.leituraIndice);
      const atual = lerProgresso(item);
      const set = new Set(atual.marcados);
      if (chk.checked) set.add(idx);
      else set.delete(idx);
      salvarProgresso(item, atual.estado, [...set]);
      renderTudo();
      return;
    }
    if (e.target && e.target.id === 'leituraImportarInput') {
      const arq = e.target.files && e.target.files[0];
      if (!arq) return;
      const reader = new FileReader();
      reader.onload = () => importarProgressoJson(String(reader.result || ''));
      reader.readAsText(arq, 'utf-8');
      e.target.value = '';
    }
  });

  // Só consulta o painel local quando o guia é aberto no Estudo (ou se a página já carregar nele)
  // e só desenha o guia nessa hora: são centenas de cartões que a maioria das visitas não abre.
  let desenhado = false;
  function abrirGuia() {
    if (!desenhado) { desenhado = true; renderTudo(); }
    checarPainelECarregarTrechos(false);
  }
  document.addEventListener('pandora:estudo-ver', (e) => {
    if (e.detail === 'guia') abrirGuia();
  });
  // O painel do PC (dentro do Estudo) avisa quando você marca uma leitura por lá
  document.addEventListener('pandora:foco', () => { if (desenhado) renderTudo(); });
  window.pandoraLeitura = {
    marcaDe,
    marcar,
    ligado: () => painelLigado,
    conectar: checarPainelECarregarTrechos,
  };
  window.addEventListener('message', (e) => {
    if (e.origin !== basePainelLocal() || !e.data || e.data.tipo !== 'pandora:leitura-marcada') return;
    if (painelLigado) carregarMarcas().then(renderTudo);
  });

  const badge = document.getElementById('leituraCount');
  if (badge) badge.textContent = String(PDFS.length);
  if (location.hash === '#tab-leitura' || window.pandoraEstudoInicial === 'guia') abrirGuia();
})();
