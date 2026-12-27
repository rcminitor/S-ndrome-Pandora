/* Leitura ativa da aba Estudo: um artigo por vez, o mesmo em todas as telas.
   Aqui ficam a escolha (guardada neste navegador), a ordem sugerida e a barra do topo.
   Quem usa a escolha lê window.pandoraFoco.artigo() e escuta o evento "pandora:foco". */
(function () {
  'use strict';

  // --- regras (sem tela, testadas em tests/test_estudo_foco.py) --------------------------------
  const nomePdf = (caminho) => String(caminho || '').split(/[\\/]/).pop().replace(/\.pdf$/i, '').toLowerCase();

  // Junta o acervo com o Guia de leitura. Artigo do acervo fora do guia entra sem grupo.
  function juntar(inventario, guiaPdfs) {
    const porCodigo = new Map(), porPdf = new Map();
    guiaPdfs.forEach((g) => {
      if (g.codigo) porCodigo.set(String(g.codigo), g);
      if (g.arquivo) porPdf.set(nomePdf(g.arquivo), g);
    });
    return inventario.filter((i) => i && /\.pdf$/i.test(String(i.arquivo || ''))).map((i) => {
      const g = porCodigo.get(String(i.codigo)) || porPdf.get(nomePdf(i.arquivo)) || {};
      return {
        codigo: String(i.codigo || '').trim(), arquivo: i.arquivo,
        titulo: i.titulo || g.titulo || nomePdf(i.arquivo), autor: g.autor || '', ano: i.ano || g.ano || '',
        grupo: g.grupo || '', ordem: g.ordem || 999, motivo: g.motivo || '', citado_por: Number(g.citado_por) || 0,
        destinos: g.destinos || (/^Artigo 3\b/.test(i.fase || '') ? ['A3'] : []),
      };
    });
  }

  // Posição na ordem de estudo; null = não sugerir (já concluído ou fora do foco).
  // No grupo B e no C o guia pede só trechos: "li uma parte" já conclui.
  function etapa(artigo, marca) {
    const estado = (marca && marca.estado) || 'nao_lido';
    const soTrechos = artigo.grupo === 'B' || artigo.grupo === 'C';
    if (estado === 'inteiro' || artigo.grupo === 'D' || (estado === 'parte' && soTrechos)) return null;
    if (estado === 'parte') return 0;
    return { A: 1, B: 2, '': 3, C: 4 }[artigo.grupo] ?? 3;
  }

  function ordenar(artigos, marcaDe, destino) {
    return artigos
      .filter((a) => !destino || destino === 'todos' || a.destinos.includes(destino))
      .map((a) => ({ a, e: etapa(a, marcaDe(a)) }))
      .filter((x) => x.e !== null)
      .sort((x, y) => x.e - y.e || x.a.ordem - y.a.ordem || y.a.citado_por - x.a.citado_por
        || x.a.codigo.localeCompare(y.a.codigo, 'pt-BR', { numeric: true }))
      .map((x) => x.a);
  }

  function porQue(artigo, marca) {
    const e = etapa(artigo, marca);
    if (e === 0) return `Você já começou este${marca.paginas_lidas ? ` (p. ${marca.paginas_lidas})` : ''}: termine antes de abrir outro.`;
    if (e === 1) return `Grupo A do seu guia, posição ${artigo.ordem}: ler inteiro.`;
    if (e === 2) return `Grupo B do seu guia: ler os trechos marcados.${artigo.citado_por ? ` Citado por ${artigo.citado_por} artigo(s) do acervo.` : ''}`;
    if (e === 3) return 'Está no acervo, mas ainda sem grupo no guia de leitura.';
    if (e === 4) return 'Grupo C do seu guia: só consulta.';
    return artigo.grupo === 'D' ? 'Grupo D do seu guia: fora do foco.' : 'Você já marcou esta leitura.';
  }
  // --- fim das regras ---------------------------------------------------------------------------

  const barra = document.getElementById('estudoFoco');
  const pane = document.getElementById('tab-agentes');
  if (!barra || !pane) return;

  const CHAVE = 'pandora_estudo_foco_v1';
  const ROTULO = { nao_lido: 'Não li', parte: 'Li uma parte', inteiro: 'Li inteiro' };
  const esc = (t) => String(t ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

  const ARTIGOS = juntar(
    window.PANDORA_ACERVO ? window.PANDORA_ACERVO.inventario() : (window.DADOS_INVENTARIO || []),
    (window.DADOS_LEITURA && window.DADOS_LEITURA.pdfs) || []);
  const achar = (codigo) => ARTIGOS.find((a) => a.codigo === String(codigo)) || null;
  const marcaDe = (a) => (window.pandoraLeitura ? window.pandoraLeitura.marcaDe(a) : { estado: 'nao_lido', paginas_lidas: '' });

  let atual = null;
  let tela = 'ajudante';
  try { atual = achar(localStorage.getItem(CHAVE)); } catch (e) { /* sem armazenamento */ }

  function guardar() {
    try {
      if (atual) localStorage.setItem(CHAVE, atual.codigo); else localStorage.removeItem(CHAVE);
    } catch (e) { window.pandoraNaoGravou?.(); }
  }

  function mudar(novo) {
    atual = novo;
    guardar();
    desenhar();
    document.dispatchEvent(new CustomEvent('pandora:foco', { detail: atual }));
  }

  const nome = (a) => `#${a.codigo} — ${a.titulo}${a.autor || a.ano ? ` (${[a.autor, a.ano].filter(Boolean).join(', ')})` : ''}`;

  function desenhar() {
    pane.classList.toggle('em-foco', Boolean(atual));
    barra.hidden = !atual && tela === 'ajudante';       // a tela de escolha já mostra a sugestão
    if (!atual) {
      const [s] = ordenar(ARTIGOS, marcaDe);
      barra.innerHTML = `
        <div class="ef-texto"><span class="ef-rotulo">Nenhuma leitura escolhida</span>
          ${s ? `<strong>Sugestão: ${esc(nome(s))}</strong><small>${esc(porQue(s, marcaDe(s)))}</small>` : '<strong>Nada pendente no guia.</strong>'}</div>
        <div class="pn-actions pn-wrap">
          ${s ? `<button type="button" class="pn-btn pn-btn-primary pn-btn-sm" data-foco-estudar="${esc(s.codigo)}">Estudar este</button>` : ''}
          <button type="button" class="pn-btn pn-btn-sm" data-foco="trocar">Escolher outro</button>
        </div>`;
      return;
    }
    const m = marcaDe(atual);
    const ligado = Boolean(window.pandoraLeitura && window.pandoraLeitura.ligado());
    const concluida = etapa(atual, m) === null && m.estado !== 'nao_lido';
    const proxima = concluida ? ordenar(ARTIGOS, marcaDe).find((a) => a.codigo !== atual.codigo) : null;
    barra.innerHTML = `
      <div class="ef-texto"><span class="ef-rotulo">Leitura ativa: todas as telas abaixo mostram só este artigo</span>
        <strong>${esc(nome(atual))}</strong>
        ${proxima ? `<small>Leitura concluída. Próxima sugerida: ${esc(nome(proxima))}</small>` : ''}</div>
      <div class="pn-actions pn-wrap">
        <select class="pn-select-field ef-marca" data-foco-marca aria-label="O que você leu deste artigo" ${ligado ? '' : 'disabled title="Ligue o Painel de Estudo no PC para marcar: a marcação fica no cofre."'}>
          ${Object.entries(ROTULO).map(([v, r]) => `<option value="${v}" ${m.estado === v ? 'selected' : ''}>${r}</option>`).join('')}
        </select>
        ${m.estado === 'parte' ? `<input class="pn-input ef-paginas" data-foco-paginas value="${esc(m.paginas_lidas || '')}" placeholder="Páginas lidas (ex.: 1-4)" aria-label="Páginas lidas" ${ligado ? '' : 'disabled'}>` : ''}
        ${proxima ? `<button type="button" class="pn-btn pn-btn-primary pn-btn-sm" data-foco-estudar="${esc(proxima.codigo)}">Estudar a próxima</button>` : ''}
        <button type="button" class="pn-btn pn-btn-sm" data-foco="trocar">Trocar leitura</button>
        <button type="button" class="pn-btn pn-btn-sm" data-foco="limpar">Ver todo o acervo</button>
      </div>`;
  }

  window.pandoraFoco = {
    artigo: () => atual,
    artigos: () => ARTIGOS,
    achar,
    ordem: (destino) => ordenar(ARTIGOS, marcaDe, destino),
    porQue: (a) => porQue(a, marcaDe(a)),
    marca: marcaDe,
    escolher(codigo) {
      const a = achar(codigo);
      if (a) mudar(a);
      return Boolean(a);
    },
    limpar: () => mudar(null),
  };

  document.addEventListener('click', (e) => {
    const estudar = e.target.closest('[data-foco-estudar]');
    if (estudar) {
      if (window.pandoraFoco.escolher(estudar.dataset.focoEstudar)) window.pandoraEstudoVer?.('ajudante');
      return;
    }
    const b = e.target.closest('[data-foco]');
    if (!b) return;
    if (b.dataset.foco === 'limpar') window.pandoraFoco.limpar();
    else {
      window.pandoraEstudoVer?.('ajudante');
      document.dispatchEvent(new CustomEvent('pandora:foco-trocar'));
    }
  });

  barra.addEventListener('change', async (e) => {
    if (!atual) return;
    const artigo = atual, m = marcaDe(artigo);
    if (e.target.matches('[data-foco-marca]')) {
      const estado = e.target.value;
      const ok = await window.pandoraLeitura.marcar(artigo, estado, estado === 'parte' ? m.paginas_lidas : '');
      if (ok && estado === 'parte') barra.querySelector('[data-foco-paginas]')?.focus();
    } else if (e.target.matches('[data-foco-paginas]')) {
      const ok = await window.pandoraLeitura.marcar(artigo, 'parte', e.target.value);
      if (ok) window.pandoraToast?.('Páginas salvas no cofre.');
    }
  });

  document.addEventListener('pandora:estudo-ver', (e) => { tela = e.detail; desenhar(); });
  document.addEventListener('pandora:marcas', desenhar);            // leitura.js: marcações lidas ou gravadas
  document.addEventListener('DOMContentLoaded', desenhar);          // depois de todos os scripts da página
  desenhar();
})();
