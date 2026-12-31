/* ==========================================================================
   Síndrome de Pandora — Tese de Doutorado (UFC)
   JavaScript Application Logic
   ========================================================================== */

const LIDOS_KEY = 'pandora.lidos.v1';
const EDITS_KEY = 'pandora.edits.v1';

let lidos = {};
let edits = {};

try { lidos = JSON.parse(localStorage.getItem(LIDOS_KEY)) || {}; } catch (e) {}
try { edits = JSON.parse(localStorage.getItem(EDITS_KEY)) || {}; } catch (e) {}

function saveLidos() {
  try { localStorage.setItem(LIDOS_KEY, JSON.stringify(lidos)); } catch (e) { window.pandoraNaoGravou?.(); }
}

function saveEdits() {
  try { localStorage.setItem(EDITS_KEY, JSON.stringify(edits)); } catch (e) { window.pandoraNaoGravou?.(); }
}

function getAuthorizedPdfPaths() {
  return new Set(
    (window.DADOS_PDFS || [])
      .map(item => String(item.arquivo || '').replace(/\\/g, '/'))
      .filter(path => path.startsWith('PDF/'))
  );
}

function getActiveInventoryData() {
  const authorizedPdfPaths = getAuthorizedPdfPaths();
  const inventory = Array.isArray(window.DADOS_INVENTARIO) ? window.DADOS_INVENTARIO : [];
  return inventory.filter(item => {
    const arquivo = String(item.arquivo || '').replace(/\\/g, '/');
    return authorizedPdfPaths.has(arquivo);
  });
}

function getActiveInventoryCodes() {
  return new Set(getActiveInventoryData().map(item => String(item.codigo)));
}

function getActiveFichamentos() {
  const activeCodes = getActiveInventoryCodes();
  const entries = (window.DADOS_FICHAMENTOS || {}).fichamentos;
  return (Array.isArray(entries) ? entries : [])
    .filter(item => activeCodes.has(String(item.codigo)));
}

// No site publicado, os textos longos (fichamentos e leitura comentada) só são baixados quando a pessoa
// abre um deles: a lista leve traz em `textos` o arquivo completo (painel_local/aliviar_site.py).
// Aberto direto do disco, os dados já vêm completos e a resposta é imediata.
const textosBaixando = {};
window.pandoraBaixarTextos = function (variavel) {
  const dados = window[variavel];
  if (!dados || !dados.textos) return Promise.resolve(dados);
  if (!textosBaixando[variavel]) {
    textosBaixando[variavel] = new Promise((pronto, falhou) => {
      const script = document.createElement('script');
      script.src = dados.textos;
      script.onload = () => pronto(window[variavel]);
      script.onerror = () => {
        script.remove();
        delete textosBaixando[variavel];          // sem internet agora: a próxima tentativa baixa de novo
        falhou(new Error('Não consegui baixar o texto. Confira a internet e tente de novo.'));
      };
      document.head.appendChild(script);
    });
  }
  return textosBaixando[variavel];
};

window.PANDORA_ACERVO = {
  inventario: getActiveInventoryData,
  codigos: getActiveInventoryCodes,
  fichamentos: getActiveFichamentos,
};

// Aceita as variações reais do cofre: com acento e com observação entre parênteses,
// como "fichamento concluído (pp. 795–809 lidas)".
function isKnownStatus(status) {
  const valor = normalizeForMatch(status).trim();
  return ['fichamento concluido', 'fichamento parcial', 'utilizado no texto', 'arquivo obtido', 'ainda nao obtido', 'nao iniciado']
    .some(base => valor === base || valor.startsWith(base + ' ('));
}

function getMergedData() {
  return getActiveInventoryData().map(item => {
    const edit = edits[item.codigo];
    if (!edit) return item;

    // Versões antigas do editor chegaram a salvar patches com os campos
    // deslocados (por exemplo, uma cautela no lugar do status e texto de
    // conferência no campo de arquivo). Não deixe esse estado local obsoleto
    // ocultar os dados corretos que vieram do inventário.
    const hasInvalidStatus = edit.status && edit.status !== item.status && !isKnownStatus(edit.status);
    const hasUnexpectedFileEdit = Object.prototype.hasOwnProperty.call(edit, 'arquivo');

    if (hasInvalidStatus || hasUnexpectedFileEdit) return item;
    const merged = { ...item, ...edit };
    for (const field of ['porQueLer', 'comoUsar', 'cautelas', 'referencia']) {
      if (typeof merged[field] === 'string' && merged[field]) {
        merged[field] = sanitizeResumoTexto(merged[field]);
      }
    }
    return merged;
  });
}

function sanitizeResumoTexto(value) {
  if (typeof value !== 'string' || !value) return value;
  return value
    .replace(/\[![a-zA-Z0-9_-]+\]\s*(?:Interpretação\s+(?:minha|da IA)\s*[—–-]\s*não está no (?:artigo|documento)\s*)?/gi, '')
    .replace(/`([^`]+)`/g, '$1')
    .replace(/(^|[^*])\*(?!\s)([^*\n]+?)(?<!\s)\*(?!\*)/g, '$1$2')
    .replace(/\s{2,}/g, ' ')
    .trim();
}

function normalizeForMatch(value) {
  return String(value || '')
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .toLowerCase();
}

function compareArticleCodes(a, b) {
  const parse = value => {
    const code = String(value || '').trim().toUpperCase();
    const match = code.match(/^([A-Z]*)(\d+)$/);
    if (!match) return { group: 3, prefix: code, number: Number.MAX_SAFE_INTEGER, code };

    const prefix = match[1];
    const group = prefix === '' ? 0 : prefix === 'N' ? 1 : prefix === 'S' ? 2 : 3;
    return { group, prefix, number: Number(match[2]), code };
  };

  const left = parse(a.codigo);
  const right = parse(b.codigo);
  return left.group - right.group ||
    left.prefix.localeCompare(right.prefix, 'pt-BR') ||
    left.number - right.number ||
    left.code.localeCompare(right.code, 'pt-BR', { numeric: true });
}

document.addEventListener('DOMContentLoaded', () => {
  initTheme();
  initInventory();
  initDrawer();
  initAddPdf();
  initAcervoHealth();
});

function initAcervoHealth() {
  const button = document.getElementById('acervoHealthBtn');
  const modal = document.getElementById('acervoHealthModal');
  const close = document.getElementById('acervoHealthCloseBtn');
  const refresh = document.getElementById('acervoHealthRefreshBtn');
  const content = document.getElementById('acervoHealthContent');
  if (!button || !modal || !content) return;

  const localSnapshot = () => {
    const fontes = getActiveInventoryData();
    const fichamentos = getActiveFichamentos();
    const ativos = new Set(fontes.map(item => String(item.codigo)));
    const estado = ((window.ESTADO_ARTE || {}).fontes || [])
      .filter(item => ativos.has(String(item.codigo)));
    return { fontes: fontes.length, pdfs_autorizados: getAuthorizedPdfPaths().size,
      fichamentos: fichamentos.length, estado: estado.length };
  };
  const renderLocal = (message = '') => {
    const n = localSnapshot();
    content.innerHTML = `<strong>${n.fontes} fontes · ${n.pdfs_autorizados} PDFs · ${n.fichamentos} fichamentos · ${n.estado} no Estado da Arte</strong><br>${escapeHtml(message || 'Dados públicos coerentes. Abra o Painel de Estudo local para executar a auditoria completa do cofre.')}`;
  };
  const load = async () => {
    renderLocal('Consultando o Guardião local…');
    try {
      const response = await fetch(`${LOCAL_PANEL_API}/api/acervo/saude`, { cache: 'no-store' });
      const data = await response.json();
      if (!response.ok || !data.ok) throw new Error(data.erro || 'Auditoria indisponível.');
      const report = data.relatorio;
      const n = report.numeros;
      const findings = (report.achados || []).map(item => `<li>${escapeHtml(item.mensagem)}</li>`).join('');
      content.innerHTML = `<strong>${report.ok && !n.achados ? '✓ Acervo íntegro' : '⚠ Acervo requer atenção'}</strong><br>${n.fontes} fontes · ${n.pdfs_autorizados} PDFs · ${n.fichamentos} fichamentos · ${n.notas_rastreabilidade || 0} nota(s) preservada(s) somente para rastreabilidade · ${n.achados} achado(s)${findings ? `<ul>${findings}</ul>` : ''}`;
    } catch (error) {
      renderLocal(error.message);
    }
  };
  const hide = () => { modal.hidden = true; modal.classList.remove('open'); };
  button.addEventListener('click', () => { modal.hidden = false; modal.classList.add('open'); load(); });
  close?.addEventListener('click', hide);
  refresh?.addEventListener('click', load);
  modal.addEventListener('click', event => { if (event.target === modal) hide(); });
}

// --------------------------------------------------------------------------
// Inclusão segura de artigo/TCC pelo Painel de Estudo local
// --------------------------------------------------------------------------
const LOCAL_PANEL_API = 'http://127.0.0.1:8765';

function initAddPdf() {
  const openBtn = document.getElementById('addPdfBtn');
  const modal = document.getElementById('addPdfModal');
  const form = document.getElementById('addPdfForm');
  const fields = document.getElementById('addPdfFields');
  const connection = document.getElementById('addPdfConnection');
  const result = document.getElementById('addPdfResult');
  const submit = document.getElementById('addPdfSubmitBtn');
  const inbox = document.getElementById('inboxPdf');
  const inboxHint = document.getElementById('inboxPdfHint');
  const refreshInbox = document.getElementById('refreshInboxBtn');
  const pdfFile = document.getElementById('addPdfFile');
  if (!openBtn || !modal || !form || !fields || !connection || !result || !submit) return;

  let inboxItems = new Map();

  const close = () => {
    modal.classList.remove('open');
    modal.hidden = true;
    document.body.style.overflow = '';
  };
  const showResult = (message, type = '') => {
    result.textContent = message;
    result.className = `add-pdf-result${type ? ` is-${type}` : ''}`;
  };
  const loadInbox = async () => {
    if (!inbox) return;
    inbox.disabled = true;
    inbox.innerHTML = '<option value="">Verificando PDF/_Entrada…</option>';
    try {
      const response = await fetch(`${LOCAL_PANEL_API}/api/acervo/entrada`, { cache: 'no-store' });
      const data = await response.json();
      if (!response.ok || !data.ok) throw new Error(data.erro || 'Caixa de entrada indisponível.');
      inboxItems = new Map((data.itens || []).map(item => [item.arquivo, item]));
      inbox.innerHTML = '<option value="">Usar upload manual</option>';
      for (const item of data.itens || []) {
        const option = document.createElement('option');
        option.value = item.arquivo;
        option.textContent = `${item.arquivo} — ${item.paginas || 0} pág.${item.aviso ? ` — ${item.aviso}` : ''}`;
        option.disabled = !item.valido || !!item.duplicado_em;
        inbox.appendChild(option);
      }
      inbox.disabled = false;
      if (inboxHint) {
        inboxHint.textContent = `${(data.itens || []).length} PDF(s) aguardando triagem. Metadados são apenas sugestões para conferência.`;
      }
      const code = form.elements.codigo;
      if (code && !code.value) code.value = data.codigo_sugerido || '';
    } catch (error) {
      inbox.innerHTML = '<option value="">Não foi possível consultar a caixa</option>';
      if (inboxHint) inboxHint.textContent = error.message;
    }
  };
  const checkConnection = async () => {
    fields.disabled = true;
    connection.textContent = 'Verificando o Painel de Estudo local…';
    connection.className = 'pn-note add-pdf-connection';
    try {
      const response = await fetch(`${LOCAL_PANEL_API}/api/ping`, { cache: 'no-store' });
      if (!response.ok) throw new Error('indisponível');
      const data = await response.json();
      if (!data.ok) throw new Error('resposta inválida');
      fields.disabled = false;
      connection.textContent = 'Painel local conectado. A inclusão será validada antes de alterar o acervo.';
      connection.classList.add('is-ok');
      await loadInbox();
    } catch (_) {
      connection.textContent = 'Abra o Painel de Estudo no computador para adicionar PDFs. A consulta ao acervo continua disponível.';
      connection.classList.add('is-error');
    }
  };

  openBtn.addEventListener('click', () => {
    modal.hidden = false;
    modal.classList.add('open');
    document.body.style.overflow = 'hidden';
    showResult('');
    checkConnection();
  });
  document.getElementById('addPdfCloseBtn')?.addEventListener('click', close);
  document.getElementById('addPdfCancelBtn')?.addEventListener('click', close);
  refreshInbox?.addEventListener('click', loadInbox);
  inbox?.addEventListener('change', () => {
    const item = inboxItems.get(inbox.value);
    if (!item) return;
    if (pdfFile) pdfFile.value = '';
    const titulo = form.elements.titulo;
    const ano = form.elements.ano;
    if (titulo && !titulo.value) titulo.value = item.titulo_sugerido || '';
    if (ano && !ano.value) ano.value = item.ano_sugerido || '';
    if (inboxHint) {
      const sugestoes = [
        item.autores_sugeridos && `Autores sugeridos: ${item.autores_sugeridos}`,
        item.doi_sugerido && `DOI sugerido: ${item.doi_sugerido}`,
        'Confirme tudo no PDF antes de preencher a referência.',
      ].filter(Boolean);
      inboxHint.textContent = sugestoes.join(' · ');
    }
  });
  pdfFile?.addEventListener('change', () => {
    if (pdfFile.files.length && inbox) inbox.value = '';
  });
  modal.addEventListener('click', (event) => { if (event.target === modal) close(); });
  document.addEventListener('keydown', (event) => {
    if (event.key === 'Escape' && !modal.hidden) close();
  });

  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    if (!pdfFile?.files.length && !inbox?.value) {
      showResult('Selecione um PDF ou escolha um arquivo da Caixa de entrada.', 'error');
      return;
    }
    submit.disabled = true;
    submit.textContent = 'Validando…';
    showResult('Conferindo PDF, duplicatas e integridade do acervo…');
    try {
      const response = await fetch(`${LOCAL_PANEL_API}/api/acervo/adicionar`, {
        method: 'POST',
        body: new FormData(form),
      });
      const data = await response.json().catch(() => ({}));
      if (!response.ok || !data.ok) throw new Error(data.erro || 'Não foi possível adicionar o PDF.');
      window.DADOS_INVENTARIO = [...(window.DADOS_INVENTARIO || []), data.item];
      window.DADOS_PDFS = [...(window.DADOS_PDFS || []), data.pdf];
      form.reset();
      renderArticles();
      updateKpis(getMergedData());
      if (data.publicado) {
        const commits = `${data.publicacao.cofre.commit} / ${data.publicacao.painel.commit}`;
        showResult(`${data.item.codigo} adicionado, validado e enviado ao GitHub. Commits: ${commits}.`, 'ok');
      } else {
        showResult(`${data.item.codigo} foi salvo localmente, mas a publicação falhou: ${data.erro_publicacao || data.aviso}`, 'error');
      }
    } catch (error) {
      showResult(error.message || 'Falha ao adicionar o PDF.', 'error');
    } finally {
      submit.disabled = false;
      submit.textContent = 'Validar e adicionar';
    }
  });
}

// --------------------------------------------------------------------------
// 1. Theme Toggle (Dark / Light)
// --------------------------------------------------------------------------
function initTheme() {
  const themeBtn = document.getElementById('themeToggleBtn');
  const themeText = document.getElementById('themeText');
  let savedTheme = 'light';
  try { savedTheme = localStorage.getItem('pandora_tema') || 'light'; } catch (e) {}

  setTheme(savedTheme);

  if (themeBtn) {
    themeBtn.addEventListener('click', () => {
      const next = document.documentElement.getAttribute('data-theme') === 'dark' ? 'light' : 'dark';
      setTheme(next);
      try { localStorage.setItem('pandora_tema', next); } catch (e) {}
    });
  }

  function setTheme(mode) {
    if (mode === 'dark') {
      document.documentElement.setAttribute('data-theme', 'dark');
      if (themeText) themeText.textContent = 'Tema';
    } else {
      document.documentElement.removeAttribute('data-theme');
      if (themeText) themeText.textContent = 'Tema';
    }
  }
}

// --------------------------------------------------------------------------
// 3. Inventory Dashboard (Search & Filters)
// --------------------------------------------------------------------------
let currentFilter = 'all';
let currentSearch = '';

function initInventory() {
  const data = getMergedData();
  updateKpis(data);

  const searchInput = document.getElementById('searchInput');
  const filterPills = document.querySelectorAll('.filter-pill[data-filter]');   // as outras abas têm os seus próprios filtros

  if (searchInput) {
    searchInput.addEventListener('input', (e) => {
      currentSearch = e.target.value;
      renderArticles();
    });
  }

  filterPills.forEach(pill => {
    pill.addEventListener('click', () => {
      filterPills.forEach(p => p.classList.remove('active'));
      pill.classList.add('active');
      currentFilter = pill.getAttribute('data-filter');
      renderArticles();
    });
  });

  renderArticles();
}

function updateKpis(data) {
  const fichamentoCodes = new Set(getActiveFichamentos().map(f => String(f.codigo)));
  const n1Count = data.filter(d => normalizeForMatch(d.nucleo).includes('nucleo 1')).length;
  const n2Count = data.filter(d => normalizeForMatch(d.nucleo).includes('nucleo 2')).length;
  const priorityCount = data.filter(d => (d.fase || '').toLowerCase().includes('ler primeiro')).length;
  const fichadosCount = data.filter(d => fichamentoCodes.has(String(d.codigo))).length;

  const elTotal = document.getElementById('kpiTotal');
  const elN1 = document.getElementById('kpiN1');
  const elN2 = document.getElementById('kpiN2');
  const elPriority = document.getElementById('kpiPriority');
  const elFichados = document.getElementById('kpiFichados');
  const acervoBadge = document.getElementById('acervoBadge');

  if (elTotal) elTotal.textContent = data.length;
  if (elN1) elN1.textContent = n1Count;
  if (elN2) elN2.textContent = n2Count;
  if (elPriority) elPriority.textContent = priorityCount;
  if (elFichados) elFichados.textContent = fichadosCount;
  if (acervoBadge) {
    acervoBadge.textContent = data.length;
    acervoBadge.title = `${data.length} fontes únicas com PDF`;
  }
}

// Busca sem diferença de acento nem de maiúsculas; todas as palavras precisam aparecer.
// "#51" procura só o código.
function matchesSearch(item, busca) {
  const termo = normalizeForMatch(busca).trim();
  if (!termo) return true;
  const codigo = normalizeForMatch(item.codigo);
  if (/^#\S+$/.test(termo)) return codigo === termo.slice(1);
  const alvo = normalizeForMatch([item.codigo, item.titulo, item.grupo, item.ano, item.referencia].join(' '));
  return termo.split(/\s+/).every(palavra => alvo.includes(palavra));
}

function renderArticles() {
  const container = document.getElementById('articlesGrid');
  const countLabel = document.getElementById('resultCount');
  if (!container) return;

  const data = getMergedData();
  const fichamentoCodes = new Set(getActiveFichamentos().map(f => String(f.codigo)));

  const filtered = data.filter(item => {
    if (!matchesSearch(item, currentSearch)) return false;

    if (currentFilter === 'all') return true;
    if (currentFilter === 'n1') return normalizeForMatch(item.nucleo).includes('nucleo 1');
    if (currentFilter === 'n2') return normalizeForMatch(item.nucleo).includes('nucleo 2');
    if (currentFilter === 'ler-primeiro') return (item.fase || '').toLowerCase().includes('ler primeiro');
    if (currentFilter === 'fichados') return fichamentoCodes.has(String(item.codigo));
    if (currentFilter === 'nao-fichados') return !fichamentoCodes.has(String(item.codigo));
    if (currentFilter === 'com-pdf') return item.arquivo && item.arquivo.trim() !== '' && !item.arquivo.includes('NAO CONFIRMADO') && !item.arquivo.includes('verificar');
    if (currentFilter === 'sem-pdf') return !item.arquivo || item.arquivo.trim() === '' || item.arquivo.includes('NAO CONFIRMADO') || item.arquivo.includes('verificar');
    if (currentFilter === 'lidos') return lidos[item.codigo] === true;

    return true;
  }).sort(compareArticleCodes);

  if (countLabel) {
    const lidosCount = data.filter(d => lidos[d.codigo] === true).length;
    const fichadosCount = data.filter(d => fichamentoCodes.has(String(d.codigo))).length;
    const pdfCount = getAuthorizedPdfPaths().size;
    countLabel.textContent = `Exibindo ${filtered.length} de ${data.length} fontes únicas (artigos/TCC) — ${pdfCount} PDFs vinculados — ${fichadosCount} com fichamento concluído — ${lidosCount} marcadas como lidas`;
  }

  if (filtered.length === 0) {
    container.innerHTML = `
      <div style="grid-column: 1 / -1; padding: 48px; text-align: center; color: var(--text-dim);">
        <p style="font-size: 1.1rem; margin-bottom: 8px;">Nenhum artigo encontrado para os filtros selecionados.</p>
        <p style="font-size: 0.85rem;">Tente buscar por outro termo ou limpar os filtros.</p>
      </div>
    `;
    return;
  }

  container.innerHTML = filtered.map(item => {
    const isFichado = fichamentoCodes.has(String(item.codigo));
    const isLerPrimeiro = (item.fase || '').toLowerCase().includes('ler primeiro');
    const isLido = lidos[item.codigo] === true;
    const isEdited = !!edits[item.codigo];

    let statusClass = 'status-later';
    let statusText = item.fase || 'Classificar';

    if (isFichado) {
      statusClass = 'status-done';
      statusText = 'Fichado';
    } else if (isLerPrimeiro) {
      statusClass = 'status-priority';
      statusText = 'Ler primeiro';
    }

    const safeTitle = escapeHtml(item.titulo || 'Sem título');
    const safeTheme = escapeHtml(item.grupo || 'Tema geral');
    const safeWhy = escapeHtml(item.porQueLer || item.comoUsar || 'Sem descrição cadastrada.');
    const safeCode = escapeHtml(item.codigo);

    return `
      <div class="article-card${isLido ? ' card-lido' : ''}" data-code="${safeCode}">
        <div>
          <div class="article-header">
            <span class="article-code">#${safeCode}</span>
            <span class="article-year">${escapeHtml(item.ano || 'S/D')}</span>
            ${isEdited ? '<span style="font-size:0.7rem;color:var(--accent);font-weight:700;margin-left:4px" title="Editado localmente">✎</span>' : ''}
          </div>
          <h3 class="article-title" title="${safeTitle}">${safeTitle}</h3>
          <div class="article-theme">${safeTheme}</div>
          <p class="article-why">${safeWhy}</p>
        </div>
        <div class="article-footer">
          <span class="status-badge ${statusClass}">${escapeHtml(statusText)}</span>
          <div class="article-actions">
            <button class="btn-lido${isLido ? ' btn-lido-ativo' : ''}" type="button" data-lido-code="${safeCode}" title="${isLido ? 'Marcar como não lido' : 'Marcar como lido'}">
              ${isLido ? '✓ Lido' : 'Eu li'}
            </button>
            <button class="btn-card-edit" type="button" data-edit-code="${safeCode}" title="Editar os dados deste item">✎ Editar</button>
            <button class="btn-card-details" type="button" data-details-code="${safeCode}">Ver detalhes</button>
          </div>
        </div>
      </div>
    `;
  }).join('');

  container.querySelectorAll('.btn-lido').forEach(btn => {
    btn.addEventListener('click', (e) => {
      e.stopPropagation();
      const code = btn.getAttribute('data-lido-code');
      lidos[code] = !lidos[code];
      saveLidos();
      renderArticles();
    });
  });

  container.querySelectorAll('.btn-card-edit').forEach(btn => {
    btn.addEventListener('click', (e) => {
      e.stopPropagation();
      const code = btn.getAttribute('data-edit-code');
      const article = getMergedData().find(a => String(a.codigo) === String(code));
      if (article) {
        openDrawer(article);
        enterEditMode();
      }
    });
  });

  container.querySelectorAll('.btn-card-details').forEach(btn => {
    btn.addEventListener('click', (e) => {
      e.stopPropagation();
      const code = btn.getAttribute('data-details-code');
      const article = getMergedData().find(a => String(a.codigo) === String(code));
      if (article) openDrawer(article);
    });
  });

  container.querySelectorAll('.article-card').forEach(card => {
    card.addEventListener('click', (e) => {
      if (e.target.closest('button')) return;
      const code = card.getAttribute('data-code');
      const article = getMergedData().find(a => String(a.codigo) === String(code));
      if (article) openDrawer(article);
    });
  });
}

// --------------------------------------------------------------------------
// 4. Modal / Detail Drawer
// --------------------------------------------------------------------------
let drawerArticle = null;

function initDrawer() {
  const overlay = document.getElementById('drawerOverlay');
  const closeBtn = document.getElementById('drawerCloseBtn');

  if (closeBtn) closeBtn.addEventListener('click', closeDrawer);

  if (overlay) {
    overlay.addEventListener('click', (e) => {
      if (e.target === overlay) closeDrawer();
    });
  }

  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') closeDrawer();
  });

  const editBtn = document.getElementById('drawerEditBtn');
  const saveBtn = document.getElementById('drawerSaveBtn');
  const cancelBtn = document.getElementById('drawerCancelBtn');
  const retirarBtn = document.getElementById('drawerRetirarBtn');

  if (editBtn) editBtn.addEventListener('click', enterEditMode);
  if (saveBtn) saveBtn.addEventListener('click', saveEdit);
  if (cancelBtn) cancelBtn.addEventListener('click', cancelEdit);
  const undoBtn = document.getElementById('drawerUndoEditBtn');
  if (undoBtn) undoBtn.addEventListener('click', desfazerEdicao);
  if (retirarBtn) retirarBtn.addEventListener('click', retirarFonteAtual);
}

async function retirarFonteAtual() {
  if (!drawerArticle) return;
  const codigo = String(drawerArticle.codigo);
  const confirmacao = prompt(`Esta ação retira #${codigo} do site e move o PDF para a área de rastreabilidade.\n\nDigite ${codigo} para confirmar:`);
  if (confirmacao === null) return;
  if (confirmacao.trim().replace(/^#/, '').toUpperCase() !== codigo.toUpperCase()) {
    alert('Código de confirmação incorreto. Nada foi alterado.');
    return;
  }
  const button = document.getElementById('drawerRetirarBtn');
  if (button) { button.disabled = true; button.textContent = 'Retirando…'; }
  try {
    const response = await fetch(`${LOCAL_PANEL_API}/api/acervo/retirar`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ codigo, confirmacao }),
    });
    const data = await response.json().catch(() => ({}));
    if (!response.ok || !data.ok) throw new Error(data.erro || 'Não foi possível retirar a fonte.');
    window.DADOS_INVENTARIO = (window.DADOS_INVENTARIO || []).filter(item => String(item.codigo) !== codigo);
    window.DADOS_PDFS = (window.DADOS_PDFS || []).filter(item => item.arquivo !== drawerArticle.arquivo);
    if (window.DADOS_FICHAMENTOS) {
      window.DADOS_FICHAMENTOS.fichamentos = (window.DADOS_FICHAMENTOS.fichamentos || [])
        .filter(item => String(item.codigo) !== codigo);
    }
    delete edits[codigo]; delete lidos[codigo]; saveEdits(); saveLidos();
    closeDrawer(); renderArticles(); updateKpis(getMergedData());
    alert(data.publicado
      ? `#${codigo} retirado do Acervo e arquivado com segurança.`
      : `#${codigo} retirado localmente. Publicação pendente: ${data.erro_publicacao || data.aviso}`);
  } catch (error) {
    alert(error.message || 'Falha ao retirar a fonte.');
  } finally {
    if (button) { button.disabled = false; button.textContent = 'Retirar do Acervo'; }
  }
}

function openDrawer(article) {
  drawerArticle = article;
  const overlay = document.getElementById('drawerOverlay');
  if (!overlay) return;

  exitEditMode();
  renderDrawerView(article);

  overlay.classList.add('open');
  document.body.style.overflow = 'hidden';
}

function renderDrawerView(article) {
  document.getElementById('drawerCode').textContent = `#${article.codigo} (${article.ano || 'Ano não confirmado'})`;
  document.getElementById('drawerTitle').textContent = article.titulo || 'Sem título';
  document.getElementById('drawerTheme').textContent = article.grupo || 'Geral';
  if (document.getElementById('drawerGroup')) document.getElementById('drawerGroup').textContent = article.grupo || 'NÃO CONFIRMADO';
  if (document.getElementById('drawerYear')) document.getElementById('drawerYear').textContent = article.ano || 'Não confirmado';
  if (document.getElementById('drawerFase')) document.getElementById('drawerFase').textContent = article.fase || 'A classificar';
  document.getElementById('drawerNucleo').textContent = article.nucleo || 'Não classificado';
  if (document.getElementById('drawerStatus')) document.getElementById('drawerStatus').textContent = article.status || 'Não iniciado';
  document.getElementById('drawerWhy').textContent = article.porQueLer || 'Não especificado';
  document.getElementById('drawerHowToUse').textContent = article.comoUsar || 'Não especificado';
  document.getElementById('drawerCaution').textContent = article.cautelas || 'Nenhuma cautela registrada';
  document.getElementById('drawerStudyType').textContent = article.tipoEstudo || 'Não especificado';

  const refBox = document.getElementById('drawerRef');
  let refText = article.referencia || '';
  if (refText.includes('## Referência (ABNT)')) {
    const match = refText.match(/## Referência \(ABNT\)\s*\n([\s\S]*?)(?:\n##|\n\*Procedência|$)/);
    if (match) refText = match[1].replace(/^[> ]+/gm, '').replace(/\*\*/g, '').trim();
  }
  if (!refText || refText === 'NAO CONFIRMADO') {
    refText = 'Referência ABNT ainda NÃO CONFIRMADA no artigo original.';
  }
  refBox.textContent = refText;

  const copyBtn = document.getElementById('drawerCopyRefBtn');
  if (copyBtn) {
    copyBtn.onclick = () => {
      navigator.clipboard.writeText(refText).then(() => {
        copyBtn.textContent = 'Copiado!';
        setTimeout(() => { copyBtn.textContent = 'Copiar Referência ABNT'; }, 2000);
      });
    };
  }

  // Fichamento da fonte
  const fichInfo = document.getElementById('drawerFichStatus');
  const verBtn = document.getElementById('drawerVerFichBtn');
  const editBtnFich = document.getElementById('drawerEditarFichBtn');
  const criarBtnFich = document.getElementById('drawerCriarFichBtn');
  const localFichKey = 'pandora_fich_' + article.codigo;
  const hasLocalFich = !!localStorage.getItem(localFichKey);
  const dadosFichs = getActiveFichamentos();
  const cofreFich = dadosFichs.find(f => String(f.codigo) === String(article.codigo) || (article.fichamento && f.arquivo === article.fichamento));
  const hasFich = !!cofreFich || hasLocalFich;

  if (fichInfo) {
    if (hasFich) {
      const nomeArq = (cofreFich && cofreFich.arquivo) || `${article.codigo} — Fichamento.md`;
      fichInfo.innerHTML = `<strong>Disponível:</strong> ${escapeHtml(nomeArq)} ${hasLocalFich ? '<span style="color:var(--accent);font-weight:600">(● Editado localmente)</span>' : '<span style="color:var(--green);font-weight:600">(✔️ No acervo)</span>'}`;
      if (verBtn) {
        verBtn.style.display = 'inline-flex';
        verBtn.onclick = () => {
          closeDrawer();
          if (window.pandoraIrPara) window.pandoraIrPara('tab-fichamentos');
          if (window.abrirFichamentoPorCodigo) window.abrirFichamentoPorCodigo(article.codigo);
        };
      }
      if (editBtnFich) {
        editBtnFich.style.display = 'inline-flex';
        editBtnFich.onclick = () => {
          if (window.abrirEditorFichamento) window.abrirEditorFichamento(article.codigo, article.titulo, article);
        };
      }
      if (criarBtnFich) criarBtnFich.style.display = 'none';
    } else {
      fichInfo.textContent = 'Nenhum fichamento registrado para esta fonte.';
      if (verBtn) verBtn.style.display = 'none';
      if (editBtnFich) editBtnFich.style.display = 'none';
      if (criarBtnFich) {
        criarBtnFich.style.display = 'inline-flex';
        criarBtnFich.onclick = () => {
          if (window.abrirEditorFichamento) window.abrirEditorFichamento(article.codigo, article.titulo, article);
        };
      }
    }
  }

  const fileBox = document.getElementById('drawerFile');
  fileBox.textContent = article.arquivo || 'Arquivo ainda não obtido';

  // Botão PDF — resolve o caminho do inventário para o caminho real no git
  const pdfBtn = document.getElementById('drawerPdfBtn');
  if (pdfBtn) {
    const hasFile = article.arquivo && article.arquivo.trim() !== '' &&
                    !article.arquivo.includes('NAO CONFIRMADO') &&
                    !article.arquivo.includes('NÃO CONFIRMADO');
    if (hasFile) {
      // Tenta encontrar o arquivo em DADOS_PDFS (PDFs no git)
      // pelo mesmo nome de arquivo, ignorando a pasta
      const nomeArquivo = article.arquivo.split('/').pop();
      const pdfsGit = window.DADOS_PDFS || [];
      const encontrado = pdfsGit.find(p => p.arquivo && p.arquivo.split('/').pop() === nomeArquivo);
      const caminhoReal = encontrado ? encontrado.arquivo : null;

      if (caminhoReal) {
        pdfBtn.style.display = 'inline-flex';
        pdfBtn.dataset.pdf = caminhoReal;
        pdfBtn.dataset.nome = article.titulo || '#' + article.codigo;
        pdfBtn.textContent = window.traducaoDoPdf && window.traducaoDoPdf(caminhoReal) ? 'Ler tradução ↗' : 'Abrir PDF ↗';
        pdfBtn.onclick = null;
        const estudar = document.getElementById('drawerEstudarBtn');
        if (estudar) {
          estudar.style.display = 'inline-flex';
          estudar.onclick = () => { closeDrawer(); if (window.pandoraEstudar) window.pandoraEstudar(caminhoReal); };
        }
      } else {
        // PDF não está no repositório: oculta o botão
        pdfBtn.style.display = 'none';
        if (document.getElementById('drawerEstudarBtn')) document.getElementById('drawerEstudarBtn').style.display = 'none';
      }
    } else {
      pdfBtn.style.display = 'none';
      if (document.getElementById('drawerEstudarBtn')) document.getElementById('drawerEstudarBtn').style.display = 'none';
    }
  }

  // Badge "editado localmente"
  const badge = document.getElementById('drawerEditBadge');
  if (badge) badge.style.display = edits[article.codigo] ? 'block' : 'none';

  // Botão "Eu li"
  const drawerLidoBtn = document.getElementById('drawerLidoBtn');
  if (drawerLidoBtn) {
    const isLido = lidos[article.codigo] === true;
    drawerLidoBtn.textContent = isLido ? '✓ Marcado como lido' : 'Marcar como lido';
    drawerLidoBtn.className = 'btn-drawer-lido' + (isLido ? ' btn-lido-ativo' : '');
    drawerLidoBtn.onclick = () => {
      lidos[article.codigo] = !lidos[article.codigo];
      saveLidos();
      const nowLido = lidos[article.codigo] === true;
      drawerLidoBtn.textContent = nowLido ? '✓ Marcado como lido' : 'Marcar como lido';
      drawerLidoBtn.className = 'btn-drawer-lido' + (nowLido ? ' btn-lido-ativo' : '');
      renderArticles();
    };
  }
}

// Campos editáveis: { elementId, dataKey, type, options }
const EDIT_FIELDS = [
  { id: 'drawerTitle',     key: 'titulo',     type: 'input' },
  { id: 'drawerYear',      key: 'ano',        type: 'input' },
  { id: 'drawerGroup',     key: 'grupo',      type: 'input' },
  { id: 'drawerFase',      key: 'fase',       type: 'select', options: ['Ler primeiro', 'Ler depois', 'Ler com cautela', 'Artigo 3 — Qualificação', 'Para conhecimento', 'A classificar'] },
  { id: 'drawerNucleo',    key: 'nucleo',     type: 'select', options: ['Núcleo 1', 'Núcleo 2', 'Qualificação (metodologia)', 'A classificar'] },
  { id: 'drawerStatus',    key: 'status',     type: 'select', options: ['fichamento concluido', 'arquivo obtido', 'ainda nao obtido', 'nao iniciado'] },
  { id: 'drawerStudyType', key: 'tipoEstudo', type: 'input' },
  { id: 'drawerWhy',       key: 'porQueLer',  type: 'textarea' },
  { id: 'drawerHowToUse',  key: 'comoUsar',   type: 'textarea' },
  { id: 'drawerCaution',   key: 'cautelas',   type: 'textarea' },
  { id: 'drawerRef',       key: 'referencia', type: 'textarea' },
];

// O valor que a fonte já tem entra sempre na lista: sem isso o navegador escolheria a primeira
// opção sozinho e salvar outro campo trocaria a fase ou o núcleo sem ninguém pedir.
function editOptions(options, current) {
  const atual = String(current || '');
  return !atual || options.includes(atual) ? options : [atual, ...options];
}

// Só o que difere do acervo vira edição local. Assim as correções que vierem do cofre
// nos outros campos continuam aparecendo.
function editPatch(original, valores) {
  const limpo = valor => String(valor ?? '').replace(/\s+/g, ' ').trim();
  const patch = {};
  Object.entries(valores).forEach(([key, valor]) => {
    const novo = String(valor ?? '').trim() || 'NÃO CONFIRMADO';
    const antes = limpo(original[key]) || 'NÃO CONFIRMADO';
    if (limpo(novo) !== antes) patch[key] = novo;
  });
  return patch;
}

function originalDoAcervo(codigo) {
  return getActiveInventoryData().find(a => String(a.codigo) === String(codigo)) || {};
}

function enterEditMode() {
  if (!drawerArticle) return;

  EDIT_FIELDS.forEach(({ id, key, type, options }) => {
    const el = document.getElementById(id);
    if (!el || el.dataset.editKey) return;
    const currentVal = drawerArticle[key] || '';
    let input;
    if (type === 'select') {
      input = document.createElement('select');
      input.className = 'drawer-edit-select';
      editOptions(options, currentVal).forEach((opt) => {
        const o = document.createElement('option');
        o.value = opt;
        o.textContent = opt;
        input.appendChild(o);
      });
      input.value = currentVal || 'A classificar';
    } else {
      input = document.createElement(type);
      input.className = 'drawer-edit-input';
      input.value = currentVal;
      if (type === 'textarea') input.rows = 3;
    }
    input.dataset.editKey = key;
    input.id = id;
    input.campoOriginal = el;          // volta para o lugar ao salvar ou cancelar
    el.replaceWith(input);
  });

  document.getElementById('drawerEditBtn').style.display = 'none';
  document.getElementById('drawerSaveBtn').style.display = 'inline-flex';
  document.getElementById('drawerCancelBtn').style.display = 'inline-flex';
  document.getElementById('drawerLidoBtn').style.display = 'none';
}

function saveEdit() {
  if (!drawerArticle) return;

  const valores = {};
  EDIT_FIELDS.forEach(({ id, key }) => {
    const el = document.getElementById(id);
    if (el && el.dataset.editKey) valores[key] = el.value;
  });
  aplicarEdicao(drawerArticle.codigo, editPatch(originalDoAcervo(drawerArticle.codigo), valores));
}

function aplicarEdicao(codigo, patch) {
  if (Object.keys(patch).length) edits[codigo] = patch;
  else delete edits[codigo];
  saveEdits();
  drawerArticle = { ...originalDoAcervo(codigo), ...patch };

  exitEditMode();
  renderDrawerView(drawerArticle);
  renderArticles();
  updateKpis(getMergedData());
}

function cancelEdit() {
  exitEditMode();
  if (drawerArticle) renderDrawerView(drawerArticle);
}

function desfazerEdicao() {
  if (!drawerArticle) return;
  if (!confirm('Apagar a edição feita neste navegador e voltar aos dados do acervo?')) return;
  aplicarEdicao(drawerArticle.codigo, {});
}

function exitEditMode() {
  EDIT_FIELDS.forEach(({ id }) => {
    const el = document.getElementById(id);
    if (el && el.campoOriginal) el.replaceWith(el.campoOriginal);
  });

  const editBtn = document.getElementById('drawerEditBtn');
  const saveBtn = document.getElementById('drawerSaveBtn');
  const cancelBtn = document.getElementById('drawerCancelBtn');
  const lidoBtn = document.getElementById('drawerLidoBtn');

  if (editBtn) editBtn.style.display = 'inline-flex';
  if (saveBtn) saveBtn.style.display = 'none';
  if (cancelBtn) cancelBtn.style.display = 'none';
  if (lidoBtn) lidoBtn.style.display = 'inline-flex';
}

function closeDrawer() {
  exitEditMode();
  drawerArticle = null;
  const overlay = document.getElementById('drawerOverlay');
  if (overlay) overlay.classList.remove('open');
  document.body.style.overflow = '';
}

// --------------------------------------------------------------------------
// Utility
// --------------------------------------------------------------------------
function escapeHtml(str) {
  if (!str) return '';
  return String(str)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#039;');
}
