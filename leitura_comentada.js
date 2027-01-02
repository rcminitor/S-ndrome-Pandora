/* ==========================================================================
   Leitura comentada pela IA (aba Estudo, passo 1) — para cada artigo do
   acervo, a IA leu o PDF inteiro e deixou: impressão, pontos principais com
   página, como usar e onde usar (Qualificação / Artigos 1–3 e a seção:
   introdução, revisão, metodologia, resultados, discussão, conclusão).

   É preparação de leitura, não texto da tese: os exemplos descrevem o uso.
   Os dados vêm de dados_leitura_comentada.js (gerado por
   painel_local/leitura_comentada.py a partir dos JSON do cofre).
 */
(function () {
  'use strict';

  // --- regras (sem tela, testadas em tests/test_travei.py) --------------------------------------
  const DESTINO_ROTULO = { Q: 'Qualificação', A1: 'Artigo 1', A2: 'Artigo 2', A3: 'Artigo 3' };

  // SOS "Li e não guardei": três perguntas que põem o artigo à prova (a prova, o limite e o uso na tese).
  // O trecho entre aspas é o que a IA anotou ao ler o PDF; aqui nada é acrescentado ao que ela anotou.
  function questionar(item) {
    const curto = (textos) => textos.find((t) => t.length <= 280) || textos[0];      // frase longa também não se guarda
    const citar = (t) => `“${String(t).trim().replace(/[.;]$/, '')}”`;
    // Achado de outro estudo não prova nada aqui, e a limitação já tem pergunta própria.
    const proprios = (item.pontos_principais || []).filter((p) => !/secund[áa]ri|contextualiza|^limita/i.test(p.ponto));
    const achados = [/^(principa\S+ )?(resultad|achad|conclus|ideia central|desfecho)/i, /\b(resultad|achad|conclu|mostr|associ|signific|aument|reduz)/i]
      .map((r) => proprios.filter((p) => r.test(p.ponto))).find((l) => l.length);
    const pontos = achados || proprios;                          // artigo só de método: questiona o caminho, não o achado
    const ponto = pontos.find((p) => p.ponto === curto(pontos.map((x) => x.ponto)));
    const limite = curto(item.cuidados || []);
    const uso = (item.onde_usar || [])[0];
    return [
      ponto && { paginas: [ponto.pagina_pdf], base: `A IA anotou: ${citar(ponto.ponto)}.`,
        pergunta: achados
          ? 'Que dado do estudo sustenta este achado? Que outra explicação caberia para o mesmo dado?'
          : 'Por que os autores escolheram este caminho? O que mudaria na conclusão se ele estivesse errado?' },
      limite && { paginas: [], base: `A IA alerta: ${citar(limite)}.`,
        pergunta: 'Com este limite, o que o artigo ainda permite afirmar e o que ele não permite?' },
      uso && { paginas: uso.paginas_pdf || [], base: `Uso que a IA sugere, em ${DESTINO_ROTULO[uso.destino] || uso.destino}, ${uso.secao}: ${citar(uso.para_que)}.`,
        pergunta: 'Se a banca disser que o artigo não basta para este uso, o que você responde? Que outro estudo você chamaria?' },
    ].filter(Boolean);
  }
  // --- fim das regras ---------------------------------------------------------------------------

  const box = document.getElementById('comentadaConteudo');
  const vale = document.getElementById('valeLerConteudo');       // SOS "Não sei se vale ler"
  const guardar = document.getElementById('naoGuardeiConteudo'); // SOS "Li e não guardei"
  if (!box || !vale || !guardar) return;
  const TELAS = [box, vale, guardar];

  const GUIA = (window.DADOS_LEITURA && Array.isArray(window.DADOS_LEITURA.pdfs)) ? window.DADOS_LEITURA.pdfs : [];
  let DADOS, ITENS, SECOES, TOTAL;
  function usar(dados) {
    DADOS = dados && typeof dados === 'object' ? dados : {};
    ITENS = Array.isArray(DADOS.itens) ? DADOS.itens : [];
    SECOES = Array.isArray(DADOS.secoes) ? DADOS.secoes : [];
    TOTAL = DADOS.total_acervo || GUIA.length;
  }
  usar(window.DADOS_LEITURA_COMENTADA);
  // Releituras pedidas pelo Romulo (dados_releituras.js): só o que é novo, por código.
  const RELEITURAS = new Map(((window.DADOS_RELEITURAS && window.DADOS_RELEITURAS.itens) || []).map((r) => [String(r.codigo), r]));

  const esc = (t) => String(t ?? '').replace(/[&<>"']/g, (c) => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
  }[c]));
  const dataBR = (iso) => { const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(iso || '')); return m ? `${m[3]}/${m[2]}/${m[1]}` : ''; };
  const avisar = (msg) => { if (typeof window.pandoraToast === 'function') window.pandoraToast(msg); };

  const leituraAtiva = () => (window.pandoraFoco ? window.pandoraFoco.artigo() : null);

  function pagBtn(item, p) {
    if (!p) return '';
    return `<button type="button" class="lc-pag" data-lc-arquivo="${esc(item.arquivo)}" data-lc-pagina="${esc(p)}" title="Abrir o PDF na página ${esc(p)}">p. ${esc(p)}</button>`;
  }

  function lista(titulo, valores, classe) {
    if (!valores || !valores.length) return '';
    return `<h4 class="lc-sub ${classe || ''}">${esc(titulo)}</h4><ul class="lc-lista">${valores.map((v) => `<li>${esc(v)}</li>`).join('')}</ul>`;
  }

  function releitura(item) {
    const r = RELEITURAS.get(String(item.codigo));
    if (!r) return '';
    const achados = (r.achados || []).map((a) => `<li>${esc(a.texto)} ${pagBtn(item, a.pagina_pdf)}${a.pagina_impressa ? ` <span class="pn-muted">(p. ${esc(a.pagina_impressa)} impressa)</span>` : ''}</li>`).join('');
    return `<h4 class="lc-sub">Releitura em ${esc(dataBR(r.data))}: o que há de novo</h4>
          <p class="pn-muted">${esc(r.agente)} · ${r.fonte_lida ? `leu o ${esc(r.fonte_lida)}; as páginas abaixo são as do PDF da revista, pelo fichamento` : `páginas ${esc(r.paginas_pdf_lidas)} do PDF`} (${esc(r.mapa_paginas)}). Avaliação da IA; confira no PDF antes de citar.</p>
          <ul class="lc-lista">${achados}</ul>
          ${lista('NÃO CONFIRMADO na releitura', r.nao_confirmado, 'lc-alerta')}`;
  }

  const uso = (item, u) => `<li><strong>${esc(DESTINO_ROTULO[u.destino] || u.destino)}, ${esc(u.secao)}:</strong> ${esc(u.para_que)} ${(u.paginas_pdf || []).map((p) => pagBtn(item, p)).join(' ')}</li>`;

  // O que ele precisa antes de ler fica à vista; ressalvas e pendências, recolhidas logo abaixo.
  function cartao(item) {
    const pontos = (item.pontos_principais || []).map((p) => `<li>${esc(p.ponto)} ${pagBtn(item, p.pagina_pdf)}${p.pagina_impressa ? ` <span class="pn-muted">(p. ${esc(p.pagina_impressa)} impressa)</span>` : ''}</li>`).join('');
    const usos = (item.onde_usar || []).map((u) => uso(item, u)).join('');
    const visual = item.conferencia_visual;
    const cuidados = [
      lista('NÃO CONFIRMADO', item.nao_confirmado, 'lc-alerta'),
      lista('Divergências com o fichamento', item.divergencias_fichamento, 'lc-alerta'),
      lista('Cuidados', item.cuidados),
      releitura(item),
      visual ? lista(`Conferência visual (${dataBR(visual.data)}) — páginas ${visual.paginas_pdf_examinadas}`, [...(visual.achados || []), ...(visual.nao_confirmado || [])]) : '',
    ].join('');
    return `
      <div class="lc-corpo" data-lc-codigo="${esc(item.codigo)}">
        <p>${esc(item.impressao)}</p>
        <h4 class="lc-sub">Pontos principais</h4>
        <ul class="lc-lista">${pontos}</ul>
        <h4 class="lc-sub">Onde usar na escrita</h4>
        <ul class="lc-lista">${usos}</ul>
        ${cuidados.trim() ? `<details class="es-sub"><summary>Cuidados antes de citar</summary>${cuidados}</details>` : ''}
      </div>`;
  }

  // A IA diz se vale ler, para quê e onde; quem decide e marca o que leu é ele.
  function cartaoVale(artigo, item) {
    const r = artigo && window.pandoraFoco.valeLer(artigo, item);
    if (!r) return '<p>A IA ainda não leu este artigo. Leia o resumo, o objetivo e a conclusão antes de decidir.</p>';
    const usos = ((item && item.onde_usar) || []).map((u) => uso(item, u)).join('');
    const quem = [artigo.autor, artigo.ano].filter(Boolean).join(', ');
    return `
      <p class="pn-muted">Sugestão da IA para “${esc(artigo.titulo)}”${quem ? ` (${esc(quem)})` : ''}. Quem decide é você.</p>
      <p><strong>${esc(r.decisao)}</strong> ${r.trechos ? `${esc(r.trechos)}.` : ''} ${r.paginas.map((p) => pagBtn(artigo, p)).join(' ')}</p>
      ${usos ? `<h4 class="lc-sub">Para que serve na sua tese</h4><ul class="lc-lista">${usos}</ul>` : ''}
      ${item ? `<details class="es-sub" ${usos ? '' : 'open'}><summary>Por quê</summary><p>${esc(r.motivo)}</p><p>${esc(item.impressao)}</p></details>` : `<p class="pn-muted">${esc(r.motivo)}</p>`}`;
  }

  // A IA responde com a ideia do artigo e depois questiona; a resposta dele vai ao Tutor, que contesta.
  const form = document.getElementById('naoGuardeiForm'), resposta = document.getElementById('naoGuardeiResposta');
  const respostas = {};                                          // por artigo: trocar de leitura não mistura nem apaga
  let noForm = null;                                             // { codigo, perguntas } do artigo mostrado
  function mostrarGuardar(artigo, item) {
    const perguntas = item ? questionar(item) : [];
    guardar.innerHTML = item ? `
      <p class="pn-muted">Resposta da IA sobre “${esc(artigo.titulo)}”. Antes de citar, confira no PDF.</p>
      <h4 class="lc-sub">A ideia do artigo</h4>
      <p>${esc(item.impressao)}</p>
      <h4 class="lc-sub">Agora questione</h4>
      <ol class="lc-lista">${perguntas.map((q) => `<li><strong>${esc(q.pergunta)}</strong><br>${esc(q.base)} ${q.paginas.map((p) => pagBtn(item, p)).join(' ')}</li>`).join('')}</ol>`
      : `<p>${artigo ? 'A IA ainda não leu este artigo.' : 'Escolha um artigo em “O que ler”.'}</p>`;
    form.hidden = !item;
    noForm = item ? { codigo: artigo.codigo, perguntas: perguntas.map((q, i) => `${i + 1}. ${q.pergunta} ${q.base}${q.paginas.length ? ` (p. ${q.paginas.join(', ')} do PDF)` : ''}`).join('\n') } : null;
    resposta.value = (noForm && respostas[noForm.codigo]) || '';
  }
  resposta.oninput = () => { respostas[noForm.codigo] = resposta.value; };
  form.onsubmit = (e) => {
    e.preventDefault();
    if (resposta.value.trim()) window.pandoraContestar(noForm.perguntas, resposta.value.trim());
  };

  function render() {
    const ativa = leituraAtiva();
    const item = ativa && ITENS.find((i) => String(i.codigo) === ativa.codigo);
    vale.innerHTML = cartaoVale(ativa, item);
    mostrarGuardar(ativa, item);
    box.innerHTML = item
      ? `<p class="pn-muted">Feito pela IA, para preparar a sua leitura. Antes de citar, confira no PDF.</p>${cartao(item)}`
      : '<p>A IA ainda não leu este artigo.</p>';
  }

  async function abrirPdf(arquivo, pagina) {
    const pg = Number(pagina) > 0 ? Number(pagina) : 1;
    const ligado = typeof window.painelLocalLigado === 'function' ? await window.painelLocalLigado() : false;
    if (!ligado) {
      const pub = typeof window.linkPublicoDoPdf === 'function' ? window.linkPublicoDoPdf(arquivo) : null;
      avisar(`Painel de Estudo desligado.${pub ? ` Abrindo o PDF pelo seu Drive: vá até a p. ${pg}.` : ' Ligue-o no PC para abrir o PDF.'}`);
      if (pub && pub.url) window.open(pub.url, '_blank', 'noopener');
      return;
    }
    if (window.pandoraPaginaNoTutor && window.pandoraPaginaNoTutor(arquivo, pg)) return;   // leitura ativa: abre no Ajudante
    if (typeof window.cofreUrl === 'function') window.open(`${window.cofreUrl(arquivo)}#page=${pg}`, '_blank', 'noopener');
  }

  // No site publicado os textos são baixados aqui, na primeira vez que a pessoa abre esta tela.
  async function mostrar() {
    const pintar = (html) => TELAS.forEach((t) => { t.innerHTML = html; });
    if (DADOS.textos) pintar('<div class="content-card"><p class="pn-muted" role="status">Baixando a leitura comentada…</p></div>');
    try {
      usar(await window.pandoraBaixarTextos('DADOS_LEITURA_COMENTADA'));
      pronto = true;
      render();
    } catch (erro) {
      pintar(`<div class="content-card"><p role="alert">${esc(erro.message)}</p><button type="button" class="pn-btn" data-lc-tentar>Tentar de novo</button></div>`);
    }
  }

  TELAS.forEach((t) => t.addEventListener('click', (e) => {
    if (e.target.closest('[data-lc-tentar]')) { mostrar(); return; }
    const p = e.target.closest('[data-lc-pagina]');
    if (p) { e.preventDefault(); abrirPdf(p.dataset.lcArquivo, p.dataset.lcPagina); }
  }));

  // Os textos são grandes: só baixa quando a pessoa abre uma destas telas.
  let desenhado = false;
  let pronto = false;     // textos já baixados
  const desenhar = () => { if (!desenhado) { desenhado = true; mostrar(); } };
  document.addEventListener('pandora:foco', () => { if (pronto) render(); });
  TELAS.forEach((t) => {
    const secao = t.closest('details');
    secao?.addEventListener('toggle', () => { if (secao.open) desenhar(); });
  });
  if (!box.closest('[hidden], details:not([open])')) desenhar();
})();
