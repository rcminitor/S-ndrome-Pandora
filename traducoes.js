/* Aba "Estudo": lista das traduções dos artigos em inglês para leitura.
   Os PDFs traduzidos ficam no Google Drive do Romulo, na pasta privada "Traduções".
   Este arquivo só monta links para o Drive: nenhum texto de artigo passa pelo site,
   e quem não for o dono do Drive vê apenas o pedido de acesso do Google. */
(function () {
  'use strict';
  const alvo = document.getElementById('agTraducoes');
  const T = window.DADOS_TRADUCOES;
  if (!alvo || !T || !Array.isArray(T.itens) || !T.itens.length) return;

  const ID_DRIVE = /^[A-Za-z0-9_-]{20,}$/;
  const drive = (id) => ID_DRIVE.test(String(id || '')) ? `https://drive.google.com/file/d/${id}/view` : '';
  const pastaDrive = ID_DRIVE.test(String(T.pasta_drive || '')) ? `https://drive.google.com/drive/folders/${T.pasta_drive}` : '';
  const esc = (t) => String(t).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const titulo = (t) => String(t).replace(/[_]+/g, ' ').replace(/\s{2,}/g, ' ').trim();

  const grupos = new Map();
  T.itens.forEach((i) => {
    const g = String(i.pasta || '').replace(/^PDF\//, '') || 'Outros';
    if (!grupos.has(g)) grupos.set(g, []);
    grupos.get(g).push(i);
  });

  function linha(i) {
    const trad = drive(i.traducao);
    const orig = drive(i.original);
    if (!trad) return '';
    return `<li class="tr-item" data-busca="${esc((i.nome + ' ' + i.pasta).toLowerCase())}">
      <span class="tr-nome">${esc(titulo(i.nome))}</span>
      <span class="tr-links">
        <a class="pn-btn pn-btn-primary" href="${trad}" target="_blank" rel="noopener">Ler tradução ↗</a>
        ${orig ? `<a class="pn-btn" href="${orig}" target="_blank" rel="noopener">Original ↗</a>` : ''}
      </span>
    </li>`;
  }

  alvo.innerHTML = `
    <div class="content-card tr-card" style="margin-bottom:18px">
      <div class="pn-card-head">
        <h3 class="card-title">Traduções para leitura</h3>
        <span class="pn-muted">${T.itens.length} artigos em português</span>
      </div>
      <p class="pn-muted" style="margin:6px 0 12px">Abrem no seu Google Drive, onde só você tem acesso. Servem para ler; antes de citar, confira no PDF original.
        ${drive(T.glossario) ? `<a href="${drive(T.glossario)}" target="_blank" rel="noopener">Glossário de termos ↗</a>` : ''}
        ${pastaDrive ? ` · <a href="${pastaDrive}" target="_blank" rel="noopener">Pasta Traduções ↗</a>` : ''}</p>
      <input class="pn-input tr-busca" id="trBusca" type="search" placeholder="Procurar artigo pelo nome…" aria-label="Procurar tradução">
      <div class="tr-grupos">
        ${[...grupos.entries()].map(([g, itens]) => `
          <details class="tr-grupo">
            <summary><b>${esc(g)}</b> <span class="pn-muted">(${itens.length})</span></summary>
            <ul class="tr-lista">${itens.map(linha).join('')}</ul>
          </details>`).join('')}
      </div>
      <p class="pn-muted tr-vazio" hidden>Nenhuma tradução com esse nome.</p>
    </div>`;

  const busca = document.getElementById('trBusca');
  const vazio = alvo.querySelector('.tr-vazio');
  busca.addEventListener('input', () => {
    const q = busca.value.trim().toLowerCase();
    let total = 0;
    alvo.querySelectorAll('.tr-grupo').forEach((g) => {
      let n = 0;
      g.querySelectorAll('.tr-item').forEach((li) => {
        const ok = !q || li.dataset.busca.includes(q);
        li.hidden = !ok;
        if (ok) n++;
      });
      g.hidden = n === 0;
      g.open = Boolean(q) && n > 0;
      total += n;
    });
    vazio.hidden = total > 0;
  });
})();
