/* ==========================================================================
   Aba Estudo — passos "Ler o PDF" e "Explicar" e a fila "O que ler".

   Regras respeitadas:
   - Somente artigos do acervo com PDF válido (window.PANDORA_ACERVO).
   - PDFs nunca são publicados no repositório: no PC abrem pelo Painel Local
     (127.0.0.1:8765); sem ele, abre o PDF do Drive privado.
   - Monta os passos "Ler o PDF" e "Explicar" e a fila "O que ler"; nunca escreve
     texto da qualificação, da tese ou dos artigos.
   ========================================================================== */
(function () {
  'use strict';

  const box = document.getElementById('ajudanteConteudo');
  const boxNotas = document.getElementById('ajudanteNotas');
  const boxLista = document.getElementById('ajudanteLista');
  if (!box) return;

  const URL_PAINEL = window.PAINEL_LOCAL_URL || 'http://127.0.0.1:8765';
  const STORAGE_KEY = 'pandora_ajudante_comentarios_v1';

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
  let selecionado = null;      // sempre a leitura atual (estudo_foco.js)
  const blocosAbertos = new Map();   // blocos de "O que ler" que ele abriu ou fechou; sem escolha dele, abre só o do artigo atual
  let verLidos = false;        // "Falta ler" ou "Já li"
  const abertos = { secPdf: false, secNotas: false };   // o que estava aberto continua aberto
  let paginaAtual = 1;
  let mostrarTraducao = false;
  let busca = '';
  let filtroDestino = 'todos';
  let painelLocalOn = false;
  let statusVerificado = false;

  async function checarServidores(forcar) {
    if (statusVerificado && !forcar) return;
    statusVerificado = true;

    const pingLocal = async () => {
      try {
        const r = await fetch(URL_PAINEL + '/api/ping', { signal: AbortSignal.timeout(2000), targetAddressSpace: 'loopback' });
        return r.ok;
      } catch (e) { return false; }
    };

    painelLocalOn = await pingLocal();
    const leitura = window.pandoraLeitura;
    if (painelLocalOn && leitura) leitura.conectar(!leitura.ligado());     // marcações de leitura do cofre, para a ordem sugerida
    render();
  }

  function urlPdfLocal(arquivo, pagina) {
    const pg = Number(pagina) > 0 ? Number(pagina) : 1;
    const base = typeof window.cofreUrl === 'function'
      ? window.cofreUrl(arquivo)
      : `${URL_PAINEL}/pdf?id=${encodeURIComponent('acervo:' + String(arquivo).replace(/\\/g, '/').replace(/^PDF\//, ''))}`;
    return `${base}#page=${pg}`;
  }

  // A fila: o que falta, na ordem de leitura; "Já li" mostra o resto. A busca olha tudo.
  function listaDaEscolha() {
    const foco = window.pandoraFoco;
    const q = norm(busca.trim());
    const fila = new Map(foco.ordem('todos').map((a, i) => [a.codigo, i]));
    return catalogo.filter((art) => {
      const a = foco.achar(art.codigo);
      if (!a || (filtroDestino !== 'todos' && !a.destinos.includes(filtroDestino))) return false;
      if (q) return norm(`#${art.codigo} ${art.titulo} ${art.autor} ${art.ano} ${art.tema} ${art.nucleo}`).includes(q);
      return verLidos !== fila.has(art.codigo);
    }).sort((x, y) => (fila.get(x.codigo) ?? 9999) - (fila.get(y.codigo) ?? 9999)
      || x.codigo.localeCompare(y.codigo, 'pt-BR', { numeric: true }));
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
    if (novo !== selecionado) {
      selecionado = novo;
      mostrarTraducao = false;
      paginaAtual = novo ? primeiraPagina(novo) : 1;
      render();
    } else renderLista();
  }

  function renderLeitorPdf(art) {
    const pub = typeof window.linkPublicoDoPdf === 'function' ? window.linkPublicoDoPdf(art.arquivo) : null;
    const temTrad = Boolean(art.traducao_url);

    if (mostrarTraducao && temTrad) {
      const previewUrl = art.traducao_url.replace(/\/view$/, '/preview');
      return `
        <div class="aj-pdf-aviso">
          <span id="ajOrigemTrad">Tradução em português.</span> <strong>Antes de citar qualquer trecho ou número, confira no PDF original.</strong>
        </div>
        <iframe class="aj-pdf-frame" id="ajPdfFrame" data-drive="${esc(previewUrl)}" title="Tradução do artigo em português" loading="lazy"></iframe>`;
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
          ${temTrad ? '<button type="button" class="pn-btn pn-btn-sm" id="ajToggleTrad">Ver tradução</button>' : ''}
        </div>
        <iframe class="aj-pdf-frame" id="ajPdfFrame" src="${esc(src)}" title="Leitor de PDF — ${esc(art.titulo)}" allow="local-network-access"></iframe>`;
    }

    return `
      <div class="aj-pdf-offline">
        <h4>Leitura do PDF (cofre local)</h4>
        <p class="pn-muted">Por direitos autorais, os PDFs não ficam publicados no GitHub Pages — eles abrem direto do seu computador quando o <strong>Painel de Estudo local</strong> (porta 8765) está ligado. Com ele desligado, abrem pelo seu Drive privado.</p>
        <div class="pn-actions pn-wrap">
          <button type="button" class="pn-btn pn-btn-primary pn-btn-sm" id="ajReconectar">Tentar conectar ao painel local</button>
          ${pub && pub.url ? `<a class="pn-btn pn-btn-sm" href="${esc(pub.url)}" target="_blank" rel="noopener">${esc(pub.rotulo)}</a>` : ''}
          ${temTrad ? '<button type="button" class="pn-btn pn-btn-sm" id="ajToggleTrad">Ver tradução</button>' : ''}
        </div>
        <p class="pn-muted aj-mt-8">Arquivo no cofre: <code>${esc(art.arquivo)}</code></p>
      </div>`;
  }

  function render() {
    if (!catalogo.length) {
      box.innerHTML = '<div class="content-card"><p class="pn-muted">Nenhum artigo com PDF encontrado no inventário.</p></div>';
      return;
    }
    renderArtigo();
    renderNotas();
    renderLista();
  }

  // Passo 2: o PDF, com atalho para os trechos que o guia manda ler.
  function renderArtigo() {
    const art = selecionado;
    if (!art) { box.innerHTML = ''; return; }
    const resumo = window.pandoraFoco.achar(art.codigo);
    const trechos = resumo && resumo.grupo === 'B' ? resumo.trechos : [];
    box.innerHTML = `
      <details class="content-card es-passo" id="secPdf" ${abertos.secPdf ? 'open' : ''}>
        <summary>2. Ler o PDF</summary>
        <section aria-label="Leitura do PDF">
          ${trechos.length ? `<p class="aj-info-line"><strong>Ir direto aos trechos:</strong> ${trechos.map((p) => `<button type="button" class="leitura-pag-btn" data-aj-pag="${p}">p. ${p}</button>`).join(' ')}</p>` : ''}
          ${renderLeitorPdf(art)}
          <p class="travei-junto"><button type="button" class="pn-btn pn-btn-primary" data-travei>🆘 Travei</button></p>
          ${mostrarTraducao ? '<button type="button" class="pn-btn pn-btn-sm" id="ajVoltarOriginal">Voltar ao PDF original</button>' : ''}
        </section>
        ${art.tem_fichamento && typeof window.abrirEditorFichamento === 'function'
          ? '<div class="pn-actions aj-mt-8"><button type="button" class="pn-btn pn-btn-sm" id="ajVerFichamento">Ver fichamento</button></div>' : ''}
      </details>`;
    ligarEventos(art);
  }

  // Passo 3: o que ele entendeu, com as palavras dele.
  function renderNotas() {
    const art = selecionado;
    if (!boxNotas) return;
    if (!art) { boxNotas.innerHTML = ''; return; }
    const coment = lerComentariosMapa()[chaveArtigo(art)] || {};
    const texto = [coment.estudo, coment.artigos].filter(Boolean).join('\n\n');
    boxNotas.innerHTML = `
      <details class="content-card es-passo" id="secNotas" ${abertos.secNotas ? 'open' : ''}>
        <summary>3. Explicar com as minhas palavras</summary>
        <section class="aj-form" aria-label="Comentários sobre o artigo">
          <ol>
            <li>Qual é a ideia central?</li>
            <li>O que este estudo permite afirmar e o que não permite?</li>
            <li>Onde isso entra na minha tese, e que argumento apoia ou contraria?</li>
          </ol>
          <label>Com o PDF fechado, responda às três perguntas
            <textarea id="ajComentEstudo" rows="5">${esc(texto)}</textarea>
          </label>
          <div class="pn-actions pn-wrap">
            <button type="button" class="pn-btn pn-btn-primary pn-btn-sm" id="ajSalvarComent">Salvar</button>
            <span class="pn-muted aj-small" id="ajComentSalvo">${coment.atualizado_em ? 'Salvo neste navegador em ' + esc(horaLocal(coment.atualizado_em)) : ''}</span>
          </div>
        </section>
      </details>`;
    ligarNotas(art);
  }

  // "O que ler": a fila numerada, separada em blocos.
  function renderLista() {
    if (!boxLista) return;
    const foco = window.pandoraFoco;
    const lista = listaDaEscolha();
    const todos = foco.artigos();
    const fila = new Map(foco.ordem('todos').map((a, i) => [a.codigo, i + 1]));
    const lidos = todos.length - fila.size;
    const semIa = todos.filter((a) => !foco.iaLeu(a)).map((a) => a.codigo);
    const linha = (art) => {
      const a = foco.achar(art.codigo);
      const atual = selecionado && selecionado.codigo === art.codigo;
      const marca = foco.marca(a).estado;
      return `
        <li class="ef-item${atual ? ' ef-primeiro' : ''}">
          <span class="es-pos">${fila.has(a.codigo) ? `${fila.get(a.codigo)}º` : '✓'}</span>
          <div>
            <strong>${esc(art.titulo)}</strong>
            <small>#${esc(art.codigo)} · ${esc([art.autor, art.ano].filter(Boolean).join(', '))}</small>
            <small>${esc(foco.acao(a))}${marca === 'parte' ? ' · você leu uma parte' : marca === 'inteiro' ? ' · você leu inteiro' : ''}${foco.iaLeu(a) ? '' : ' · a IA ainda não leu'}</small>
          </div>
          <button type="button" class="pn-btn pn-btn-sm" data-foco-estudar="${esc(art.codigo)}" aria-label="Estudar ${esc(art.titulo)}">${atual ? 'Este' : 'Estudar'}</button>
        </li>`;
    };
    const blocos = foco.porBloco(lista);
    const temOAtual = (b) => Boolean(selecionado) && b.itens.some((a) => a.codigo === selecionado.codigo);
    const aberto = (b) => Boolean(busca.trim()) || (blocosAbertos.get(b.id) ?? temOAtual(b));
    // O bloco só fecha com um texto dele (modo Escrever).
    const comecados = new Set(foco.porBloco(todos.filter(foco.concluida)).map((b) => b.id));
    const escrita = (b) => (foco.blocoFechado(b.id) ? ` · ✓ fechado com a sua escrita em ${foco.blocoFechado(b.id)}`
      : b.id !== 'sem' && comecados.has(b.id) ? ' · falta a sua escrita' : '');
    const bloco = (b) => `
      <details class="es-trava" data-aj-bloco="${esc(b.id)}" ${aberto(b) ? 'open' : ''}>
        <summary><strong>${esc(b.nome)}</strong> <span class="pn-muted">· ${b.itens.length} artigo${b.itens.length > 1 ? 's' : ''}${esc(escrita(b))}</span></summary>
        <ol class="ef-lista">${b.itens.map(linha).join('')}</ol>
      </details>`;
    boxLista.innerHTML = `
      <div class="content-card">
        <h3 class="card-title">O que ler</h3>
        <p class="pn-muted">${todos.length} artigos: você leu ${lidos}, faltam ${fila.size}. A IA já leu ${todos.length - semIa.length}${semIa.length ? ` (faltam ${esc(semIa.join(', '))})` : ''}.</p>
        <p class="pn-muted">Os blocos vêm do seu Mapa de pesquisa; os que faltavam, a IA criou. Cada artigo está em um só. O bloco fecha com um texto seu, no modo Escrever.</p>
        <div class="pill-filters aj-filtros" role="group" aria-label="Fila de leitura">
          <button type="button" class="filter-pill ${verLidos ? '' : 'active'}" data-aj-lidos="" aria-pressed="${!verLidos}">Falta ler · ${fila.size}</button>
          <button type="button" class="filter-pill ${verLidos ? 'active' : ''}" data-aj-lidos="1" aria-pressed="${verLidos}">Já li · ${lidos}</button>
        </div>
        <div class="aj-selector-bar">
          <input type="text" class="search-input aj-search" id="ajBusca" value="${esc(busca)}" placeholder="Buscar por código, título, autor ou tema..." aria-label="Buscar artigo">
          <select class="pn-select-field" id="ajDestino" aria-label="Para qual trabalho">
            ${[['todos', 'Qualquer trabalho'], ['Q', 'Qualificação'], ['A3', 'Artigo 3'], ['A1', 'Artigo 1'], ['A2', 'Artigo 2']]
              .map(([v, r]) => `<option value="${v}" ${filtroDestino === v ? 'selected' : ''}>${r}</option>`).join('')}
          </select>
        </div>
        ${blocos.map(bloco).join('') || '<p>Nada aqui com este filtro.</p>'}
      </div>`;

    document.getElementById('ajBusca').oninput = (e) => {
      busca = e.target.value;
      const pos = e.target.selectionStart;
      renderLista();
      const novo = document.getElementById('ajBusca');
      novo.focus();
      novo.setSelectionRange(pos, pos);
    };
    document.getElementById('ajDestino').onchange = (e) => { filtroDestino = e.target.value; renderLista(); };
    boxLista.querySelectorAll('[data-aj-lidos]').forEach((b) => {
      b.onclick = () => { verLidos = Boolean(b.dataset.ajLidos); busca = ''; renderLista(); };
    });
    // A tela se redesenha a cada marcação: guarda o que ele abriu (o clique chega antes de o bloco mudar).
    boxLista.querySelectorAll('[data-aj-bloco] > summary').forEach((s) => {
      s.onclick = () => { blocosAbertos.set(s.parentElement.dataset.ajBloco, !s.parentElement.open); };
    });
  }

  // O registro fica em UTC; na tela aparece a hora daqui.
  const horaLocal = (iso) => new Date(iso).toLocaleString('pt-BR', { dateStyle: 'short', timeStyle: 'short' });

  function salvarComentarioAtual(art, silencioso) {
    const chave = chaveArtigo(art);
    const mapa = lerComentariosMapa();
    const estudo = ((document.getElementById('ajComentEstudo') || {}).value || '').trim();
    const agora = new Date().toISOString();
    mapa[chave] = { codigo: art.codigo, titulo: art.titulo, estudo, atualizado_em: agora };
    salvarComentariosMapa(mapa);
    const st = document.getElementById('ajComentSalvo');
    if (st) st.textContent = 'Salvo neste navegador em ' + horaLocal(agora);
    if (!silencioso) avisar('Anotação salva.');
    return mapa[chave];
  }

  function ligarAcoesDasNotas(art) {
    const btnSalvar = document.getElementById('ajSalvarComent');
    if (btnSalvar) btnSalvar.onclick = () => salvarComentarioAtual(art, false);
  }

  function ligarNotas(art) {
    // O que ele digita fica salvo na hora: trocar de leitura não perde a anotação.
    document.getElementById('ajComentEstudo')?.addEventListener('input', () => salvarComentarioAtual(art, true));
    ligarAcoesDasNotas(art);
  }

  function ligarEventos(art) {
    const btnFich = document.getElementById('ajVerFichamento');
    if (btnFich && typeof window.abrirEditorFichamento === 'function') {
      btnFich.onclick = () => window.abrirEditorFichamento(art.codigo, art.titulo);
    }

    const btnRecon = document.getElementById('ajReconectar');
    if (btnRecon) btnRecon.onclick = () => checarServidores(true);

    const btnTrad = document.getElementById('ajToggleTrad');
    if (btnTrad) btnTrad.onclick = () => { mostrarTraducao = true; render(); };

    // A tradução vem da pasta do projeto; o Drive só quando o computador não a entrega.
    const quadro = document.getElementById('ajPdfFrame');
    if (quadro && quadro.dataset.drive) {
      const buscar = window.traducaoNoProjeto ? window.traducaoNoProjeto(art.arquivo) : Promise.resolve('');
      buscar.then((local) => {
        quadro.src = local || quadro.dataset.drive;
        const origem = document.getElementById('ajOrigemTrad');
        if (origem) origem.textContent = `Tradução em português (${local ? 'pasta do projeto, neste computador' : 'Google Drive privado'}).`;
      });
    }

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

  }

  function iniciar() {
    const res = montarCatalogo();
    catalogo = res.lista;
    selecionado = null;
    seguirFoco(window.pandoraFoco.artigo());
  }

  // Chamado pelo guia e pela leitura comentada: página da leitura ativa abre no leitor daqui.
  window.pandoraPaginaNoTutor = (arquivo, pagina) => {
    if (!selecionado || nomeBasePdf(arquivo) !== nomeBasePdf(selecionado.arquivo)) return false;
    paginaAtual = Math.max(1, Number(pagina) || 1);
    mostrarTraducao = false;
    painelLocalOn = true;        // quem chama acabou de confirmar que o painel do PC respondeu
    abrirPdf();
    return true;
  };

  function abrirPdf() {
    abertos.secPdf = true;
    renderArtigo();
    window.pandoraEstudoVer?.('ajudante');
    document.getElementById('secPdf')?.scrollIntoView({ block: 'start' });
  }

  // "toggle" não sobe no DOM: escuta na captura para lembrar o que está aberto.
  [box, boxNotas].forEach((el) => el?.addEventListener('toggle', (e) => {
    if (!(e.target.id in abertos)) return;
    abertos[e.target.id] = e.target.open;
    if (e.target.open) checarServidores(false);
  }, true));

  document.addEventListener('pandora:abrir-pdf', () => { checarServidores(false); abrirPdf(); });
  document.addEventListener('pandora:foco', () => seguirFoco(window.pandoraFoco.artigo()));
  document.addEventListener('pandora:marcas', renderLista);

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
