/* Tutor de Tese (liga, desliga e abre já perguntando sobre o artigo), o registro de leituras em Metas
   e os atalhos que as outras abas usam para chegar ao Estudo. */
(function () {
  'use strict';
  const URL_PAINEL = 'http://127.0.0.1:8765';
  const URL_IA_LOCAL = 'http://127.0.0.1:8000';
  const iaBox = document.getElementById('agIaLocal');
  const leituraAtiva = () => (window.pandoraFoco ? window.pandoraFoco.artigo() : null);
  let iaVerificado = false;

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
            <h3 class="card-title">Tutor de Tese</h3>
            <span class="pn-muted">desligado</span>
          </div>
          <p class="pn-muted" style="margin-bottom:12px">Ligue o Tutor para ele fazer perguntas sobre o artigo e apontar erros no seu texto.</p>
          ${msgAviso}
          <div class="pn-actions">
            <button class="pn-btn pn-btn-primary" id="agIaLigar" type="button">Ligar o Tutor</button>
            <button class="pn-btn" id="agIaTentar" type="button">Verificar novamente</button>
            <a class="pn-btn" href="${URL_IA_LOCAL}" target="_blank" rel="noopener">Abrir o Tutor ↗</a>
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
            <span class="ag-status"><span class="ag-status-dot"></span>Tutor pronto (${docs} documentos na biblioteca)</span>
          </div>
          <div class="pn-actions">
            <a class="pn-btn pn-btn-primary" id="agIaTelaCheia" href="${urlTutor()}" target="_blank" rel="noopener">Abrir o Tutor ↗</a>
            <button class="pn-btn" id="agIaDesligar" type="button">Desligar</button>
          </div>
        </div>
        ${msgAviso}
      </div>`;

    const btnDesligar = document.getElementById('agIaDesligar');
    if (btnDesligar) btnDesligar.onclick = desligarIaLocal;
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

  // Mudou a leitura: o link do Tutor passa a perguntar sobre ela.
  document.addEventListener('pandora:foco', () => {
    const link = document.getElementById('agIaTelaCheia');
    if (link) link.href = urlTutor();
  });

  const abrirPasso = (id) => {
    const el = document.getElementById(id);
    if (el) { el.open = true; el.scrollIntoView({ block: 'start' }); }
  };

  // Só conecta quando a aba Estudo fica visível, para não incomodar outros visitantes.
  const pane = document.getElementById('tab-agentes');
  const visivel = () => Boolean(pane && pane.classList.contains('active')) && !document.hidden;
  let telasProntas = false;     // os scripts seguintes já escutam os avisos
  let telaAberta = false;
  function aoAbrir() {
    if (!visivel() || !telasProntas) return;
    if (!telaAberta) { telaAberta = true; window.pandoraEstudoVer(); }
    if (!iaVerificado) conectarIaLocal();
  }

  window.pandoraEstudoVer = (passo) => {
    document.dispatchEvent(new CustomEvent('pandora:estudo-ver', { detail: 'ajudante' }));
    if (passo === 'perguntas') abrirPasso('secPerguntas');
    if (passo === 'tutor') abrirPasso('secTutor');
  };
  // Outra tela pede um artigo (por código ou caminho do PDF).
  window.pandoraAbrirAjudante = (identificador) => {
    if (window.pandoraIrPara) window.pandoraIrPara('tab-agentes');
    window.pandoraEstudoVer();
    document.dispatchEvent(new CustomEvent('pandora:ajudante-selecionar', { detail: identificador || '' }));
    document.getElementById('estudoFoco')?.scrollIntoView({ block: 'start' });
  };
  // Acervo → "Estudar este".
  window.pandoraEstudar = (caminho) => {
    const alvoPdf = String(caminho || '').replace(/\\/g, '/');
    const artigo = window.pandoraFoco && window.pandoraFoco.artigos().find((a) => String(a.arquivo).replace(/\\/g, '/') === alvoPdf);
    if (artigo) window.pandoraAbrirAjudante(artigo.codigo);
  };

  if (pane) new MutationObserver(aoAbrir).observe(pane, { attributes: true, attributeFilter: ['class'] });
  document.addEventListener('visibilitychange', aoAbrir);
  document.addEventListener('DOMContentLoaded', () => { telasProntas = true; aoAbrir(); });
})();
