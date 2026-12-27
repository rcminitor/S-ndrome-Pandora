/* ==========================================================================
   Ajudante do Tutor (aba Estudo) — Leitura do PDF, Proposta de Estudo e
   Comentários sobre o artigo para apoiar o estudo e o planejamento de artigos.

   Regras respeitadas:
   - Somente artigos do acervo com PDF válido (window.PANDORA_ACERVO).
   - PDFs nunca são publicados no repositório: no PC abrem pelo Painel Local
     (127.0.0.1:8765); sem ele, abre a referência pública (DOI / Google Acadêmico).
   - O Ajudante do Tutor complementa o Tutor de Tese (Painel IA, porta 8000):
     propõe roteiro de estudo, comenta o artigo e formula perguntas, sem nunca
     escrever texto da qualificação, da tese ou dos artigos.
   ========================================================================== */
(function () {
  'use strict';

  const box = document.getElementById('ajudanteConteudo');
  if (!box) return;

  const URL_PAINEL = window.PAINEL_LOCAL_URL || 'http://127.0.0.1:8765';
  const URL_IA = 'http://127.0.0.1:8000';
  const STORAGE_KEY = 'pandora_ajudante_comentarios_v1';

  const DESTINO_ROTULO = {
    Q: 'Qualificação',
    A1: 'Artigo 1',
    A2: 'Artigo 2',
    A3: 'Artigo 3',
    geral: 'Geral / Tese',
  };

  const GRUPO_DESC = {
    A: 'A — Ler inteiro (base prioritária)',
    B: 'B — Ler trechos estratégicos',
    C: 'C — Consulta pontual na escrita',
    D: 'D — Fora do foco principal',
  };

  const esc = (t) => String(t ?? '').replace(/[&<>"']/g, (c) => ({
    '&': '&amp;',
    '<': '&lt;',
    '>': '&gt;',
    '"': '&quot;',
    "'": '&#39;',
  }[c]));

  const norm = (s) => String(s || '')
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .toLowerCase();

  function avisar(msg) {
    if (typeof window.pandoraToast === 'function') window.pandoraToast(msg);
  }

  function lerComentariosMapa() {
    try {
      const bruto = localStorage.getItem(STORAGE_KEY);
      if (!bruto) return {};
      const parsed = JSON.parse(bruto);
      return parsed && typeof parsed === 'object' ? parsed : {};
    } catch (e) {
      return {};
    }
  }

  function salvarComentariosMapa(mapa) {
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(mapa));
    } catch (e) { window.pandoraNaoGravou?.(); }
  }

  function chaveArtigo(art) {
    return String(art.codigo || art.chave || art.arquivo || '').trim();
  }

  function nomeBasePdf(caminho) {
    return String(caminho || '').split(/[\\/]/).pop().replace(/\.pdf$/i, '').toLowerCase();
  }

  function montarCatalogo() {
    const inv = window.PANDORA_ACERVO && typeof window.PANDORA_ACERVO.inventario === 'function'
      ? window.PANDORA_ACERVO.inventario()
      : (Array.isArray(window.DADOS_INVENTARIO) ? window.DADOS_INVENTARIO : []);

    const leitura = window.DADOS_LEITURA && typeof window.DADOS_LEITURA === 'object'
      ? window.DADOS_LEITURA
      : { pdfs: [], temas: [], destinos: [] };
    const guiaPdfs = Array.isArray(leitura.pdfs) ? leitura.pdfs : [];
    const temasMap = Object.fromEntries((Array.isArray(leitura.temas) ? leitura.temas : []).map((t) => [t.id, t.nome]));
    const destinosMap = Object.fromEntries((Array.isArray(leitura.destinos) ? leitura.destinos : []).map((d) => [d.id, d.nome]));

    const fichados = new Set(((window.DADOS_FICHAMENTOS || {}).fichamentos || []).map((f) => String(f.codigo)));

    const guiaPorCod = {};
    const guiaPorPdf = {};
    guiaPdfs.forEach((g) => {
      if (g.codigo) guiaPorCod[String(g.codigo)] = g;
      if (g.arquivo) guiaPorPdf[nomeBasePdf(g.arquivo)] = g;
    });

    const lista = inv
      .filter((item) => item && item.arquivo && /\.pdf$/i.test(String(item.arquivo)))
      .map((item) => {
        const cod = String(item.codigo || '').trim();
        const base = nomeBasePdf(item.arquivo);
        const guia = guiaPorCod[cod] || guiaPorPdf[base] || null;
        const idTrad = window.traducaoDoPdf ? window.traducaoDoPdf(item.arquivo) : '';   // painel.js
        return {
          codigo: cod,
          titulo: item.titulo || (guia && guia.titulo) || base,
          autor: (guia && guia.autor) || '',
          ano: item.ano || (guia && guia.ano) || '',
          nucleo: item.nucleo || '',
          fase: item.fase || '',
          status: item.status || '',
          tema: item.grupo || '',
          tipo: item.tipoEstudo || '',
          porque_ler: item.porQueLer || '',
          como_usar: item.comoUsar || '',
          cautela: item.cautelas || '',
          referencia: item.referencia || '',
          arquivo: item.arquivo,
          tem_fichamento: fichados.has(cod),
          traducao_url: idTrad ? `https://drive.google.com/file/d/${idTrad}/view` : '',
          guia,
          temasMap,
          destinosMap,
        };
      });

    return { lista, temasMap, destinosMap };
  }

  let catalogo = [];
  let selecionado = null;      // sempre a leitura ativa (estudo_foco.js)
  let escolhendo = false;      // tela de escolha aberta por "Trocar leitura"
  let quantos = 8;             // artigos mostrados na tela de escolha
  let paginaAtual = 1;
  let mostrarTraducao = false;
  let busca = '';
  let filtroDestino = 'todos';
  let painelLocalOn = false;
  let iaLocalOn = false;
  let statusVerificado = false;
  let respostaIaPorChave = {};
  let carregandoIa = false;

  async function checarServidores(forcar) {
    if (statusVerificado && !forcar) return;
    statusVerificado = true;

    const pingLocal = async () => {
      try {
        const r = await fetch(URL_PAINEL + '/api/ping', { signal: AbortSignal.timeout(2000), targetAddressSpace: 'loopback' });
        return r.ok;
      } catch (e) { return false; }
    };

    const pingIa = async () => {
      try {
        const r = await fetch(URL_IA + '/status', { signal: AbortSignal.timeout(2000), targetAddressSpace: 'loopback' });
        return r.ok;
      } catch (e) { return false; }
    };

    const [okLocal, okIa] = await Promise.all([pingLocal(), pingIa()]);
    painelLocalOn = okLocal;
    iaLocalOn = okIa;
    const leitura = window.pandoraLeitura;
    if (okLocal && leitura) leitura.conectar(!leitura.ligado());     // marcações de leitura do cofre, para a ordem sugerida
    render();
  }

  function urlPdfLocal(arquivo, pagina) {
    const pg = Number(pagina) > 0 ? Number(pagina) : 1;
    const base = typeof window.cofreUrl === 'function'
      ? window.cofreUrl(arquivo)
      : `${URL_PAINEL}/pdf?id=${encodeURIComponent('acervo:' + String(arquivo).replace(/\\/g, '/').replace(/^PDF\//, ''))}`;
    return `${base}#page=${pg}`;
  }

  function resumoGuiaTexto(art) {
    const partes = [];
    if (art.nucleo) partes.push(`Núcleo proposto: ${art.nucleo}`);
    if (art.fase) partes.push(`Fase: ${art.fase}`);
    if (art.status) partes.push(`Status no acervo: ${art.status}`);
    if (art.guia) {
      if (art.guia.grupo) partes.push(`Classe do guia: ${GRUPO_DESC[art.guia.grupo] || art.guia.grupo}`);
      if (art.guia.destinos && art.guia.destinos.length) {
        partes.push('Destinos: ' + art.guia.destinos.map((d) => art.destinosMap[d] || DESTINO_ROTULO[d] || d).join('; '));
      }
      if (art.guia.motivo) partes.push(`Orientação do guia: ${art.guia.motivo}`);
      if (art.guia.paginas_por_tema && art.guia.paginas_por_tema.length) {
        const resumoTemas = art.guia.paginas_por_tema.map((pt) => {
          const pags = (pt.paginas || []).map((p) => `p. ${p.pdf}`).join(', ');
          return `${pt.tema} (${art.temasMap[pt.tema] || ''}): ${pags}`;
        }).join(' | ');
        partes.push(`Páginas por tema: ${resumoTemas}`);
      }
    }
    if (art.porque_ler) partes.push(`Por que ler: ${art.porque_ler}`);
    if (art.como_usar) partes.push(`Como usar na tese: ${art.como_usar}`);
    if (art.cautela) partes.push(`Cautelas/limitações: ${art.cautela}`);
    return partes.join('\n');
  }

  function passosPropostaEstudo(art) {
    const g = art.guia;
    const grupo = g && g.grupo ? g.grupo : '';
    const passo1 = grupo === 'A'
      ? 'Leitura integral focada: percorra introdução, método, resultados e discussão anotando páginas exatas.'
      : grupo === 'B'
        ? 'Leitura dirigida por trechos: vá direto às páginas marcadas por tema abaixo e confira o contexto antes de citar.'
        : grupo === 'C'
          ? 'Consulta pontual: abra apenas para confirmar definições, números ou citações específicas.'
          : 'Triagem rápida: leia título, resumo e conclusão para confirmar se traz evidência útil à tese.';

    const passo2 = art.tem_fichamento
      ? 'Conferência no PDF original: compare os números e citações do fichamento existente com as páginas do PDF ao lado.'
      : 'Extração verificada: anote objetivo, desenho do estudo, amostra, achados com página e limitações declaradas (marque ausências como NÃO CONFIRMADO).';

    const destinos = g && g.destinos && g.destinos.length
      ? g.destinos.map((d) => DESTINO_ROTULO[d] || d).join(', ')
      : 'Qualificação / Artigos';
    const passo3 = `Ponte para criação de artigos (${destinos}): registre nos comentários abaixo em qual argumento, tabela comparativa ou lacuna este artigo entra.`;

    const passo4 = 'Preparação para o Tutor: feche o PDF, escreva 2–3 frases com suas próprias palavras sobre o que aprendeu e leve seu parágrafo ao Tutor de Tese para revisão e perguntas.';

    return [passo1, passo2, passo3, passo4];
  }

  // Sem busca: a ordem sugerida, só com o que falta ler. Com busca: tudo o que combina, até o já lido.
  function listaDaEscolha() {
    const foco = window.pandoraFoco;
    const comentMapa = lerComentariosMapa();
    const q = norm(busca.trim());
    const porCodigo = new Map(catalogo.map((a) => [a.codigo, a]));
    const destino = filtroDestino === 'comentados' ? 'todos' : filtroDestino;
    const ordenados = foco.ordem(destino).map((a) => porCodigo.get(a.codigo)).filter(Boolean);
    if (!q && filtroDestino !== 'comentados') return ordenados;
    const naOrdem = new Set(ordenados);
    const resto = catalogo.filter((a) => !naOrdem.has(a)
      && (destino === 'todos' || foco.achar(a.codigo).destinos.includes(destino)));
    return [...ordenados, ...resto].filter((art) => {
      const c = comentMapa[chaveArtigo(art)];
      if (filtroDestino === 'comentados' && !(c && (c.estudo || c.artigos))) return false;
      return !q || norm(`#${art.codigo} ${art.titulo} ${art.autor} ${art.ano} ${art.tema} ${art.nucleo}`).includes(q);
    });
  }

  function atualizarBadge() {
    const badge = document.getElementById('ajudanteCount');
    if (badge) badge.textContent = String(catalogo.length);
  }

  function primeiraPagina(art) {
    if (art && art.guia && art.guia.paragrafos && art.guia.paragrafos.length) {
      return Number(art.guia.paragrafos[0].pdf) || 1;
    }
    if (art && art.guia && art.guia.paginas_por_tema && art.guia.paginas_por_tema.length) {
      const pags = art.guia.paginas_por_tema[0].paginas;
      if (pags && pags.length) return Number(pags[0].pdf) || 1;
    }
    return 1;
  }

  // Escolher aqui muda a leitura ativa: todas as telas do Estudo acompanham pelo evento "pandora:foco".
  function selecionarArtigo(art) {
    window.pandoraFoco.escolher(art.codigo);
  }

  function seguirFoco(artigo) {
    const novo = artigo ? catalogo.find((a) => a.codigo === artigo.codigo) || null : null;
    const mudou = novo !== selecionado;
    selecionado = novo;
    escolhendo = false;
    if (mudou) {
      mostrarTraducao = false;
      paginaAtual = novo ? primeiraPagina(novo) : 1;
    }
    render();
  }

  function renderPropostaBase(art) {
    const g = art.guia;
    const destinos = g && g.destinos && g.destinos.length
      ? g.destinos.map((d) => `<span class="aj-pill aj-pill-accent" title="${esc(art.destinosMap[d] || d)}">${esc(DESTINO_ROTULO[d] || d)}</span>`).join('')
      : '<span class="pn-muted">Sem destino fixo no guia</span>';

    const temasHtml = g && g.paginas_por_tema && g.paginas_por_tema.length
      ? `<div class="aj-temas-wrap">${g.paginas_por_tema.map((pt) => `
          <div class="aj-tema-row">
            <strong>${esc(pt.tema)}</strong> <span class="pn-muted">${esc(art.temasMap[pt.tema] || '')}</span>:
            ${(pt.paginas || []).map((p) => `<button type="button" class="leitura-pag-btn" data-aj-pag="${Number(p.pdf) || 1}" title="Ir para a página ${Number(p.pdf) || 1} no leitor de PDF">p. ${Number(p.pdf) || 1}${p.impressa ? ` (impr. ${esc(p.impressa)})` : ''}</button>`).join(' ')}
          </div>`).join('')}</div>`
      : '';

    const passos = passosPropostaEstudo(art);
    return `
      <div class="aj-meta-pills">
        ${art.codigo ? `<span class="aj-pill">#${esc(art.codigo)}</span>` : ''}
        ${art.ano ? `<span class="aj-pill">${esc(art.ano)}</span>` : ''}
        ${art.nucleo ? `<span class="aj-pill">${esc(art.nucleo)}</span>` : ''}
        ${g && g.grupo ? `<span class="aj-pill">${esc(GRUPO_DESC[g.grupo] || g.grupo)}</span>` : ''}
        ${art.tem_fichamento ? '<span class="aj-pill aj-pill-ok">✓ Fichado</span>' : '<span class="aj-pill">Fichamento pendente</span>'}
      </div>
      <div class="aj-destinos"><strong>Serve a:</strong> ${destinos}</div>
      ${g && g.motivo ? `<p class="aj-info-line"><strong>Orientação do guia:</strong> ${esc(g.motivo)}</p>` : ''}
      ${art.porque_ler ? `<p class="aj-info-line"><strong>Por que ler:</strong> ${esc(art.porque_ler)}</p>` : ''}
      ${art.como_usar ? `<p class="aj-info-line"><strong>Como usar na tese:</strong> ${esc(art.como_usar)}</p>` : ''}
      ${art.cautela ? `<p class="aj-info-line aj-warn-line"><strong>Cautelas e limitações:</strong> ${esc(art.cautela)}</p>` : ''}
      ${temasHtml}
      <div class="aj-roteiro">
        <h4>Proposta de estudo em 4 passos</h4>
        <ol>${passos.map((p) => `<li>${esc(p)}</li>`).join('')}</ol>
      </div>`;
  }

  function renderLeitorPdf(art) {
    const pub = typeof window.linkPublicoDoPdf === 'function' ? window.linkPublicoDoPdf(art.arquivo, art.titulo) : null;
    const temTrad = Boolean(art.traducao_url);

    if (mostrarTraducao && temTrad) {
      const previewUrl = art.traducao_url.replace(/\/view$/, '/preview');
      return `
        <div class="aj-pdf-aviso">
          Tradução em português (Google Drive privado). <strong>Antes de citar qualquer trecho ou número, confira no PDF original.</strong>
        </div>
        <iframe class="aj-pdf-frame" id="ajPdfFrame" src="${esc(previewUrl)}" title="Tradução do artigo em português" loading="lazy"></iframe>`;
    }

    if (painelLocalOn) {
      const src = urlPdfLocal(art.arquivo, paginaAtual);
      return `
        <div class="aj-pdf-controls">
          <label class="aj-pag-label">Página do PDF:
            <input type="number" id="ajPagInput" min="1" value="${paginaAtual}" aria-label="Ir para página do PDF">
          </label>
          <button type="button" class="pn-btn pn-btn-sm" id="ajPagIr">Ir</button>
          <a class="pn-btn pn-btn-sm" href="${esc(src)}" target="_blank" rel="noopener">Abrir PDF em nova aba ↗</a>
          ${temTrad ? '<button type="button" class="pn-btn pn-btn-sm" id="ajToggleTrad">Ver tradução (Drive)</button>' : ''}
        </div>
        <iframe class="aj-pdf-frame" id="ajPdfFrame" src="${esc(src)}" title="Leitor de PDF — ${esc(art.titulo)}" allow="local-network-access"></iframe>`;
    }

    return `
      <div class="aj-pdf-offline">
        <h4>Leitura do PDF (cofre local)</h4>
        <p class="pn-muted">Por direitos autorais, os PDFs não ficam publicados no GitHub Pages — eles abrem direto do seu computador quando o <strong>Painel de Estudo local</strong> (porta 8765) está ligado.</p>
        <div class="pn-actions pn-wrap">
          <button type="button" class="pn-btn pn-btn-primary pn-btn-sm" id="ajReconectar">Tentar conectar ao painel local</button>
          ${pub && pub.url ? `<a class="pn-btn pn-btn-sm" href="${esc(pub.url)}" target="_blank" rel="noopener">Abrir referência pública (DOI / Busca) ↗</a>` : ''}
          ${temTrad ? '<button type="button" class="pn-btn pn-btn-sm" id="ajToggleTrad">Ver tradução (Drive)</button>' : ''}
        </div>
        <p class="pn-muted aj-mt-8">Arquivo no cofre: <code>${esc(art.arquivo)}</code></p>
      </div>`;
  }

  function render() {
    if (!catalogo.length) {
      box.innerHTML = '<div class="content-card"><p class="pn-muted">Nenhum artigo com PDF encontrado no inventário.</p></div>';
      return;
    }

    if (!selecionado || escolhendo) { renderEscolha(); return; }
    const art = selecionado;
    const chave = chaveArtigo(art);
    const comentMapa = lerComentariosMapa();
    const coment = comentMapa[chave] || {
      destino: (art.guia && art.guia.destinos && art.guia.destinos[0]) || 'geral',
      estudo: '',
      artigos: '',
      foco: '',
      atualizado_em: '',
    };
    const iaData = respostaIaPorChave[chave] || null;

    box.innerHTML = `
      <div class="content-card aj-header-card">
        <div class="pn-card-head">
          <div>
            <h3 class="card-title pn-m0">Ajudante do Tutor — Leitura do PDF, Proposta de Estudo e Comentários</h3>
            <p class="pn-muted pn-m0">Apoia o estudo antes de escrever e prepara seus argumentos para o Tutor de Tese. Não redige texto pronto da tese ou dos artigos.</p>
          </div>
          <div class="aj-status-pills">
            <span class="aj-pill ${painelLocalOn ? 'aj-pill-ok' : ''}">PDF local: ${painelLocalOn ? 'conectado' : 'offline'}</span>
            <span class="aj-pill ${iaLocalOn ? 'aj-pill-ok' : ''}">Tutor IA (GPU): ${iaLocalOn ? 'conectado' : 'offline'}</span>
          </div>
        </div>

        <div class="pn-actions pn-wrap pn-mt-12">
            ${art.tem_fichamento && typeof window.abrirEditorFichamento === 'function'
              ? '<button type="button" class="pn-btn pn-btn-sm" id="ajVerFichamento">Ver fichamento</button>'
              : ''}
            <button type="button" class="pn-btn pn-btn-sm" data-estudo-ver="comentada">Ver a leitura comentada</button>
            <button type="button" class="pn-btn pn-btn-sm" data-estudo-ver="perguntas">Treinar as perguntas</button>
            <button type="button" class="pn-btn pn-btn-sm" id="ajAbrirPainelLocal">Abrir no Painel local</button>
        </div>
      </div>

      <div class="aj-workspace">
        <!-- LINHA 1: LEITURA DO PDF, na largura toda -->
        <section class="content-card aj-pdf-pane" aria-label="Leitura do PDF do artigo">
          <div class="pn-card-head">
            <div>
              <h3 class="card-title pn-m0">Leitura do PDF</h3>
              <p class="pn-muted pn-m0">${esc(art.codigo ? '#' + art.codigo + ' — ' : '')}${esc(art.titulo)}</p>
            </div>
            ${mostrarTraducao ? '<button type="button" class="pn-btn pn-btn-sm" id="ajVoltarOriginal">Voltar ao PDF original</button>' : ''}
          </div>
          ${renderLeitorPdf(art)}
        </section>

        <!-- LINHA 2: PROPOSTA DE ESTUDO e COMENTÁRIOS, lado a lado -->
          <section class="content-card" aria-label="Proposta de estudo do artigo">
            <h3 class="card-title">Proposta de estudo</h3>
            ${renderPropostaBase(art)}

            <div class="aj-ia-box">
              <div class="pn-card-head">
                <strong>Ajudante do Tutor (GPU local — porta 8000)</strong>
                <span class="pn-muted">${iaLocalOn ? 'Pronto para analisar trechos indexados' : 'Ligue o Painel IA na aba Painel de estudo'}</span>
              </div>
              <p class="pn-muted aj-small">Gera proposta de estudo detalhada, comentários críticos para seus artigos e perguntas preparatórias para o Tutor usando apenas os trechos indexados deste PDF (sem inventar dados nem escrever texto pronto).</p>
              <div class="aj-ia-controls">
                <input type="text" id="ajFocoIa" class="pn-input aj-foco-input" value="${esc(coment.foco || '')}" placeholder="Foco opcional (ex.: Artigo 2 — método observacional; eixo HHA)">
                <button type="button" class="pn-btn pn-btn-primary pn-btn-sm" id="ajGerarIa" ${carregandoIa ? 'disabled' : ''}>
                  ${carregandoIa ? 'Consultando Ajudante na GPU…' : 'Gerar proposta e comentários (GPU)'}
                </button>
              </div>
              ${iaData ? `
                <div class="aj-ia-output" id="ajIaSaida">
                  <div class="pn-muted aj-small">Modelo: <strong>${esc(iaData.modelo || 'local')}</strong>${iaData.trechos && iaData.trechos.length ? ` · ${iaData.trechos.length} trecho(s) do acervo usado(s)` : ''}</div>
                  ${iaData.avisos && iaData.avisos.length ? `<div class="aj-ia-avisos">${iaData.avisos.map((av) => `<div>⚠ ${esc(av)}</div>`).join('')}</div>` : ''}
                  <pre class="aj-ia-texto">${esc(iaData.resposta || '')}</pre>
                </div>` : '<div class="aj-ia-output pn-muted" id="ajIaSaida">Clique no botão acima com o Painel IA ligado para gerar comentários analíticos e perguntas preparatórias para o Tutor.</div>'}
            </div>
          </section>

          <section class="content-card aj-coment-pane" aria-label="Comentários sobre o artigo para estudo e criação de artigos">
            <div class="pn-card-head">
              <h3 class="card-title pn-m0">Comentários sobre o artigo</h3>
              <span class="pn-muted aj-small" id="ajComentSalvo">${coment.atualizado_em ? 'Salvo em ' + esc(horaLocal(coment.atualizado_em)) : 'Ainda sem comentários salvos'}</span>
            </div>
            <p class="pn-muted aj-small">Registre seus comentários de leitura e ideias de uso para a qualificação e os artigos. Esses comentários ficam salvos no navegador e podem ser enviados ao Tutor.</p>
            <div class="aj-form">
              <label>Destino principal deste artigo
                <select id="ajComentDestino" class="pn-select-field">
                  ${Object.entries(DESTINO_ROTULO).map(([k, v]) => `<option value="${k}" ${coment.destino === k ? 'selected' : ''}>${esc(v)}</option>`).join('')}
                </select>
              </label>
              <label>Comentários para o estudo (conceitos, dúvidas, páginas a conferir no PDF)
                <textarea id="ajComentEstudo" rows="4" placeholder="Ex.: Conferir p. 4 se a amostra teve grupo controle saudável; atenção à definição de sickness behaviors...">${esc(coment.estudo || '')}</textarea>
              </label>
              <label>Notas para criação de artigos (onde citar, comparações, lacunas, ideias de método)
                <textarea id="ajComentArtigos" rows="4" placeholder="Ex.: Artigo 1 (revisão) — contrastar com #51 na discussão sobre manejo ambiental; lacuna: não usa sensores contínuos...">${esc(coment.artigos || '')}</textarea>
              </label>
              <div class="pn-actions pn-wrap">
                <button type="button" class="pn-btn pn-btn-primary pn-btn-sm" id="ajSalvarComent">Salvar comentários</button>
                <button type="button" class="pn-btn pn-btn-sm" id="ajCopiarTutor">Copiar pacote para o Tutor</button>
                <button type="button" class="pn-btn pn-btn-sm" id="ajIrTutor">Ir para o Tutor (Painel IA)</button>
              </div>
              <div class="pn-actions pn-wrap aj-mt-8">
                <button type="button" class="pn-btn pn-btn-sm" id="ajExportarComent">Exportar comentários (JSON)</button>
                <button type="button" class="pn-btn pn-btn-sm" id="ajImportarComentBtn">Importar comentários (JSON)</button>
                <input type="file" id="ajImportarComentInput" accept="application/json,.json" hidden>
              </div>
            </div>
          </section>
      </div>`;

    ligarEventos(art);
  }

  // Tela de escolha: diz qual estudar primeiro e por quê; quem escolhe é o Romulo.
  function renderEscolha() {
    const foco = window.pandoraFoco;
    const lista = listaDaEscolha();
    const comentMapa = lerComentariosMapa();
    const totalComentados = Object.values(comentMapa).filter((c) => c && (c.estudo || c.artigos)).length;
    const sugerindo = !busca.trim() && filtroDestino !== 'comentados';
    const linha = (a, i) => {
      const resumo = foco.achar(a.codigo);
      const primeiro = sugerindo && i === 0;
      const estado = foco.marca(resumo).estado;
      return `
        <li class="ef-item ${primeiro ? 'ef-primeiro' : ''}">
          <div>
            ${primeiro ? '<span class="ef-rotulo">Estude primeiro</span>' : ''}
            <strong>#${esc(a.codigo)} — ${esc(a.titulo)}</strong>
            <small>${esc([a.autor, a.ano].filter(Boolean).join(', '))}${a.guia && a.guia.paginas_pdf ? ` · ${esc(a.guia.paginas_pdf)} páginas` : ''}${a.traducao_url ? ' · tem tradução' : ''}${estado === 'inteiro' ? ' · você já leu inteiro' : ''}</small>
            <small>${esc(foco.porQue(resumo))}</small>
            ${primeiro && a.porque_ler ? `<p class="pn-m0">${esc(a.porque_ler)}</p>` : ''}
          </div>
          <button type="button" class="pn-btn pn-btn-sm ${primeiro ? 'pn-btn-primary' : ''}" data-foco-estudar="${esc(a.codigo)}" aria-label="Estudar ${esc(a.titulo)}">Estudar este</button>
        </li>`;
    };
    box.innerHTML = `
      <div class="content-card aj-header-card">
        <div class="pn-card-head">
          <div>
            <h3 class="card-title pn-m0">Ajudante do Tutor: qual leitura agora?</h3>
            <p class="pn-muted pn-m0">A ordem vem do seu guia: termine o que começou, depois o grupo A, o B e o C. É sugestão; você escolhe.</p>
          </div>
          ${selecionado ? '<button type="button" class="pn-btn pn-btn-sm" id="ajVoltarLeitura">Voltar à leitura atual</button>' : ''}
        </div>
        <div class="aj-selector-bar">
          <input type="text" class="search-input aj-search" id="ajBusca" value="${esc(busca)}" placeholder="Buscar por código (#51, S2), título, autor ou tema..." aria-label="Buscar artigo para estudar">
          <div class="pill-filters aj-filtros" role="group" aria-label="Para qual trabalho">
            ${[['todos', 'Todos'], ['Q', 'Qualificação'], ['A1', 'Artigo 1'], ['A2', 'Artigo 2'], ['A3', 'Artigo 3'], ['comentados', `Com comentários (${totalComentados})`]]
              .map(([id, rot]) => `<button type="button" class="filter-pill ${filtroDestino === id ? 'active' : ''}" data-aj-filtro="${id}" aria-pressed="${filtroDestino === id}">${esc(rot)}</button>`).join('')}
          </div>
        </div>
        <p class="pn-muted" role="status">${lista.length} artigo(s) ${sugerindo ? 'por estudar nesta ordem' : 'encontrados'}</p>
        <ol class="ef-lista">${lista.slice(0, quantos).map(linha).join('')}</ol>
        ${lista.length > quantos ? '<button type="button" class="pn-btn" id="ajMais">Mostrar mais</button>' : ''}
      </div>`;

    const elBusca = document.getElementById('ajBusca');
    elBusca.oninput = (e) => {
      busca = e.target.value;
      quantos = 8;
      const pos = e.target.selectionStart;
      render();
      const novo = document.getElementById('ajBusca');
      novo.focus();
      novo.setSelectionRange(pos, pos);
    };
    box.querySelectorAll('[data-aj-filtro]').forEach((b) => {
      b.onclick = () => { filtroDestino = b.dataset.ajFiltro; quantos = 8; render(); };
    });
    const mais = document.getElementById('ajMais');
    if (mais) mais.onclick = () => { quantos += 20; render(); };
    const voltar = document.getElementById('ajVoltarLeitura');
    if (voltar) voltar.onclick = () => { escolhendo = false; render(); };
  }

  // O registro fica em UTC; na tela aparece a hora daqui.
  const horaLocal = (iso) => new Date(iso).toLocaleString('pt-BR', { dateStyle: 'short', timeStyle: 'short' });

  function salvarComentarioAtual(art, silencioso) {
    const chave = chaveArtigo(art);
    const mapa = lerComentariosMapa();
    const destino = (document.getElementById('ajComentDestino') || {}).value || 'geral';
    const estudo = ((document.getElementById('ajComentEstudo') || {}).value || '').trim();
    const artigos = ((document.getElementById('ajComentArtigos') || {}).value || '').trim();
    const foco = ((document.getElementById('ajFocoIa') || {}).value || '').trim();
    const agora = new Date().toISOString();
    mapa[chave] = {
      codigo: art.codigo,
      titulo: art.titulo,
      destino,
      estudo,
      artigos,
      foco,
      atualizado_em: agora,
    };
    salvarComentariosMapa(mapa);
    const st = document.getElementById('ajComentSalvo');
    if (st) st.textContent = 'Salvo em ' + horaLocal(agora);
    if (!silencioso) avisar('Comentários salvos.');
    return mapa[chave];
  }

  async function consultarAjudanteIa(art) {
    const coment = salvarComentarioAtual(art, true);
    const foco = coment.foco || `Destino principal: ${DESTINO_ROTULO[coment.destino] || coment.destino}`;
    const comentariosTexto = [
      coment.estudo ? `Comentários de estudo:\n${coment.estudo}` : '',
      coment.artigos ? `Notas para criação de artigos:\n${coment.artigos}` : '',
    ].filter(Boolean).join('\n\n');

    carregandoIa = true;
    render();

    try {
      const resp = await fetch(URL_IA + '/estudo/ajudante', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        targetAddressSpace: 'loopback',
        body: JSON.stringify({
          arquivo: art.arquivo,
          codigo: art.codigo,
          titulo: art.titulo,
          foco,
          comentarios: comentariosTexto,
          guia_resumo: resumoGuiaTexto(art),
          top_k: 4,
        }),
      });
      const data = await resp.json().catch(() => ({}));
      if (!resp.ok) {
        respostaIaPorChave[chaveArtigo(art)] = {
          modelo: 'erro',
          avisos: [],
          trechos: [],
          resposta: data.detail || 'Não foi possível consultar o Ajudante do Tutor no Painel IA local (porta 8000).',
        };
      } else {
        iaLocalOn = true;
        respostaIaPorChave[chaveArtigo(art)] = data;
      }
    } catch (e) {
      iaLocalOn = false;
      respostaIaPorChave[chaveArtigo(art)] = {
        modelo: 'offline',
        avisos: [],
        trechos: [],
        resposta: 'O Painel IA Local (porta 8000) não respondeu. Volte em "Painel de estudo" e clique em "Ligar Painel IA" para usar a GPU local.',
      };
    } finally {
      carregandoIa = false;
      render();
    }
  }

  function ligarEventos(art) {
    // O que ele digita fica salvo na hora: trocar de leitura ou de tela não perde comentário.
    ['ajComentEstudo', 'ajComentArtigos', 'ajFocoIa', 'ajComentDestino'].forEach((id) => {
      const campo = document.getElementById(id);
      if (campo) campo.addEventListener('input', () => salvarComentarioAtual(art, true));
    });

    const btnFich = document.getElementById('ajVerFichamento');
    if (btnFich && typeof window.abrirEditorFichamento === 'function') {
      btnFich.onclick = () => window.abrirEditorFichamento(art.codigo, art.titulo);
    }

    const btnPainel = document.getElementById('ajAbrirPainelLocal');
    if (btnPainel) {
      btnPainel.onclick = () => {
        if (typeof window.pandoraEstudar === 'function') window.pandoraEstudar(art.arquivo);
      };
    }

    const btnRecon = document.getElementById('ajReconectar');
    if (btnRecon) btnRecon.onclick = () => checarServidores(true);

    const btnTrad = document.getElementById('ajToggleTrad');
    if (btnTrad) btnTrad.onclick = () => { mostrarTraducao = true; render(); };

    const btnOrig = document.getElementById('ajVoltarOriginal');
    if (btnOrig) btnOrig.onclick = () => { mostrarTraducao = false; render(); };

    const irParaPagina = (pg) => {
      paginaAtual = Math.max(1, Number(pg) || 1);
      mostrarTraducao = false;
      const frame = document.getElementById('ajPdfFrame');
      const input = document.getElementById('ajPagInput');
      if (input) input.value = String(paginaAtual);
      if (painelLocalOn && frame) {
        frame.src = urlPdfLocal(art.arquivo, paginaAtual);
      } else {
        render();
      }
    };

    const btnPagIr = document.getElementById('ajPagIr');
    const inpPag = document.getElementById('ajPagInput');
    if (btnPagIr && inpPag) {
      btnPagIr.onclick = () => irParaPagina(inpPag.value);
      inpPag.onkeydown = (e) => { if (e.key === 'Enter') irParaPagina(inpPag.value); };
    }

    box.querySelectorAll('[data-aj-pag]').forEach((b) => {
      b.onclick = () => irParaPagina(b.dataset.ajPag);
    });

    const btnGerar = document.getElementById('ajGerarIa');
    if (btnGerar) btnGerar.onclick = () => consultarAjudanteIa(art);

    const btnSalvar = document.getElementById('ajSalvarComent');
    if (btnSalvar) btnSalvar.onclick = () => salvarComentarioAtual(art, false);

    const btnCopiar = document.getElementById('ajCopiarTutor');
    if (btnCopiar) {
      btnCopiar.onclick = async () => {
        const c = salvarComentarioAtual(art, true);
        const ia = respostaIaPorChave[chaveArtigo(art)];
        const pacote = [
          `# Contexto do Ajudante do Tutor — ${art.codigo ? '#' + art.codigo + ' ' : ''}${art.titulo}`,
          `Destino principal: ${DESTINO_ROTULO[c.destino] || c.destino}`,
          art.referencia ? `Referência ABNT: ${art.referencia}` : '',
          '',
          '## Proposta de estudo (cofre)',
          resumoGuiaTexto(art),
          '',
          '## Comentários do pesquisador para estudo',
          c.estudo || '(Sem comentários)',
          '',
          '## Notas para criação de artigos',
          c.artigos || '(Sem notas)',
          ia && ia.resposta ? `\n## Análise do Ajudante do Tutor (GPU)\n${ia.resposta}` : '',
          '',
          'Regra: use este pacote apenas para orientação e perguntas no Tutor; não redija texto da qualificação, da tese ou dos artigos.',
        ].filter((x) => x !== null).join('\n');
        try {
          await navigator.clipboard.writeText(pacote);
          avisar('Pacote copiado para usar no Tutor!');
        } catch (e) {
          avisar('Não foi possível copiar automaticamente.');
        }
      };
    }

    const btnIrTutor = document.getElementById('ajIrTutor');
    if (btnIrTutor) {
      btnIrTutor.onclick = () => {
        salvarComentarioAtual(art, true);
        if (typeof window.pandoraEstudoVer === 'function') window.pandoraEstudoVer('painel');
        const alvo = document.getElementById('agIaLocal');
        if (alvo) alvo.scrollIntoView({ behavior: 'smooth', block: 'start' });
      };
    }

    const btnExp = document.getElementById('ajExportarComent');
    if (btnExp) {
      btnExp.onclick = () => {
        const dados = {
          formato: 'pandora-ajudante-comentarios-v1',
          exportado_em: new Date().toISOString(),
          comentarios: lerComentariosMapa(),
        };
        const blob = new Blob([JSON.stringify(dados, null, 2)], { type: 'application/json;charset=utf-8' });
        const url = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url;
        a.download = `comentarios-estudo-pandora-${new Date().toISOString().slice(0, 10)}.json`;
        document.body.appendChild(a);
        a.click();
        a.remove();
        URL.revokeObjectURL(url);
        avisar('Comentários exportados em JSON.');
      };
    }

    const btnImp = document.getElementById('ajImportarComentBtn');
    const inpImp = document.getElementById('ajImportarComentInput');
    if (btnImp && inpImp) {
      btnImp.onclick = () => inpImp.click();
      inpImp.onchange = async () => {
        const f = inpImp.files && inpImp.files[0];
        if (!f) return;
        try {
          const json = JSON.parse(await f.text());
          const origem = (json && json.comentarios && typeof json.comentarios === 'object') ? json.comentarios : json;
          if (!origem || typeof origem !== 'object') throw new Error('inválido');
          const atual = lerComentariosMapa();
          Object.assign(atual, origem);
          salvarComentariosMapa(atual);
          render();
          avisar('Comentários importados com sucesso.');
        } catch (e) {
          avisar('Arquivo JSON de comentários inválido.');
        } finally {
          inpImp.value = '';
        }
      };
    }
  }

  function iniciar() {
    const res = montarCatalogo();
    catalogo = res.lista;
    atualizarBadge();
    seguirFoco(window.pandoraFoco.artigo());
  }

  // Chamado pelo guia e pela leitura comentada: página da leitura ativa abre no leitor daqui.
  window.pandoraPaginaNoTutor = (arquivo, pagina) => {
    if (!selecionado || nomeBasePdf(arquivo) !== nomeBasePdf(selecionado.arquivo)) return false;
    paginaAtual = Math.max(1, Number(pagina) || 1);
    mostrarTraducao = false;
    escolhendo = false;
    painelLocalOn = true;        // quem chama acabou de confirmar que o painel do PC respondeu
    render();
    window.pandoraEstudoVer?.('ajudante');
    document.getElementById('estudoAjudante')?.scrollIntoView({ block: 'start' });
    return true;
  };

  document.addEventListener('pandora:foco', (e) => seguirFoco(e.detail));
  document.addEventListener('pandora:foco-trocar', () => { escolhendo = true; render(); });
  document.addEventListener('pandora:marcas', () => { if (!selecionado || escolhendo) render(); });

  document.addEventListener('pandora:estudo-ver', (e) => {
    if (e.detail === 'ajudante') {
      if (!catalogo.length) iniciar();
      checarServidores(false);
    }
  });

  document.addEventListener('pandora:ajudante-selecionar', (e) => {
    if (!catalogo.length) iniciar();
    const id = String(e.detail || '').trim().toLowerCase();
    if (id) {
      // O código vem primeiro: "9" também aparece no nome do arquivo de outros artigos.
      const achado = catalogo.find((a) => String(a.codigo).toLowerCase() === id)
        || catalogo.find((a) => String(a.arquivo).toLowerCase().includes(id));
      if (achado) selecionarArtigo(achado);
    }
    checarServidores(false);
  });

  iniciar();
})();
