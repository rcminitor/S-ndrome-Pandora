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
        paginas: Number(g.paginas_pdf) || 0,
        trechos: [...new Set((g.paragrafos || []).map((p) => Number(p.pdf)).filter(Boolean))].sort((x, y) => x - y),
      };
    });
  }

  // Posição na ordem de estudo; null = não sugerir (já concluído ou fora do foco).
  // Marcou "li uma parte" ou "li inteiro", em qualquer grupo: sai da leitura.
  function etapa(artigo, marca) {
    const estado = (marca && marca.estado) || 'nao_lido';
    if (estado !== 'nao_lido') return null;
    return { A: 1, B: 2, '': 3, C: 4, D: 5 }[artigo.grupo] ?? 3;
  }

  function ordenar(artigos, marcaDe, destino) {
    return artigos
      .filter((a) => !destino || destino === 'todos' || a.destinos.includes(destino))
      .map((a) => ({ a, e: etapa(a, marcaDe(a)) }))
      .filter((x) => x.e !== null)
      .sort((x, y) => x.e - y.e || x.a.ordem - y.a.ordem || (x.a.relev || 4) - (y.a.relev || 4) || y.a.citado_por - x.a.citado_por
        || x.a.codigo.localeCompare(y.a.codigo, 'pt-BR', { numeric: true }))
      .map((x) => x.a);
  }

  function porQue(artigo, marca) {
    const e = etapa(artigo, marca);
    if (e === 1) return 'Grupo A do seu guia: ler inteiro.';
    if (e === 2) return `Grupo B do seu guia: ler os trechos marcados.${artigo.citado_por ? ` Citado por ${artigo.citado_por} artigo(s) do acervo.` : ''}`;
    if (e === 3) return 'O guia ainda não deu grupo a este: a posição segue a relevância que a IA deu.';
    if (e === 4) return 'Grupo C do seu guia: só consulta.';
    if (e === 5) return 'Grupo D do seu guia: fora do foco, por isso fica no fim.';
    return 'Você já marcou esta leitura.';
  }
  // O que fazer com o artigo, em uma linha.
  function acao(artigo) {
    const t = artigo.trechos || [];
    if (artigo.grupo === 'A') return `Ler inteiro${artigo.paginas ? ` (${artigo.paginas} páginas)` : ''}`;
    if (artigo.grupo === 'B') return t.length ? `Ler só os trechos: p. ${t.slice(0, 12).join(', ')}${t.length > 12 ? '…' : ''}` : 'Ler só os trechos';
    if (artigo.grupo === 'C') return 'Só consultar quando for escrever sobre o tema';
    if (artigo.grupo === 'D') return 'Fora do foco: por último';
    // Fora do guia, a recomendação da IA ou, sem ela, a relevância que ela deu (1 alta, 2 média, 3 baixa), como em valeLer.
    if (artigo.vale === 'inteiro') return `Ler inteiro${artigo.paginas ? ` (${artigo.paginas} páginas)` : ''}`;
    if (artigo.vale === 'partes') return 'Ler só partes: a IA diz quais em “Não sei se vale ler”';
    if (artigo.relev === 3) return 'Só consultar quando for escrever sobre o tema';
    if (artigo.relev < 3) return `Ler só partes${(artigo.destinos || []).includes('A3') ? ': comece pelo método' : ''}`;
    return 'Ainda sem grupo no guia';
  }
  // Separa a lista em blocos (dados_blocos.js), cada artigo em um só. O que a IA ainda não separou vai para o fim.
  function porBloco(lista, blocos) {
    const de = new Map();
    blocos.forEach((b) => b.codigos.forEach((c) => { if (!de.has(c)) de.set(c, b); }));
    const resto = { id: 'sem', nome: 'Ainda sem bloco' };
    return [...blocos, resto]
      .map((b) => ({ id: b.id, nome: b.nome, itens: lista.filter((a) => (de.get(a.codigo) || resto) === b) }))
      .filter((b) => b.itens.length);
  }

  // SOS "Não sei se vale ler": vale o grupo do guia; sem grupo, a recomendação da IA (vale_ler) ou a relevância que ela deu.
  // `ia` é o item da leitura comentada; null = a IA ainda não tem o que dizer.
  function valeLer(artigo, ia) {
    const relevancia = (ia && ia.relevancia) || '';
    if (!artigo.grupo && !relevancia) return null;
    const motivo = [artigo.grupo && `Grupo ${artigo.grupo} do seu guia de leitura.`,
      relevancia && `Relevância ${relevancia} para a tese, na leitura da IA.`].filter(Boolean).join(' ');
    const dica = (!artigo.grupo && ia.vale_ler) || {};
    const inteiro = `Vale ler inteiro${artigo.paginas ? ` (${artigo.paginas} páginas)` : ''}.`;
    if (dica.decisao) {
      const decisao = { inteiro: inteiro.replace(/\.$/, ';'), partes: 'Vale ler só partes:', 'agora não': 'Não agora: consulte quando for escrever sobre o tema;' }[dica.decisao];
      return { decisao, trechos: dica.trechos || '', paginas: [], motivo };
    }
    if (artigo.grupo === 'A') return { decisao: inteiro, paginas: [], motivo };
    if (artigo.grupo ? artigo.grupo === 'B' : relevancia !== 'baixa') {
      const usos = ((ia && ia.onde_usar) || []).flatMap((u) => u.paginas_pdf || []);
      const paginas = artigo.trechos.length ? artigo.trechos : [...new Set(usos)].sort((x, y) => x - y);
      return { decisao: 'Vale ler só partes:', paginas: paginas.slice(0, 12), motivo };
    }
    return { decisao: artigo.grupo === 'D' ? 'Não agora: está fora do foco da tese.' : 'Não agora: consulte quando for escrever sobre o tema.', paginas: [], motivo };
  }
  // --- fim das regras ---------------------------------------------------------------------------

  const barra = document.getElementById('estudoFoco');
  if (!barra) return;

  const CHAVE = 'pandora_estudo_foco_v1';
  const CHAVE_FECHADOS = 'pandora_blocos_fechados_v1';      // { bloco: quando ele fechou com a escrita dele }
  const ROTULO = { nao_lido: 'Não li', parte: 'Li uma parte', inteiro: 'Li inteiro' };
  const esc = (t) => String(t ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

  const ARTIGOS = juntar(
    window.PANDORA_ACERVO ? window.PANDORA_ACERVO.inventario() : (window.DADOS_INVENTARIO || []),
    (window.DADOS_LEITURA && window.DADOS_LEITURA.pdfs) || []);
  const achar = (codigo) => ARTIGOS.find((a) => a.codigo === String(codigo)) || null;
  const marcaDe = (a) => (window.pandoraLeitura ? window.pandoraLeitura.marcaDe(a) : { estado: 'nao_lido', paginas_lidas: '' });

  // Leitura comentada = a IA já leu o artigo (é preparação; não conta como leitura dele).
  const IA = new Map(((window.DADOS_LEITURA_COMENTADA && window.DADOS_LEITURA_COMENTADA.itens) || [])
    .map((i) => [String(i.codigo), i]));
  ARTIGOS.forEach((a) => {
    const ia = IA.get(a.codigo) || {};
    a.relev = { alta: 1, 'média': 2, baixa: 3 }[ia.relevancia] || 4;
    a.vale = (ia.vale_ler || {}).decisao;
    a.paginas = a.paginas || ia.paginas_pdf;      // fora do guia, o total vem da leitura da IA
  });
  const BLOCOS = (window.DADOS_BLOCOS && window.DADOS_BLOCOS.blocos) || [];
  const fechados = () => { try { return JSON.parse(localStorage.getItem(CHAVE_FECHADOS)) || {}; } catch (e) { return {}; } };
  const sugestao = () => ordenar(ARTIGOS, marcaDe)[0] || null;

  const jaLida = (a) => etapa(a, marcaDe(a)) === null;
  let escolhida = null;       // a que ele escolheu; sem escolha, vale a primeira da fila
  let relendo = null;         // escolhida de propósito mesmo já lida
  let recem = null;           // acabou de marcar: fica numa linha para anotar páginas ou desfazer
  try { escolhida = achar(localStorage.getItem(CHAVE)); } catch (e) { /* sem armazenamento */ }
  soltarLida();
  let atual = escolhida || sugestao();

  // A escolha que ele já leu não continua como leitura atual.
  function soltarLida() {
    if (!escolhida || escolhida === relendo || !jaLida(escolhida)) return;
    escolhida = null;
    guardar();
  }

  function guardar() {
    try {
      if (escolhida) localStorage.setItem(CHAVE, escolhida.codigo); else localStorage.removeItem(CHAVE);
    } catch (e) { window.pandoraNaoGravou?.(); }
  }

  const avisarFoco = () => document.dispatchEvent(new CustomEvent('pandora:foco', { detail: atual }));

  function mudar(novo) {
    escolhida = novo;
    relendo = novo && jaLida(novo) ? novo : null;
    recem = null;
    atual = novo || sugestao();
    guardar();
    desenhar();
    avisarFoco();
  }

  // As marcações do cofre chegam depois: sem escolha dele, a sugestão acompanha.
  function atualizar() {
    soltarLida();
    const nova = escolhida || sugestao();
    const mudou = nova !== atual;
    atual = nova;
    desenhar();
    if (mudou) avisarFoco();
  }

  const nome = (a) => `#${a.codigo} — ${a.titulo}${a.autor || a.ano ? ` (${[a.autor, a.ano].filter(Boolean).join(', ')})` : ''}`;

  const ligado = () => Boolean(window.pandoraLeitura && window.pandoraLeitura.ligado());
  const travado = () => (ligado() ? '' : 'disabled title="Ligue o Painel de Estudo no PC para marcar: a marcação fica no cofre."');
  const campoMarca = (m) => `<select class="pn-select-field ef-marca" data-foco-marca aria-label="O que você leu deste artigo" ${travado()}>
          ${Object.entries(ROTULO).map(([v, r]) => `<option value="${v}" ${m.estado === v ? 'selected' : ''}>${r}</option>`).join('')}
        </select>
        ${m.estado === 'parte' ? `<input class="pn-input ef-paginas" data-foco-paginas value="${esc(m.paginas_lidas || '')}" placeholder="Páginas lidas (ex.: 1-4)" aria-label="Páginas lidas" ${travado()}>` : ''}`;
  const linhaRecem = () => (recem && recem !== atual
    ? `<div class="pn-actions pn-wrap ef-recem" data-recem><small>Saiu da leitura: ${esc(nome(recem))}</small>${campoMarca(marcaDe(recem))}</div>`
    : '');

  function desenhar() {
    if (!atual) {
      barra.innerHTML = '<div class="ef-texto"><strong>Você já leu a fila toda.</strong></div>' + linhaRecem();
      return;
    }
    const m = marcaDe(atual);
    const concluida = etapa(atual, m) === null && m.estado !== 'nao_lido';
    const proxima = concluida ? ordenar(ARTIGOS, marcaDe).find((a) => a.codigo !== atual.codigo) : null;
    const fila = ordenar(ARTIGOS, marcaDe);
    const n = fila.indexOf(atual) + 1;
    const lugar = n ? `${n}º de ${fila.length}` : 'já lido';
    barra.innerHTML = `
      <div class="ef-texto">
        <span class="ef-rotulo">1. Decidir · ${escolhida ? 'você está estudando' : 'leia agora'} · ${lugar}</span>
        <strong class="ef-acao">${esc(acao(atual))}</strong>
        <strong>${esc(nome(atual))}</strong>
        <small>${esc(porQue(atual, m))}</small>
        ${IA.has(atual.codigo) ? '' : '<small>A IA ainda não leu este artigo.</small>'}
        ${proxima ? `<small>Leitura concluída. Próxima: ${esc(nome(proxima))}</small>` : ''}
      </div>
      <div class="pn-actions pn-wrap">
        ${proxima
          ? `<button type="button" class="pn-btn pn-btn-primary pn-btn-sm" data-foco-estudar="${esc(proxima.codigo)}">Estudar a próxima</button>`
          : '<button type="button" class="pn-btn pn-btn-primary pn-btn-sm" data-foco="pdf">Abrir o PDF</button>'}
        ${campoMarca(m)}
        <button type="button" class="pn-btn pn-btn-sm" data-foco="trocar">Escolher outro</button>
      </div>${linhaRecem()}`;
  }

  window.pandoraFoco = {
    artigo: () => atual,
    artigos: () => ARTIGOS,
    achar,
    ordem: (destino) => ordenar(ARTIGOS, marcaDe, destino),
    acao,
    valeLer,
    porBloco: (lista) => porBloco(lista, BLOCOS),
    blocos: () => BLOCOS,
    blocoDe: (a) => (a && BLOCOS.find((b) => b.codigos.includes(a.codigo))) || null,
    blocoFechado: (id) => fechados()[id] || '',
    fecharBloco(id, quando) {                                // estudo_escrever.js, depois da escrita dele
      try { localStorage.setItem(CHAVE_FECHADOS, JSON.stringify({ ...fechados(), [id]: quando })); } catch (e) { window.pandoraNaoGravou?.(); }
      document.dispatchEvent(new CustomEvent('pandora:marcas'));
    },
    concluida: (a) => etapa(a, marcaDe(a)) === null && marcaDe(a).estado !== 'nao_lido',
    iaLeu: (a) => IA.has(a.codigo),
    marca: marcaDe,
    escolher(codigo) {
      const a = achar(codigo);
      if (a) mudar(a);
      return Boolean(a);
    },
    limpar: () => mudar(null),
  };

  const rolar = (id) => document.getElementById(id)?.scrollIntoView({ behavior: 'smooth', block: 'start' });

  document.addEventListener('click', (e) => {
    const estudar = e.target.closest('[data-foco-estudar]');
    if (estudar) {
      if (window.pandoraFoco.escolher(estudar.dataset.focoEstudar)) {
        window.pandoraEstudoVer?.('ajudante');
        rolar('estudoFoco');
      }
      return;
    }
    const b = e.target.closest('[data-foco]');
    if (!b) return;
    window.pandoraEstudoVer?.('ajudante');
    if (b.dataset.foco === 'pdf') document.dispatchEvent(new CustomEvent('pandora:abrir-pdf'));
    else rolar('estudoLista');
  });

  barra.addEventListener('change', async (e) => {
    const naRecem = Boolean(e.target.closest('[data-recem]'));
    const artigo = naRecem ? recem : atual;
    if (!artigo) return;
    const m = marcaDe(artigo);
    if (e.target.matches('[data-foco-marca]')) {
      const estado = e.target.value;
      const ok = await window.pandoraLeitura.marcar(artigo, estado, estado === 'parte' ? m.paginas_lidas : '');
      if (!ok) return;
      if (estado === 'nao_lido') { if (naRecem) mudar(artigo); return; }   // desfez: volta para ele
      recem = artigo;
      desenhar();
      if (estado === 'parte') barra.querySelector('[data-foco-paginas]')?.focus();
    } else if (e.target.matches('[data-foco-paginas]')) {
      const ok = await window.pandoraLeitura.marcar(artigo, 'parte', e.target.value);
      if (ok) window.pandoraToast?.('Páginas salvas no cofre.');
    }
  });

  document.addEventListener('pandora:marcas', atualizar);           // marcas.js: marcações lidas ou gravadas
  document.addEventListener('DOMContentLoaded', atualizar);         // depois de todos os scripts da página
  desenhar();
})();
