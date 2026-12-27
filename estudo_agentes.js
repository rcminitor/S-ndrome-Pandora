/* Aba "Estudo com agentes": mostra o Painel de Estudo que roda no PC do Romulo.
   O site é só a vitrine; ler PDFs, baixar citados e conversar com o orientador
   acontece no computador (http://127.0.0.1:8765). Só procura o painel quando a
   aba é aberta, para não incomodar outros visitantes. */
(function () {
  'use strict';
  const URL_PAINEL = 'http://127.0.0.1:8765';
  const URL_IA_LOCAL = 'http://127.0.0.1:8000';
  const box = document.getElementById('agConteudo');
  const iaBox = document.getElementById('agIaLocal');
  const btn = document.querySelector('[data-tab="tab-agentes"]');
  if (!box || !btn) return;
  let ligado = false;
  let conectando = false;
  let modoAtual = 'ajudante';  // tela aberta no Estudo
  let artigoNoPainel = null;   // o que o painel do PC está mostrando (null = painel ainda não desenhado)
  let esperaPainel = 0;
  const leituraAtiva = () => (window.pandoraFoco ? window.pandoraFoco.artigo() : null);
  const idNoPainel = (a) => (a ? 'acervo:' + String(a.arquivo || '').replace(/\\/g, '/').replace(/^PDF\//, '') : '');
  let iaVerificado = false;

  async function ping() {
    const ctl = new AbortController();
    const t = setTimeout(() => ctl.abort(), 2500);
    try {
      const r = await fetch(URL_PAINEL + '/api/ping', { signal: ctl.signal, targetAddressSpace: 'loopback' });
      return r.ok;
    } catch (e) { return false; } finally { clearTimeout(t); }
  }

  function desligado() {
    box.innerHTML = `
      <div class="content-card">
        <h3 class="card-title">O painel do seu computador não respondeu</h3>
        <p style="margin-bottom:14px;color:var(--text-muted)">Esta aba funciona no <b>seu PC</b>: é ele que lê os PDFs, baixa os artigos citados e roda o orientador. O site só mostra.</p>
        <ol class="ag-passos">
          <li><b>Primeira vez:</b> na pasta <code>C:\\Users\\rcmin\\Projetos\\S-ndrome-Pandora</code>, dê dois cliques em <b>Ligar painel automaticamente.bat</b>. A partir daí ele liga sozinho sempre que o Windows iniciar.</li>
          <li>Se o navegador perguntar se este site pode <b>acessar dispositivos da rede local</b>, clique em <b>Permitir</b>.</li>
          <li>Clique em <b>Tentar de novo</b>.</li>
        </ol>
        <div class="pn-actions" style="margin-top:18px">
          <button class="pn-btn pn-btn-primary" id="agTentar" type="button">Tentar de novo</button>
          <a class="pn-btn" href="${URL_PAINEL}" target="_blank" rel="noopener">Abrir o painel direto ↗</a>
        </div>
        <p class="pn-muted" style="margin-top:14px">Em outro computador ou no celular esta aba não funciona — os seus PDFs e o seu texto ficam só no seu PC.</p>
      </div>`;
    document.getElementById('agTentar').onclick = conectar;
  }

  function mostrar() {
    const id = idNoPainel(leituraAtiva());
    artigoNoPainel = id;
    const artigo = id ? 'artigo=' + encodeURIComponent(id) : '';
    box.innerHTML = `
      <div class="pn-toolbar" style="margin-bottom:14px;align-items:center">
        <span class="ag-status"><span class="ag-status-dot"></span>Conectado ao painel do seu computador</span>
        <a class="pn-btn pn-btn-primary" id="agTelaCheia" href="${URL_PAINEL}${artigo ? '/?' + artigo : ''}" target="_blank" rel="noopener">Abrir em tela cheia ↗</a>
      </div>
      <div class="ag-frame-wrap">
        <iframe class="ag-frame" id="agFrame" src="${URL_PAINEL}/?embed=1${artigo ? '&foco=1&' + artigo : ''}" title="Painel de Estudo" allow="local-network-access"></iframe>
      </div>`;
  }

  // Leva a leitura ativa ao painel do PC sem recarregá-lo, para não perder texto aberto lá dentro.
  // Se ele não confirmar (versão antiga no PC), recarrega com o artigo no endereço.
  function atualizarPainel() {
    if (!ligado || modoAtual !== 'painel') return;
    const id = idNoPainel(leituraAtiva());
    if (artigoNoPainel === id) return;
    const frame = document.getElementById('agFrame');
    if (artigoNoPainel === null || !frame) { mostrar(); return; }
    artigoNoPainel = id;
    document.getElementById('agTelaCheia').href = URL_PAINEL + (id ? '/?artigo=' + encodeURIComponent(id) : '');
    clearTimeout(esperaPainel);
    esperaPainel = setTimeout(mostrar, 4000);
    frame.contentWindow.postMessage({ tipo: 'pandora:abrir-artigo', id }, URL_PAINEL);
  }
  window.addEventListener('message', (e) => {
    if (e.origin === URL_PAINEL && e.data && e.data.tipo === 'pandora:artigo-aberto' && e.data.id === artigoNoPainel) clearTimeout(esperaPainel);
  });

  function limparTitulo(t) {
    return String(t)
      .replace(/\.[a-z]{2,4}$/i, '')
      .replace(/[_\-]/g, ' ')
      .replace(/\s{2,}/g, ' ')
      .trim();
  }

  // Arquivados a pedido do Romulo (27/12/2026): blocoRevisao e blocoAtalhos não são
  // mais exibidos. Para reexibir, atribua os dois a #agRegistro em registro().
  function blocoRevisao() {
    const R = window.DADOS_REVISAO;
    if (!R || !R.total) return '';
    const pct = (a) => a.total ? Math.round(100 * a.firmes / a.total) : 0;
    return `
      <div class="content-card" style="margin-bottom:18px">
        <div class="pn-card-head">
          <h3 class="card-title">Revisão espaçada</h3>
          <span class="pn-muted">atualizado em ${R.atualizado.slice(8, 10)}/${R.atualizado.slice(5, 7)} ${R.atualizado.slice(11, 16)}</span>
        </div>
        <div class="est-tiles">
          <div class="est-tile est-green">
            <b>${R.firmes}</b>
            <span>cartões firmes</span>
            <small>de ${R.total} no total</small>
          </div>
          <div class="est-tile est-blue">
            <b>${R.aprendendo}</b>
            <span>aprendendo</span>
            <small>${R.novos} ainda não revistos</small>
          </div>
          <div class="est-tile est-orange">
            <b>${R.acerto_7d == null ? '—' : R.acerto_7d + '%'}</b>
            <span>acerto em 7 dias</span>
            <small>${R.revisoes_7d} respostas</small>
          </div>
          <div class="est-tile est-pink">
            <b>${R.hoje}</b>
            <span>para revisar hoje</span>
            <small>no painel do PC</small>
          </div>
        </div>
        <div class="pn-hbars" style="margin-top:16px">
          ${R.por_artigo.slice(0, 8).map((a) => {
            const label = a.codigo ? '#' + a.codigo : limparTitulo(a.titulo).slice(0, 32);
            return `<div class="pn-hbar"><span title="${String(a.titulo).replace(/"/g, '&quot;')}">${label}</span><div><i style="width:${pct(a)}%;background:#16a34a"></i></div><b>${a.firmes}/${a.total}</b></div>`;
          }).join('')}
        </div>
        <p class="pn-muted" style="margin-top:10px">Barras: cartões firmes por artigo. Perguntas e respostas ficam no seu PC.</p>
      </div>`;
  }

  function blocoAtalhos() {
    return `
      <div class="content-card" style="margin-bottom:18px">
        <div class="pn-card-head">
          <h3 class="card-title">Acesso rápido</h3>
          <span class="pn-muted">seções do painel</span>
        </div>
        <div style="display:flex;gap:10px;flex-wrap:wrap;margin-top:10px">
          <button class="pn-btn" data-goto="tab-inventory" type="button">Acervo</button>
          <button class="pn-btn" data-goto="tab-pdfs" type="button">PDFs</button>
          <button class="pn-btn" data-goto="tab-fichamentos" type="button">Fichamentos</button>
          <button class="pn-btn" data-goto="tab-metas" type="button">Registro de leituras (Metas)</button>
        </div>
      </div>`;
  }

  function registro() {
    const alvoTabela = document.getElementById('registroLeiturasConteudo');
    const badge = document.getElementById('registroLeiturasCount');
    const resumo = document.getElementById('registroLeiturasResumo');
    const L = window.DADOS_LEITURAS || [];
    if (badge) badge.textContent = String(L.length);
    if (!L.length) {
      if (resumo) resumo.textContent = 'Nenhuma leitura registrada ainda.';
      if (alvoTabela) alvoTabela.innerHTML = '<p class="pn-muted">Nenhuma leitura registrada ainda.</p>';
      return;
    }
    const d = (iso) => iso ? iso.slice(8, 10) + '/' + iso.slice(5, 7) + '/' + iso.slice(0, 4) : '';
    const esc = (t) => String(t).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
    const dataBr = (v) => /^\d{4}-\d{2}-\d{2}/.test(v) ? d(v) : esc(v);
    const rotuloFichamento = (x) => x.fichamento_data
      ? (x.fichamento_data_origem === 'arquivo' ? 'data do arquivo: ' : 'data do fichamento: ') + dataBr(x.fichamento_data)
      : 'data do fichamento: NÃO CONFIRMADO';
    // Leitura comentada sem data própria: usa a do fichamento e, sem ela, a do arquivo do registro, sempre dizendo a origem.
    const dataComentada = (x) => x.ia_agentes_data ? 'Data: ' + d(x.ia_agentes_data)
      : x.fichamento_data ? 'Data: ' + dataBr(x.fichamento_data) + (x.fichamento_data_origem === 'arquivo' ? ' (data do arquivo do fichamento)' : ' (a do fichamento)')
      : x.ia_agentes_data_arquivo ? 'Data: ' + dataBr(x.ia_agentes_data_arquivo) + ' (data do arquivo do registro)'
      : 'Data da leitura comentada: NÃO CONFIRMADO';
    const relidos = new Map(((window.DADOS_RELEITURAS && window.DADOS_RELEITURAS.itens) || []).map((r) => [String(r.codigo), r]));
    const rotuloReleitura = (x) => {
      const r = relidos.get(String(x.codigo));
      return r ? `<br>✓ agentes · releitura registrada<br><small>Data: ${dataBr(r.data)} · ${r.fonte_lida ? `leu o ${esc(r.fonte_lida)}` : `páginas ${esc(r.paginas_pdf_lidas)} do PDF`}</small>` : '';
    };
    // Sem contagem de trechos, mostra os pontos com página da leitura comentada: é outra medida, por isso o rótulo.
    const pontos = new Map(((window.DADOS_LEITURA_COMENTADA || {}).itens || [])
      .map((i) => [String(i.codigo), i.pontos ?? (i.pontos_principais || []).filter((p) => p.pagina_pdf).length]));
    const auto = (x) => x.contagem_automatica ? '<br><small>contagem automática</small>' : '';
    const celTrechos = (x) => {
      const n = pontos.get(String(x.codigo));
      if (x.relevantes != null) return esc(x.relevantes) + auto(x);
      return n ? `${n} pontos<br><small>da leitura comentada, com página</small>` : '—';
    };
    const celCitacoes = (x) => x.citadas != null
      ? esc(x.citadas) + (x.contagem_automatica && x.referencias ? `<br><small>de ${esc(x.referencias)} referências</small>` : '')
      : x.contagem_automatica ? `—<br><small>${esc((x.contagem_avisos || []).join('; ') || 'não reconhecidas no PDF')}</small>`
      : x.ia_agentes_confirmada ? '—<br><small>ainda não contadas</small>' : '—';
    const ia = L.filter((x) => x.ia_status === 'ok').length, eu = L.filter((x) => x.eu_li && x.eu_li_estado !== 'parte').length;
    const parte = L.filter((x) => x.eu_li && x.eu_li_estado === 'parte').length;
    const lendo = L.filter((x) => x.ia_status === 'lendo').length;
    const fichados = L.filter((x) => x.fichamento_confirmado).length;
    const agentes = L.filter((x) => x.ia_agentes_confirmada).length;
    const paraFichamento = L.filter((x) => x.ia_fichamento_confirmada).length;
    const iaUnicos = new Set(L.filter((x) => x.ia_status === 'ok' || x.ia_agentes_confirmada || x.ia_fichamento_confirmada).map((x) => x.codigo || x.pdf)).size;
    const resumoTxt = `${iaUnicos} artigo(s) com leitura registrada pela IA (${agentes} leituras comentadas; ${paraFichamento} leituras para fichamento; ${ia} pelo painel, com sobreposição) · ${fichados} fichamento(s) confirmado(s) no cofre · ${eu} lido(s) inteiro(s) por você${parte ? ` · ${parte} em parte` : ''}${lendo ? ` · ${lendo} em leitura agora` : ''}`;
    if (resumo) resumo.textContent = resumoTxt;
    if (!alvoTabela) return;
    alvoTabela.innerHTML = `
      <div>
        <p class="pn-muted" style="margin-bottom:12px">${resumoTxt}</p>
        <div id="agRegistroTabelaWrap" class="pn-table-wrap"><table class="week-table">
          <thead><tr><th>Artigo</th><th>IA</th><th>Trechos relevantes</th><th>Citações</th><th>Baixados</th><th>Você</th></tr></thead>
          <tbody>${L.map((x) => `<tr>
            <td>${x.codigo ? `<strong>#${esc(x.codigo)}</strong> · ` : ''}${esc(x.titulo)}${x.fichamento_confirmado ? `<br><small>Fichamento concluído no cofre · ${rotuloFichamento(x)}</small>` : ''}</td>
            <td>${x.ia_status === 'lendo' ? '⏳ painel lendo desde ' + d(x.ia_inicio) : x.ia_status === 'ok' ? '✓ painel · ' + d(x.ia_fim) + (x.ia_vezes > 1 ? ` (${x.ia_vezes}×)` : '') : x.ia_status === 'erro' ? '⚠ erro no painel · ' + d(x.ia_fim) : (x.ia_agentes_confirmada || x.ia_fichamento_confirmada) ? '' : '—'}${x.ia_agentes_confirmada ? `<br>✓ agentes · leitura comentada registrada<br><small>${dataComentada(x)}${x.ia_agentes_ressalvas ? ' · há ressalvas no registro' : ''}</small>` : ''}${rotuloReleitura(x)}${x.ia_fichamento_confirmada ? `<br>✓ agentes · leitura para fichamento registrada<br><small>Registro: ${d(x.ia_fichamento_data_registro)}<br>Cobertura declarada: ${esc(x.ia_fichamento_cobertura)}</small>` : ''}</td>
            <td>${celTrechos(x)}</td><td>${celCitacoes(x)}</td><td>${x.baixadas ?? '—'}</td>
            <td>${!x.eu_li ? '—' : x.eu_li_estado === 'parte' ? '◐ parte' + (x.eu_li_paginas ? ' (p. ' + esc(x.eu_li_paginas) + ')' : '') + ' · ' + d(x.eu_li) : '✓ inteiro · ' + d(x.eu_li)}</td></tr>`).join('')}</tbody>
        </table></div>
        <p class="pn-muted" style="margin-top:12px">Leituras comentadas e leituras para fichamento são ligadas pelo código, de modo que o mesmo artigo não é contado duas vezes. Leitura registrada não significa leitura integral, pois a cobertura declarada pode excluir páginas, imagens ou referências. Nas leituras para fichamento, a data exibida é a do registro da tarefa nos históricos dos agentes. Quando a leitura comentada não tem data própria, é exibida a data do fichamento ou, na falta dela, a data do arquivo, sempre com a origem indicada. Limitações e pendências estão no fichamento e na seção “Leitura comentada (IA)”. “Trechos relevantes” são parágrafos do PDF ligados aos temas da tese. Onde eles ainda não foram contados, aparece o número de pontos principais da leitura comentada, que é outra medida e não deve ser somada nem comparada com a primeira. “Citações” são as referências do artigo localizadas no texto dele. “Contagem automática” usa só palavras-chave, sem IA, e pode deixar passar citações em formato incomum. O fichamento não equivale à leitura pessoal, “—” indica dado não informado, e os PDFs e as notas pessoais ficam no PC.</p>
      </div>`;
  }
  registro();

  async function pingIaLocal() {
    const ctl = new AbortController();
    const t = setTimeout(() => ctl.abort(), 2500);
    try {
      const r = await fetch(URL_IA_LOCAL + '/status', { signal: ctl.signal, targetAddressSpace: 'loopback' });
      if (!r.ok) return null;
      return await r.json();
    } catch (e) { return null; } finally { clearTimeout(t); }
  }

  // Com uma leitura ativa, o Tutor abre em arguição com a pergunta sobre ela escrita; quem envia é o Romulo.
  function urlTutor() {
    const a = leituraAtiva();
    if (!a) return URL_IA_LOCAL;
    const quem = [a.autor, a.ano].filter(Boolean).join(', ');
    const pergunta = `Estou estudando só este artigo: “${a.titulo}”${quem ? ` (${quem})` : ''}. Faça perguntas sobre ele, uma de cada vez, e espere a minha resposta.`;
    return `${URL_IA_LOCAL}/?modo=banca&pergunta=${encodeURIComponent(pergunta)}`;
  }

  function renderIaLocal(dados, aviso) {
    if (!iaBox) return;
    const msgAviso = aviso
      ? `<p class="pn-muted" style="margin-bottom:12px;color:#b45309">${aviso}</p>`
      : '';
    if (!dados) {
      iaBox.innerHTML = `
        <div class="content-card" style="margin-bottom:18px">
          <div class="pn-card-head">
            <h3 class="card-title">Assistente de Estudo (IA)</h3>
            <span class="pn-muted">desligado</span>
          </div>
          <p class="pn-muted" style="margin-bottom:12px">Ligue o assistente para pesquisar nos seus PDFs, revisar seus textos e conferir fichamentos direto no seu computador.</p>
          ${msgAviso}
          <div class="pn-actions">
            <button class="pn-btn pn-btn-primary" id="agIaLigar" type="button">Ligar assistente</button>
            <button class="pn-btn" id="agIaTentar" type="button">Verificar novamente</button>
            <a class="pn-btn" href="${URL_IA_LOCAL}" target="_blank" rel="noopener">Abrir em tela cheia ↗</a>
          </div>
        </div>`;
      const btnLigar = document.getElementById('agIaLigar');
      if (btnLigar) btnLigar.onclick = ligarIaLocal;
      const btnTentar = document.getElementById('agIaTentar');
      if (btnTentar) btnTentar.onclick = conectarIaLocal;
      return;
    }

    const ind = dados.indice || {};
    const docs = Number(ind.documentos || 0);
    iaBox.innerHTML = `
      <div class="content-card" style="margin-bottom:18px">
        <div class="pn-toolbar" style="margin-bottom:8px;align-items:center">
          <div>
            <span class="ag-status"><span class="ag-status-dot"></span>Assistente de Estudo pronto (${docs} documentos na biblioteca)</span>
          </div>
          <div class="pn-actions">
            <button class="pn-btn" id="agIaLeitura" type="button" ${leituraAtiva() ? '' : 'hidden'}>Levar a leitura ativa ao Tutor</button>
            <button class="pn-btn" id="agIaEmbutir" type="button">Abrir aqui na página</button>
            <a class="pn-btn pn-btn-primary" id="agIaTelaCheia" href="${urlTutor()}" target="_blank" rel="noopener">Abrir em tela cheia ↗</a>
            <button class="pn-btn" id="agIaDesligar" type="button">Desligar</button>
          </div>
        </div>
        ${msgAviso}
        <div id="agIaFrameWrap" hidden style="margin-top:12px">
          <div class="ag-frame-wrap">
            <iframe class="ag-frame" id="agIaFrame" title="Assistente de Estudo — Pesquisa em PDFs, Revisão de Texto e Conferência de Fichamentos" allow="local-network-access"></iframe>
          </div>
        </div>
      </div>`;

    const btnEmbutir = document.getElementById('agIaEmbutir');
    const btnDesligar = document.getElementById('agIaDesligar');
    const wrap = document.getElementById('agIaFrameWrap');
    const frame = document.getElementById('agIaFrame');
    if (btnDesligar) btnDesligar.onclick = desligarIaLocal;
    const btnLeitura = document.getElementById('agIaLeitura');
    if (btnLeitura) btnLeitura.onclick = () => {
      frame.src = urlTutor();
      wrap.hidden = false;
      btnEmbutir.textContent = 'Fechar visualização aqui';
    };
    if (btnEmbutir && wrap && frame) {
      btnEmbutir.onclick = () => {
        const aberto = !wrap.hidden;
        if (aberto) {
          wrap.hidden = true;
          btnEmbutir.textContent = 'Abrir aqui na página';
        } else {
          if (!frame.src) frame.src = urlTutor();
          wrap.hidden = false;
          btnEmbutir.textContent = 'Fechar visualização aqui';
        }
      };
    }
  }

  async function conectarIaLocal() {
    if (!iaBox) return;
    iaBox.innerHTML = '<div class="content-card" style="margin-bottom:18px"><p class="pn-muted" style="margin:0">Verificando Assistente de Estudo…</p></div>';
    const dados = await pingIaLocal();
    iaVerificado = Boolean(dados);
    renderIaLocal(dados);
  }

  async function ligarIaLocal() {
    if (!iaBox) return;
    iaBox.innerHTML = '<div class="content-card" style="margin-bottom:18px"><p class="pn-muted" style="margin:0">Ligando Painel IA Local (Ollama + porta 8000)…</p></div>';
    try {
      const r = await fetch(URL_PAINEL + '/api/iniciar-ia-local', {
        method: 'POST',
        targetAddressSpace: 'loopback',
      });
      if (!r.ok) {
        const err = await r.json().catch(() => ({}));
        renderIaLocal(null, err.erro || 'Não foi possível iniciar o Painel IA pelo servidor local.');
        return;
      }
    } catch (e) {
      renderIaLocal(null, 'O servidor local do painel (porta 8765) também está desligado. Execute <code>Iniciar painel.bat</code> no computador.');
      return;
    }

    for (let i = 0; i < 18; i++) {
      await new Promise((res) => setTimeout(res, 1500));
      const dados = await pingIaLocal();
      if (dados) {
        iaVerificado = true;
        renderIaLocal(dados);
        return;
      }
    }
    renderIaLocal(null, 'O servidor demorou para responder na porta 8000. Clique em "Verificar Painel IA" em alguns segundos. Veja detalhes em <code>painel_ia\\uvicorn.log</code>.');
  }

  async function desligarIaLocal() {
    if (!iaBox) return;
    iaBox.innerHTML = '<div class="content-card" style="margin-bottom:18px"><p class="pn-muted" style="margin:0">Desligando Painel IA Local (porta 8000)…</p></div>';
    let erro = '';
    try {
      const r = await fetch(URL_PAINEL + '/api/desligar-ia-local', {
        method: 'POST',
        targetAddressSpace: 'loopback',
      });
      if (!r.ok) erro = (await r.json().catch(() => ({}))).erro || '';
    } catch (e) {
      erro = 'O painel do computador (porta 8765) está desligado e não pôde desligar o assistente.';
    }
    iaVerificado = false;
    const aindaAtivo = await pingIaLocal();
    if (aindaAtivo) {
      renderIaLocal(aindaAtivo, erro || 'O assistente continua ligado. Tente de novo ou use o arquivo "Desligar Painel IA.bat".');
    } else {
      renderIaLocal(null);
    }
  }

  // Conecta sozinho sempre que a aba Estudo fica visível (clique, recarregar a página, link de
  // outra aba). Com o painel desligado, tenta de novo a cada 10 s enquanto a aba estiver aberta.
  const pane = document.getElementById('tab-agentes');
  const visivel = () => Boolean(pane && pane.classList.contains('active')) && !document.hidden;
  let telasProntas = false;     // as outras telas (scripts seguintes) já escutam os avisos
  let telaAberta = false;
  function aoAbrir() {
    if (!visivel()) return;
    if (telasProntas && !telaAberta) { telaAberta = true; ver(modoAtual); }
    if (!ligado) conectar();
    if (!iaVerificado) conectarIaLocal();
  }
  if (pane) new MutationObserver(aoAbrir).observe(pane, { attributes: true, attributeFilter: ['class'] });
  document.addEventListener('visibilitychange', aoAbrir);
  setInterval(() => { if (!ligado && visivel()) conectar(); }, 10000);
  document.addEventListener('DOMContentLoaded', () => { telasProntas = true; aoAbrir(); });
  aoAbrir();

  // Estudo mostra o painel do PC, as perguntas automáticas, o guia de leitura, o Ajudante do Tutor, a leitura comentada ou o guia de ferramentas.
  // O registro de leituras fica em Metas, numa janela própria, para não atrapalhar o estudo.
  function ver(qual) {
    const modo = ['perguntas', 'guia', 'painel', 'comentada', 'ferramentas'].includes(qual) ? qual : 'ajudante';
    modoAtual = modo;
    const elPerguntas = document.getElementById('estudoPerguntas');
    const elGuia = document.getElementById('estudoGuia');
    const elAjudante = document.getElementById('estudoAjudante');
    const elComentada = document.getElementById('estudoComentada');
    const elFerramentas = document.getElementById('estudoFerramentas');
    const elPainel = document.getElementById('estudoPainel');
    if (elPerguntas) elPerguntas.hidden = modo !== 'perguntas';
    if (elGuia) elGuia.hidden = modo !== 'guia';
    if (elAjudante) elAjudante.hidden = modo !== 'ajudante';
    if (elComentada) elComentada.hidden = modo !== 'comentada';
    if (elFerramentas) elFerramentas.hidden = modo !== 'ferramentas';
    if (elPainel) elPainel.hidden = modo !== 'painel';
    document.querySelectorAll('[data-estudo-ver]').forEach((b) => {
      const on = b.dataset.estudoVer === modo;
      b.classList.toggle('pn-btn-primary', on);
      b.setAttribute('aria-pressed', String(on));
    });
    document.dispatchEvent(new CustomEvent('pandora:estudo-ver', { detail: modo }));
    atualizarPainel();
  }
  window.pandoraEstudoVer = ver;
  // Mudou a leitura ativa: painel do PC e link do Tutor passam a ser dela.
  document.addEventListener('pandora:foco', () => {
    atualizarPainel();
    const btnLeitura = document.getElementById('agIaLeitura');
    if (btnLeitura) btnLeitura.hidden = !leituraAtiva();
    const link = document.getElementById('agIaTelaCheia');
    if (link) link.href = urlTutor();
  });
  window.pandoraAbrirFerramentas = (filtro) => {
    if (window.pandoraIrPara) window.pandoraIrPara('tab-agentes');
    ver('ferramentas');
    if (filtro) document.dispatchEvent(new CustomEvent('pandora:ferramentas-filtrar', { detail: filtro }));
    const alvo = document.getElementById('estudoFerramentas');
    if (alvo) alvo.scrollIntoView({ behavior: 'smooth', block: 'start' });
  };
  if (window.pandoraEstudoInicial) ver(window.pandoraEstudoInicial);   // veio por #tab-leitura
  document.addEventListener('click', (e) => {
    const b = e.target.closest('[data-estudo-ver]');
    if (b) ver(b.dataset.estudoVer);
  });

  // Abre o Ajudante do Tutor já focado em um artigo (por código ou caminho do PDF).
  window.pandoraAbrirAjudante = (identificador) => {
    if (window.pandoraIrPara) window.pandoraIrPara('tab-agentes');
    ver('ajudante');
    document.dispatchEvent(new CustomEvent('pandora:ajudante-selecionar', { detail: identificador || '' }));
    const alvo = document.getElementById('estudoAjudante');
    if (alvo) alvo.scrollIntoView({ behavior: 'smooth', block: 'start' });
  };

  // Acervo ou guia → "Estudar no painel": abre esta aba com o artigo já selecionado no painel local.
  window.pandoraEstudar = (caminho) => {
    const alvoPdf = String(caminho || '').replace(/\\/g, '/');
    const artigo = window.pandoraFoco && window.pandoraFoco.artigos().find((a) => String(a.arquivo).replace(/\\/g, '/') === alvoPdf);
    if (artigo) window.pandoraFoco.escolher(artigo.codigo);
    if (window.pandoraIrPara) window.pandoraIrPara('tab-agentes');
    ver('painel');
    if (!ligado) conectar();
    const alvo = document.getElementById('estudoPainel');
    if (alvo) alvo.scrollIntoView({ behavior: 'smooth', block: 'start' });
  };

  async function conectar() {
    if (conectando || ligado) return;
    conectando = true;
    if (!box.querySelector('#agTentar')) box.innerHTML = '<p class="pn-muted" style="padding:24px 0">Procurando o painel no seu computador…</p>';
    try {
      ligado = await ping();
      if (ligado) atualizarPainel(); else desligado();
    } finally { conectando = false; }
  }
})();
