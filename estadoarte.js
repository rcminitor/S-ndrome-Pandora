/* Aba "Estado da Arte": a Tabela 3 da fundamentação (9 critérios × fontes).
   Os dados vêm de dados_estadoarte.js. Quando o Painel de Estudo está ligado no PC
   (http://127.0.0.1:8765), aparece o formulário para incluir ou atualizar uma fonte:
   o painel grava no site e na nota do cofre e publica no GitHub. Só procura o painel
   quando a aba é aberta. */
(function () {
  'use strict';
  const URL_PAINEL = 'http://127.0.0.1:8765';
  const MARCAS = { '✅': 'ok', '◐': 'meio', '✗': 'nao', 'NC': 'nc' };
  const box = document.getElementById('eaConteudo');
  const btn = document.querySelector('[data-tab="tab-estadoarte"]');
  if (!box) return;
  const inventarioAtivo = () => window.PANDORA_ACERVO
    ? window.PANDORA_ACERVO.inventario()
    : (Array.isArray(window.DADOS_INVENTARIO) ? window.DADOS_INVENTARIO : []);
  const codigosAtivos = () => new Set(inventarioAtivo().map((item) => String(item.codigo)));
  const filtrarDados = (origem) => {
    const base = origem || { criterios: [], fontes: [] };
    const ativos = codigosAtivos();
    return { ...base, fontes: (base.fontes || []).filter((fonte) => ativos.has(String(fonte.codigo))) };
  };
  let dados = filtrarDados(window.ESTADO_ARTE);
  let ligado = false;

  const esc = (t) => String(t ?? '').replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
  const rotulo = (c) => (/^\d/.test(c) ? '#' + c : c);
  const marca = (m) => `<span class="ea-m ea-${MARCAS[m] || 'nc'}">${esc(m)}</span>`;

  function tabelaBloco(nome, f, cr) {
    return `<h4 style="margin:1.2rem 0 .4rem">${esc(nome)} <small>(${f.length})</small></h4>
      <div style="overflow-x:auto"><table class="week-table ea-tabela">
      <thead><tr><th>Fonte</th>${cr.map((c) => `<th title="${esc(c.nome)}">${esc(c.id)}</th>`).join('')}</tr></thead>
      <tbody>${f.map((x) => `<tr><td><strong>${esc(rotulo(x.codigo))}</strong> ${esc(x.titulo)}</td>${cr.map((c) => {
        const m = x.marcas[c.id] || { m: 'NC', txt: '' };
        return `<td>${marca(m.m)} ${esc(m.txt)}</td>`;
      }).join('')}</tr>`).join('')}</tbody></table></div>`;
  }

  function tabela() {
    const f = dados.fontes, cr = dados.criterios;
    if (!f.length) return '<p>Nenhuma fonte na tabela ainda.</p>';
    const ids = new Set(blocos().map((b) => b.id));
    const grupos = blocos().map((b) => [b.nome, f.filter((x) => x.bloco === b.id)]);
    grupos.push(['Sem bloco', f.filter((x) => !ids.has(x.bloco))]);
    return `<p><small><b>Critérios:</b> ${cr.map((c) => `<b>${esc(c.id)}</b> ${esc(c.nome)}`).join(' · ')}.
      O agrupamento em blocos é proposta da tese, não dos autores.</small></p>
      ${grupos.filter(([, g]) => g.length).map(([n, g]) => tabelaBloco(n, g, cr)).join('')}`;
  }

  // Referências matemáticas e estatísticas (códigos M do inventário). Sustentam o método,
  // não entram na matriz de critérios (que avalia estudos com gatos).
  const ehFundamento = (cod) => /^M\d+$/.test(String(cod));
  function fundamentos() {
    const itens = inventarioAtivo().filter((i) => ehFundamento(i.codigo))
      .sort((a, b) => Number(String(a.codigo).slice(1)) - Number(String(b.codigo).slice(1)));
    if (!itens.length) return '';
    return `<div class="card" style="margin-top:24px">
      <h3 class="card-title">Fundamentos matemáticos e estatísticos <small>(${itens.length})</small></h3>
      <p>Referências de método (estimação, ausência de dados, calibração, convergência). Elas sustentam a metodologia da tese e por isso ficam fora da matriz de critérios, que avalia estudos sobre gatos.</p>
      <div style="overflow-x:auto"><table class="week-table ea-tabela">
      <thead><tr><th>Fonte</th><th>Tipo</th><th>Para que serve na tese</th><th>Fichamento</th></tr></thead>
      <tbody>${itens.map((i) => `<tr>
        <td><strong>${esc(i.codigo)}</strong> ${esc(i.titulo)}${i.ano ? ` (${esc(i.ano)})` : ''}${/NÃO CONFIRMADO/.test(i.cautelas || '') ? ' <span class="ea-m ea-nc">NÃO CONFIRMADO</span>' : ''}</td>
        <td>${esc(i.tipoEstudo || '')}</td>
        <td>${esc(i.porQueLer || '')}</td>
        <td>${esc(i.status || '')}</td></tr>`).join('')}</tbody></table></div>
    </div>`;
  }

  const blocos = () => (dados.blocos && dados.blocos.length ? dados.blocos : [
    { id: '1', nome: 'Bloco 1 — clínica, fisiologia e biomarcadores' },
    { id: '2', nome: 'Bloco 2 — epidemiologia, ambiente e comportamento' },
    { id: '3', nome: 'Bloco 3 — sensores, vídeo e IA' }]);

  function formulario() {
    if (!ligado) {
      return `<div class="content-card" style="margin-top:24px"><h3 class="card-title">Incluir uma leitura na tabela</h3>
        <p>O formulário aparece quando o <b>Painel de Estudo</b> está ligado no seu PC (<code>Iniciar painel.bat</code>). Se o navegador pedir acesso à rede local, clique em <b>Permitir</b>.</p>
        <button class="pn-btn" type="button" id="eaTentar">Tentar de novo</button></div>`;
    }
    const opts = ['NC', '✗', '◐', '✅'].map((m) => `<option>${m}</option>`).join('');   // começa em NC: nada sem conferência
    return `<div class="content-card" style="margin-top:24px"><h3 class="card-title">Incluir ou atualizar uma leitura</h3>
      <p>Marque cada critério <b>depois de conferir no PDF</b>. ✅ e ◐ só são aceitos com a página na justificativa (ex.: <code>20 gatos com FIC (p. 68)</code>). Sem conferência, use <b>NC</b>. Para editar uma fonte que já está na tabela, escolha o código dela: os campos se preenchem.</p>
      <form id="eaForm">
        <div class="pn-grid-2">
          <label>Código do inventário <input name="codigo" list="eaCodigos" required placeholder="ex.: 50 ou S4"></label>
          <label>Título curto <input name="titulo" required placeholder="Autor (ano) — título"></label>
        </div>
        <label style="display:block;margin-top:8px">Bloco temático (proposta da tese) <select name="bloco" required>
          <option value="">— escolha —</option>${blocos().map((b) => `<option value="${esc(b.id)}">${esc(b.nome)}</option>`).join('')}</select></label>
        <datalist id="eaCodigos">${inventarioAtivo().map((i) => `<option value="${esc(i.codigo)}">${esc(i.titulo || '')}</option>`).join('')}</datalist>
        <table class="week-table ea-tabela" style="margin-top:12px"><tbody>
        ${dados.criterios.map((c) => `<tr><td><strong>${esc(c.id)}.</strong> ${esc(c.nome)}</td>
          <td><select name="m_${c.id}">${opts}</select></td>
          <td style="width:60%"><input name="t_${c.id}" style="width:100%" placeholder="justificativa com página"></td></tr>`).join('')}
        </tbody></table>
        <div id="eaErros" class="pn-warn" hidden></div>
        <button class="pn-btn pn-btn-primary" type="submit">Salvar no site e no cofre</button>
        <span id="eaStatus"></span>
      </form></div>`;
  }

  function preencher(form, cod) {
    const f = dados.fontes.find((x) => x.codigo === cod);
    const inv = inventarioAtivo().find((i) => String(i.codigo) === String(cod));
    if (!form.titulo.value && inv) form.titulo.value = inv.titulo || '';
    if (!f) return;
    form.titulo.value = f.titulo;
    form.bloco.value = f.bloco || '';
    dados.criterios.forEach((c) => {
      form['m_' + c.id].value = f.marcas[c.id].m;
      form['t_' + c.id].value = f.marcas[c.id].txt;
    });
  }

  async function salvar(ev) {
    ev.preventDefault();
    const form = ev.target, st = document.getElementById('eaStatus'), er = document.getElementById('eaErros');
    const corpo = { codigo: form.codigo.value.trim().replace(/^#/, ''), titulo: form.titulo.value.trim(), bloco: form.bloco.value, marcas: {} };
    if (ehFundamento(corpo.codigo)) {
      er.textContent = 'Fontes M são fundamentos matemáticos: aparecem na seção própria, fora da matriz de critérios.';
      er.hidden = false;
      return;
    }
    if (!codigosAtivos().has(corpo.codigo)) {
      er.textContent = 'Código fora do acervo publicado. Sem PDF válido, a fonte não entra no Estado da Arte.';
      er.hidden = false;
      return;
    }
    dados.criterios.forEach((c) => { corpo.marcas[c.id] = { m: form['m_' + c.id].value, txt: form['t_' + c.id].value.trim() }; });
    st.textContent = 'Salvando…'; er.hidden = true;
    try {
      const r = await fetch(URL_PAINEL + '/api/estadoarte', { method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(corpo), targetAddressSpace: 'loopback' });
      const j = await r.json();
      if (!j.ok) { er.innerHTML = (j.erros || ['Não salvou.']).map(esc).join('<br>'); er.hidden = false; st.textContent = ''; return; }
      dados = filtrarDados(j.dados); render();
      document.getElementById('eaStatus').textContent = `Fonte ${rotulo(corpo.codigo)} salva no cofre. O site público atualiza em alguns minutos.`;
    } catch (e) { st.textContent = 'O painel não respondeu.'; }
  }

  async function ping() {
    const ctl = new AbortController();
    const t = setTimeout(() => ctl.abort(), 2500);
    try {
      const r = await fetch(URL_PAINEL + '/api/estadoarte', { signal: ctl.signal, targetAddressSpace: 'loopback' });
      if (!r.ok) return false;
      dados = filtrarDados(await r.json());
      return true;
    } catch (e) { return false; } finally { clearTimeout(t); }
  }

  function render() {
    const badge = document.getElementById('eaCount');
    if (badge) {
      badge.textContent = dados.fontes.length;
      badge.title = `${dados.fontes.length} fontes avaliadas na matriz de estado da arte`;
    }
    box.innerHTML = `<div class="card">
      <h3 class="card-title">Estado da arte por critérios</h3>
      <p>Os critérios representam os focos desta tese sobre monitoramento contínuo de gatos com Síndrome de Pandora. <strong>Os critérios e a divisão por núcleo são propostas do autor da tese, não dos autores citados.</strong> Cada marca positiva ou parcial deve trazer a página do PDF que a sustenta.</p>
      <p><span class="ea-m ea-ok">✅</span> atende · <span class="ea-m ea-meio">◐</span> em parte · <span class="ea-m ea-nao">✗</span> não atende · <span class="ea-m ea-nc">NC</span> NÃO CONFIRMADO</p>
      ${tabela()}
      <p style="margin-top:1rem"><strong>Leitura (hipótese, não conclusão):</strong> a lacuna só pode ser confirmada depois da leitura do bloco tecnológico e de uma busca sistemática completa.</p>
      <p><small>Fonte: <code>dados_estadoarte.js</code>, sincronizado com <code>Notas/Fundamentação — Estado da arte.md</code>.</small></p>
    </div>${fundamentos()}${formulario()}`;
    const form = document.getElementById('eaForm');
    if (form) {
      form.addEventListener('submit', salvar);
      form.codigo.addEventListener('change', () => preencher(form, form.codigo.value.trim().replace(/^#/, '')));
    }
    const t = document.getElementById('eaTentar');
    if (t) t.addEventListener('click', verificar);
  }

  async function verificar() { ligado = await ping(); render(); }

  render();
  if (btn) btn.addEventListener('click', () => { if (!ligado) verificar(); });
  if (location.hash === '#tab-estadoarte') verificar();
})();
