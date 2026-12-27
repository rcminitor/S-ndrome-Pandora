// Aba Hoje do Tutor: o que fazer agora, a cobrança, as datas, o calendário, como escrever, som e avisos.
// Tudo o que aparece vem do Painel IA (/tutor/*): é o mesmo dia no computador, no notebook e no celular.
// Usa da página: pedirJson, postJson, mostrarToast, avisarFalha, escapeHtml, abrirAba e selecionarModoVisual.
(() => {
  const NOMES = { escrita: 'Escrita', leitura: 'Leitura' };
  const NIVEIS = { agora: ['⏰', 'Agora'], atencao: ['⚠️', 'Atenção'], lembrete: ['📌', 'Lembrete'] };
  const MESES = ['janeiro', 'fevereiro', 'março', 'abril', 'maio', 'junho', 'julho', 'agosto', 'setembro', 'outubro', 'novembro', 'dezembro'];
  const SEMANA = ['Seg', 'Ter', 'Qua', 'Qui', 'Sex', 'Sáb', 'Dom'];
  const DITOS = 'pandora_ia_ditos';
  const TITULO = document.title;
  const $ = (id) => document.getElementById(id);
  const h = (s) => escapeHtml(String(s ?? '')).replace(/"/g, '&quot;');
  const br = (iso) => (iso ? iso.split('-').reverse().join('/') : '');
  const curta = (iso) => br(iso).slice(0, 5);
  const dataLocal = (iso) => { const [a, m, d] = iso.split('-').map(Number); return new Date(a, m - 1, d); };
  const entre = (a, b) => Math.round((dataLocal(b) - dataLocal(a)) / 864e5);
  const isoDe = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
  const somar = (iso, n) => { const d = dataLocal(iso); d.setDate(d.getDate() + n); return isoDe(d); };
  const semanaDe = (iso) => SEMANA[(dataLocal(iso).getDay() + 6) % 7];

  function duracao(seg) {
    const m = Math.floor(seg / 60);
    if (m < 60) return `${m} min`;
    return `${Math.floor(m / 60)} h` + (m % 60 ? ` ${String(m % 60).padStart(2, '0')} min` : '');
  }
  function relogio(seg) {
    const s = Math.max(0, Math.round(seg)), horas = Math.floor(s / 3600), min = Math.floor((s % 3600) / 60);
    return (horas ? `${horas}:${String(min).padStart(2, '0')}` : String(min)) + ':' + String(s % 60).padStart(2, '0');
  }
  function quando(n) {
    if (n < 0) return n === -1 ? 'venceu ontem' : `venceu há ${-n} dias`;
    return n === 0 ? 'termina hoje' : n === 1 ? 'termina amanhã' : `faltam ${n} dias`;
  }
  // Só redesenha quando muda: o botão não foge do dedo e o que ele abriu continua aberto.
  function pintar(id, html) {
    const el = $(id);
    if (el._html !== html) { el.innerHTML = html; el._html = html; }
  }

  let dia = null, chegou = 0, mes = '', cal = null, escolhido = '', chaveCal = '', chaveGuia = '', tela = null, recarregando = false;

  const passou = () => Math.floor((Date.now() - chegou) / 1000);
  const restante = () => Math.max(0, dia.ativo.restam - passou());
  function feito(tipo) {
    const a = dia.ativo;
    const rodando = a && a.tipo === tipo && a.dia === dia.dia ? Math.min(a.duracao, a.feitos + passou()) : 0;
    return dia.foco[tipo] + rodando;
  }

  // ---------------------------------------------------------- o dia
  function falha(msg) {
    $('hjFalha').textContent = msg;
    $('hjFalha').classList.toggle('hidden', !msg);
  }

  async function carregar() {
    try { aplicar(await pedirJson('/tutor/hoje')); }
    catch (e) { falha('Não consegui carregar o seu dia: ' + e.message + '.'); }
  }

  async function enviar(url, corpo) {
    try { aplicar(await postJson(url, corpo || {})); return true; }
    catch (e) { avisarFalha(e.message); return false; }
  }

  function aplicar(novo) {
    dia = novo;
    chegou = Date.now();
    falha('');
    if (novo.aviso) mostrarToast(novo.aviso, 6000);
    if (!mes) mes = novo.dia.slice(0, 7);
    desenharTopo();
    desenharAgora();
    desenharCobrancas();
    desenharDatas();
    desenharSemana();
    anunciar();
    manterTela();
    const datas = novo.datas.map((e) => [e.id, e.nome, e.inicio, e.prazo, e.concluido]);
    const doCal = JSON.stringify([novo.dia, novo.folga, novo.foco, datas]);
    if (doCal !== chaveCal) { chaveCal = doCal; carregarCalendario(); }
    const doGuia = JSON.stringify([novo.dia, datas]);
    if (doGuia !== chaveGuia) { chaveGuia = doGuia; carregarGuia(); }
  }

  function desenharTopo() {
    const d = dia, data = dataLocal(d.dia);
    const etapa = d.etapa
      ? `Etapa de agora: <strong>${h(d.etapa.nome)}</strong>, até ${curta(d.etapa.prazo)} (${quando(entre(d.dia, d.etapa.prazo))}).`
      : 'Nenhuma etapa em curso.';
    pintar('hjTopo', `
      <div class="hj-data">${h(d.dia_semana)}, ${data.getDate()} de ${MESES[data.getMonth()]}</div>
      <div class="hj-faltam"><strong>${d.qualificacao.faltam}</strong> dias para a qualificação (${br(d.qualificacao.data)})</div>
      <p>${etapa}</p>
      ${d.etapa && d.etapa.obs ? `<p class="sub">${h(d.etapa.obs)}</p>` : ''}
      ${d.proxima ? `<p class="sub">Depois: ${h(d.proxima.nome)}, ${d.proxima.inicio === d.proxima.prazo ? 'em' : 'a partir de'} ${curta(d.proxima.inicio)}.</p>` : ''}
      <button type="button" class="secondary btn-sm" data-acao="plano">💬 Perguntar ao Tutor sobre o meu plano</button>`);
  }

  function medidores() {
    return Object.keys(NOMES).map((t) => {
      const v = feito(t), meta = dia.metas[t];
      return `<div class="hj-medidor">
        <div class="hj-medidor-topo"><span><span class="hj-chave ${t}"></span>${NOMES[t]}</span><span>${duracao(v)} de ${duracao(meta)}</span></div>
        <div class="hj-trilho ${t}"><span style="width:${Math.min(100, (v / meta) * 100)}%"></span></div>
      </div>`;
    }).join('');
  }

  function horarios() {
    if (!dia.blocos.length) return '';
    const linhas = dia.blocos.map((b) => `<li class="${b.estado}">${b.estado === 'agora' ? '▶ ' : ''}<strong>${b.ini}–${b.fim}</strong> ${h(b.nome)}${b.estado === 'agora' ? ' (agora)' : ''}</li>`);
    return `<details class="hj-horarios" id="hjHorarios"><summary>Horários de hoje</summary><ul>${linhas.join('')}</ul></details>`;
  }

  function desenharAgora() {
    const d = dia, f = d.faca_agora;
    const grande = (acao, rotulo, valor) => `<button type="button" class="primary hj-grande" data-acao="${acao}" data-valor="${h(valor)}">${rotulo}</button>`;
    let acoes = '';
    if (f.acao === 'comecar') acoes = grande('comecar', `▶ Começar ${NOMES[f.tipo].toLowerCase()}`, f.tipo);
    if (f.acao === 'parar') acoes = `<div class="hj-relogio" id="hjRelogio" aria-label="Tempo que falta">${relogio(restante())}</div>${grande('parar', '■ Parar', '')}`;
    if (f.acao === 'fechar') acoes = grande('fechar', '📝 Fechar o dia', d.dia);
    if (!d.ativo) {
      const outros = Object.keys(NOMES).filter((t) => !(f.acao === 'comecar' && t === f.tipo));
      acoes += `<div class="hj-outros"><span class="sub">${f.acao === 'comecar' ? 'Prefere outra?' : 'Quer estudar agora?'}</span>` +
        outros.map((t) => `<button type="button" class="secondary btn-sm" data-acao="comecar" data-valor="${t}">▶ ${NOMES[t]}</button>`).join('') + '</div>';
    }
    const folga = d.folga ? '<button type="button" class="ghost" data-acao="desfolga">Desfazer a folga</button>'
      : d.na_rotina ? '<button type="button" class="ghost" data-acao="folga">Hoje não dá: marcar folga</button>' : '';
    const aberto = $('hjHorarios') && $('hjHorarios').open;
    pintar('hjAgora', `
      <div class="hj-rotulo">Faça agora</div>
      <div class="hj-titulo">${h(f.titulo)}</div>
      ${f.texto ? `<p>${h(f.texto)}</p>` : ''}
      ${d.primeiro_passo ? `<p class="hj-passo">👣 O primeiro passo que você deixou: <strong>${h(d.primeiro_passo)}</strong></p>` : ''}
      <div class="hj-acoes">${acoes}</div>
      <div id="hjMedidores">${medidores()}</div>
      ${horarios()}
      <div class="hj-rodape">${folga}
        ${d.fechamento ? `<button type="button" class="ghost" data-acao="fechar" data-valor="${d.dia}">✔ Dia fechado: rever</button>`
          : `<button type="button" class="ghost" data-acao="fechar" data-valor="${d.dia}">Fechar o dia</button>`}
        <button type="button" class="ghost" data-acao="ouvir-agora">🔊 Ouvir</button>
      </div>`);
    if (aberto) $('hjHorarios').open = true;
  }

  function desenharCobrancas() {
    pintar('hjCobrancas', dia.cobrancas.map((c) => {
      const [icone, nome] = NIVEIS[c.nivel];
      const botoes = c.acoes.map((a) => `<button type="button" class="secondary btn-sm" data-acao="${a.tipo}" data-valor="${h(a.valor)}">${h(a.rotulo)}</button>`).join('');
      return `<div class="card hj-cobranca ${c.nivel}"><div class="hj-nivel">${icone} ${nome}</div><p>${h(c.texto)}</p><div class="actions mb-0">${botoes}</div></div>`;
    }).join(''));
    const urgentes = dia.cobrancas.filter((c) => c.nivel !== 'lembrete').length;
    document.title = (urgentes ? `(${urgentes}) ` : '') + TITULO;
    $('hjContador').textContent = urgentes || '';
    if (navigator.setAppBadge) (urgentes ? navigator.setAppBadge(urgentes) : navigator.clearAppBadge()).catch(() => {});
  }

  // Um aviso de cada vez, e cada um uma vez só no dia.
  function anunciar() {
    let ditos = {};
    try { ditos = JSON.parse(localStorage.getItem(DITOS) || '{}'); } catch (e) { ditos = {}; }
    if (ditos.dia !== dia.dia) ditos = { dia: dia.dia, chaves: [] };
    const novo = [
      ...dia.terminados.map((t) => ({ chave: t.chave, tom: 'fim', texto: `${t.titulo}. ${t.texto}` })),
      ...dia.cobrancas.filter((c) => c.nivel === 'agora').map((c) => ({ chave: c.chave, tom: 'chamada', texto: c.texto })),
    ].find((x) => !ditos.chaves.includes(x.chave));
    if (!novo) return;
    if (Som.tocar(novo.tom)) setTimeout(() => Som.falar(novo.texto), 700);
    else if (!Som.falar(novo.texto)) return;          // ainda sem toque na página: tenta na próxima atualização
    ditos.chaves.push(novo.chave);
    try { localStorage.setItem(DITOS, JSON.stringify(ditos)); } catch (e) { /* pode repetir depois de recarregar */ }
  }

  // Com o cronômetro correndo, a tela do aparelho não apaga.
  async function manterTela() {
    const quero = !!(dia && dia.ativo) && !document.hidden;
    try {
      if (quero && !tela && navigator.wakeLock) {
        tela = await navigator.wakeLock.request('screen');
        tela.addEventListener('release', () => { tela = null; });
      } else if (!quero && tela) await tela.release();
    } catch (e) { tela = null; }                      // bateria fraca ou sem permissão: a tela pode apagar
  }

  setInterval(() => {
    if (!dia || !dia.ativo) return;
    const falta = restante();
    if ($('hjRelogio')) $('hjRelogio').textContent = relogio(falta);
    $('hjMedidores').innerHTML = medidores();
    if (falta <= 0 && !recarregando) { recarregando = true; carregar().finally(() => { recarregando = false; }); }
  }, 1000);

  // ---------------------------------------------------------- fechar o dia
  function abrirFechamento(data) {
    const f = $('hjFechar');
    f.reset();
    f.dataset.dia = data || dia.dia;
    const salvo = f.dataset.dia === dia.dia && dia.fechamento;
    if (salvo) ['feito', 'travou', 'amanha'].forEach((c) => { f.elements[c].value = salvo[c] || ''; });
    $('hjFecharTitulo').textContent = f.dataset.dia === dia.dia ? 'Fechar o dia de hoje' : `Fechar o dia ${br(f.dataset.dia)}`;
    f.classList.remove('hidden');
    f.scrollIntoView({ behavior: 'smooth', block: 'center' });
    f.elements.feito.focus();
  }

  // ---------------------------------------------------------- datas
  const naAgenda = (e) => 'https://calendar.google.com/calendar/render?action=TEMPLATE&text=' + encodeURIComponent('[Marco] ' + e.nome) +
    `&dates=${e.prazo.replace(/-/g, '')}/${somar(e.prazo, 1).replace(/-/g, '')}&details=${encodeURIComponent(e.obs || '')}`;

  function botoesDaData(e) {
    const agenda = `<a class="hj-link" href="${h(naAgenda(e))}" target="_blank" rel="noopener" title="Abre a Google Agenda com o dia já preenchido">Pôr na Agenda ↗</a>`;
    if (e.concluido) return `<button type="button" class="ghost" data-acao="reabrir" data-valor="${h(e.id)}">Reabrir</button>`;
    return `<button type="button" class="secondary btn-sm" data-acao="concluir" data-valor="${h(e.id)}">✔ Concluí</button>
      <button type="button" class="ghost" data-acao="mudar" data-valor="${h(e.id)}">Mudar</button>${agenda}`;
  }

  function linhaDaData(e) {
    const n = entre(dia.dia, e.prazo);
    const periodo = e.inicio === e.prazo ? br(e.prazo) : `${curta(e.inicio)} a ${br(e.prazo)}`;
    return `<li class="${e.concluido ? 'feita' : n < 0 ? 'vencida' : ''}">
      <div><strong>${h(e.nome)}</strong><div class="sub">${periodo} · ${e.concluido ? 'concluída' : quando(n)}</div></div>
      <div class="hj-botoes">${botoesDaData(e)}</div></li>`;
  }

  function desenharDatas() {
    const abertas = $('hjTodas') && $('hjTodas').open;
    const pendentes = dia.datas.filter((e) => !e.concluido);
    pintar('hjDatas', `<ul class="hj-lista">${pendentes.slice(0, 5).map(linhaDaData).join('')}</ul>
      <details class="avancado" id="hjTodas"><summary>Todas as datas (${dia.datas.length})</summary><ul class="hj-lista">${dia.datas.map(linhaDaData).join('')}</ul></details>`);
    if (abertas) $('hjTodas').open = true;
  }

  function abrirData(id, prazo) {
    const f = $('hjData'), e = dia.datas.find((x) => x.id === id);
    f.reset();
    f.elements.id.value = e ? e.id : '';
    f.elements.nome.value = e ? e.nome : '';
    f.elements.inicio.value = e && e.inicio !== e.prazo ? e.inicio : '';
    f.elements.prazo.value = e ? e.prazo : prazo || '';
    f.elements.obs.value = (e && e.obs) || '';
    f.dataset.umDia = e && e.inicio === e.prazo ? '1' : '';
    $('hjDataTitulo').textContent = e ? 'Mudar a data' : 'Nova data';
    $('hjApagar').classList.toggle('hidden', !e || e.do_plano);
    f.classList.remove('hidden');
    f.scrollIntoView({ behavior: 'smooth', block: 'center' });
    f.elements.nome.focus();
  }

  async function apagarData() {
    const f = $('hjData');
    if (!confirm(`Apagar a data “${f.elements.nome.value}”? Não dá para desfazer.`)) return;
    if (await enviar('/tutor/etapa', { id: f.elements.id.value, excluir: true })) f.classList.add('hidden');
  }

  // ---------------------------------------------------------- calendário
  async function carregarCalendario() {
    try { cal = await pedirJson('/tutor/calendario?mes=' + mes); desenharCalendario(); }
    catch (e) { chaveCal = ''; falha('Não consegui montar o calendário: ' + e.message + '.'); }
  }

  function celula(c) {
    const abertas = c.datas.filter((x) => !x.concluido);
    const prazos = abertas.filter((x) => x.tipo === 'prazo').length;
    const comeca = abertas.some((x) => x.tipo === 'inicio');
    const estudo = c.escrita + c.leitura;
    const rotulo = br(c.dia) + c.datas.map((x) => `, ${x.tipo === 'prazo' ? 'prazo' : 'começa'} ${x.nome}`).join('') +
      (estudo ? `, ${duracao(estudo)} estudados` : '') + (c.folga ? ', folga' : '');
    const parte = (t) => Math.min(100, (c[t] / cal.meta) * 100);
    const classes = ['hj-dia', c.do_mes ? '' : 'fora', c.hoje ? 'hoje' : '', c.dia === escolhido ? 'sel' : ''].filter(Boolean).join(' ');
    return `<button type="button" class="${classes}" data-acao="dia" data-valor="${c.dia}" aria-label="${h(rotulo)}" title="${h(rotulo)}">
      <span class="hj-num">${c.numero}</span>
      <span class="hj-marcas">${c.folga ? 'folga' : '◆'.repeat(Math.min(prazos, 3)) + (comeca ? '▸' : '')}</span>
      <span class="hj-barra">${['escrita', 'leitura'].map((t) => (c[t] ? `<span class="${t}" style="width:${parte(t)}%"></span>` : '')).join('')}</span>
    </button>`;
  }

  function diaEscolhido() {
    const c = cal.semanas.flat().find((x) => x.dia === escolhido);
    if (!c) return '';
    const [a, m, d] = c.dia.split('-').map(Number);
    const itens = c.datas.map((x) => {
      const e = dia.datas.find((y) => y.id === x.id);
      return e ? `<li class="${e.concluido ? 'feita' : ''}"><div><strong>${x.tipo === 'prazo' ? '◆ Prazo' : '▸ Começa'}:</strong> ${h(x.nome)}</div><div class="hj-botoes">${botoesDaData(e)}</div></li>` : '';
    }).join('');
    const estudo = c.folga ? 'Folga.' : c.escrita + c.leitura ? `Escrita ${duracao(c.escrita)}, leitura ${duracao(c.leitura)}.` : 'Sem tempo contado.';
    return `<div class="card-soft"><strong>${semanaDe(c.dia)}, ${br(c.dia)}</strong> <span class="sub">${estudo}</span>
      ${itens ? `<ul class="hj-lista">${itens}</ul>` : '<p class="sub">Nenhuma data neste dia.</p>'}
      <div class="actions mb-0"><button type="button" class="secondary btn-sm" data-acao="nova-data" data-valor="${c.dia}">+ Data neste dia</button>
      <a class="hj-link" href="https://calendar.google.com/calendar/r/day/${a}/${m}/${d}" target="_blank" rel="noopener">Ver o dia na Google Agenda ↗</a></div></div>`;
  }

  function desenharCalendario() {
    const [a, m] = cal.mes.split('-').map(Number);
    $('hjMes').textContent = `${MESES[m - 1]} de ${a}`;
    pintar('hjCal', `<div class="hj-cal">${SEMANA.map((s) => `<div class="hj-cab">${s}</div>`).join('')}${cal.semanas.flat().map(celula).join('')}</div>
      <p class="sub hj-legenda">◆ prazo · ▸ começa · <span class="hj-chave escrita"></span>escrita <span class="hj-chave leitura"></span>leitura já feitas</p>`);
    pintar('hjDiaSel', diaEscolhido());
  }

  function mudarMes(passo) {
    const [a, m] = mes.split('-').map(Number);
    mes = isoDe(new Date(a, m - 1 + passo, 1)).slice(0, 7);
    escolhido = '';
    carregarCalendario();
  }

  // ---------------------------------------------------------- últimos sete dias
  function desenharSemana() {
    const dias = dia.semana.map((x, i) => (i === dia.semana.length - 1 ? { ...x, escrita: feito('escrita'), leitura: feito('leitura') } : x));
    const meta = dia.metas.escrita + dia.metas.leitura;
    const teto = Math.max(meta, ...dias.map((x) => x.escrita + x.leitura));
    const alto = (v) => (v / teto) * 100;
    const nome = (x) => `${semanaDe(x.dia)} ${dataLocal(x.dia).getDate()}`;
    const resumo = (x) => `${nome(x)}: escrita ${duracao(x.escrita)}, leitura ${duracao(x.leitura)}${x.folga ? ' (folga)' : ''}`;
    const colunas = dias.map((x) => `<div class="hj-coluna" tabindex="0" data-dica="${h(resumo(x))}" aria-label="${h(resumo(x))}"><div class="hj-pilha">
      ${['leitura', 'escrita'].map((t) => (x[t] ? `<span class="${t}" style="height:${alto(x[t])}%"></span>` : '')).join('')}</div></div>`).join('');
    const eixo = dias.map((x, i) => `<div>${nome(x)}${i === dias.length - 1 ? `<strong>${duracao(x.escrita + x.leitura)}</strong>` : x.folga ? '<small>folga</small>' : ''}</div>`).join('');
    const linhas = dias.map((x) => `<tr><td>${nome(x)}</td><td>${duracao(x.escrita)}</td><td>${duracao(x.leitura)}</td><td>${duracao(x.escrita + x.leitura)}</td></tr>`).join('');
    const aberta = $('hjTabela') && $('hjTabela').open;
    const p = dia.palavras;
    const palavras = p ? `<p class="sub">Texto oficial (Overleaf): ${p.total} palavras, contadas em ${br(p.contado_em)}; nesta semana: ${p.semana > 0 ? '+' : ''}${p.semana}.</p>` : '';
    pintar('hjSemana', `<div class="hj-legenda sub"><span class="hj-chave escrita"></span>Escrita <span class="hj-chave leitura"></span>Leitura <span class="hj-chave meta"></span>meta do dia: ${duracao(meta)}</div>
      <div class="hj-grafico"><div class="hj-linha-meta" style="bottom:${alto(meta)}%"></div>${colunas}<div class="hj-dica hidden" id="hjDica" role="tooltip"></div></div>
      <div class="hj-eixo">${eixo}</div>
      <details class="avancado" id="hjTabela"><summary>Ver em tabela</summary><table class="hj-tabela"><thead><tr><th>Dia</th><th>Escrita</th><th>Leitura</th><th>Total</th></tr></thead><tbody>${linhas}</tbody></table></details>${palavras}`);
    if (aberta) $('hjTabela').open = true;
  }

  function dica(ev) {
    const coluna = ev.target.closest('.hj-coluna'), caixa = $('hjDica');
    if (!caixa) return;
    caixa.classList.toggle('hidden', !coluna);
    if (!coluna) return;
    caixa.textContent = coluna.dataset.dica;
    caixa.style.left = `${Math.min(Math.max(coluna.offsetLeft + coluna.offsetWidth / 2, 110), coluna.parentElement.offsetWidth - 110)}px`;
  }
  ['pointerover', 'focusin'].forEach((t) => $('hjSemana').addEventListener(t, dica));
  $('hjSemana').addEventListener('pointerleave', () => $('hjDica') && $('hjDica').classList.add('hidden'));

  // ---------------------------------------------------------- como escrever
  async function carregarGuia() {
    try { desenharGuia(await pedirJson('/tutor/como-escrever')); }
    catch (e) { chaveGuia = ''; pintar('hjGuiaCorpo', `<p>Não consegui montar a orientação: ${h(e.message)}.</p>`); }
  }

  function desenharGuia(g) {
    $('hjGuiaTitulo').textContent = g.etapa ? `✍️ Como escrever ${g.agora ? 'agora' : 'em seguida'}: ${g.etapa.nome}` : '✍️ Como escrever';
    const capitulos = g.capitulos.map((c, i) => `<details class="hj-capitulo"${i ? '' : ' open'}>
      <summary><strong>${h(c.numero)}. ${h(c.titulo)}</strong>${c.proposta ? ' <span class="badge warn">como proposta</span>' : ''}</summary>
      <p class="sub">Responda com as suas palavras, uma pergunta de cada vez:</p>
      <ul class="hj-perguntas">${c.perguntas.map((p) => `<li><span>${h(p)}</span><button type="button" class="ghost" data-acao="pergunta" data-valor="${h(p)}">Trabalhar no Tutor</button></li>`).join('')}</ul>
      <p class="sub">Cada parágrafo, nesta ordem:</p>
      <ol>${c.paragrafo.map((p) => `<li><strong>${h(p.nome)}:</strong> ${h(p.pergunta)}</li>`).join('')}</ol>
      ${c.material ? `<p class="sub">Material pronto no cofre: ${h(c.material)}</p>` : ''}</details>`).join('');
    const bloco = (titulo, itens, marcador) => (itens.length ? `<details><summary><strong>${titulo}</strong></summary><${marcador}>${itens.join('')}</${marcador}></details>` : '');
    pintar('hjGuiaCorpo', [
      g.aviso ? `<p class="aviso-box">${h(g.aviso)}</p>` : '',
      capitulos || '<p>Nesta fase não há capítulo novo. Use o ciclo e a conferência abaixo.</p>',
      bloco('O ciclo de cada seção', g.ciclo.map((c) => `<li><strong>${h(c.nome)}.</strong> ${h(c.texto)}</li>`), 'ol'),
      bloco('O que conta como plágio', g.plagio.map((p) => `<li><strong>${h(p.situacao)}:</strong> ${h(p.fazer)}</li>`), 'ul'),
      bloco('Antes de entregar', g.conferir.map((t) => `<li>${h(t)}</li>`), 'ul'),
      g.lacunas ? `<p class="sub"><strong>Lacunas do acervo:</strong> ${h(g.lacunas)}</p>` : '',
    ].join(''));
  }

  function perguntarAoTutor(modo, texto) {
    abrirAba('escrever');
    selecionarModoVisual(modo);
    const caixa = $('rascunhoTese');
    if (texto) { caixa.value = texto; sessaoAtualId = null; }      // pergunta nova, conversa nova
    caixa.focus();
    caixa.scrollIntoView({ behavior: 'smooth', block: 'center' });
  }

  // ---------------------------------------------------------- som e avisos com a página fechada
  const avisosPossiveis = () => window.isSecureContext && 'serviceWorker' in navigator && 'PushManager' in window && 'Notification' in window;
  const bytes = (b64) => Uint8Array.from(atob(b64.replace(/-/g, '+').replace(/_/g, '/') + '='.repeat((4 - (b64.length % 4)) % 4)), (c) => c.charCodeAt(0));
  const estadoAvisos = (texto) => { $('hjAvisoEstado').textContent = texto; };

  async function inscricao() {
    const registro = avisosPossiveis() ? await navigator.serviceWorker.getRegistration('/') : null;
    return registro ? registro.pushManager.getSubscription() : null;
  }

  async function ligarAvisos() {
    if (!avisosPossiveis()) return estadoAvisos('Este navegador não aceita avisos aqui. No iPhone, abra o Tutor pelo ícone da Tela de Início.');
    if ((await Notification.requestPermission()) !== 'granted') return estadoAvisos('O aparelho não deixou mostrar avisos. Libere as notificações deste site e tente de novo.');
    await navigator.serviceWorker.register('/static/sw.js', { scope: '/' });
    const registro = await navigator.serviceWorker.ready;
    const antiga = await registro.pushManager.getSubscription();
    if (antiga) await antiga.unsubscribe();
    const { chave } = await pedirJson('/tutor/avisos');
    const nova = await registro.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: bytes(chave) });
    mostrarToast((await postJson('/tutor/avisos/ligar', nova.toJSON())).mensagem);
    estadoAvisos('Avisos ligados neste aparelho.');
  }

  async function testarAviso() {
    const atual = await inscricao();
    if (!atual) return estadoAvisos('Primeiro ligue os avisos neste aparelho.');
    mostrarToast((await postJson('/tutor/avisos/testar', atual.toJSON())).mensagem, 6000);
  }

  async function desligarAvisos() {
    const atual = await inscricao();
    if (atual) {
      await postJson('/tutor/avisos/desligar', atual.toJSON());
      await atual.unsubscribe();
    }
    estadoAvisos('Avisos desligados neste aparelho.');
  }

  async function conferirAvisos() {
    const atual = await inscricao();
    if (!atual || Notification.permission !== 'granted') return estadoAvisos('Avisos desligados neste aparelho.');
    await postJson('/tutor/avisos/ligar', atual.toJSON());      // o Tutor continua sabendo deste aparelho
    estadoAvisos('Avisos ligados neste aparelho.');
  }

  function testarSom() {
    Som.tocar('chamada');
    if (!Som.escolhas().voz) return;
    if (!Som.temVoz()) return mostrarToast('Este aparelho não tem voz em português instalada. O som continua.', 6000);
    setTimeout(() => Som.falar('Som e voz do Tutor funcionando.'), 700);
  }

  // ---------------------------------------------------------- botões
  const ACOES = {
    comecar: (tipo) => { Som.tocar('ok'); enviar('/tutor/foco/comecar', { tipo }); },
    parar: () => enviar('/tutor/foco/parar'),
    folga: () => enviar('/tutor/dia/folga', { folga: true }),
    desfolga: () => enviar('/tutor/dia/folga', { folga: false }),
    fechar: abrirFechamento,
    'cancelar-fechar': () => $('hjFechar').classList.add('hidden'),
    concluir: (id) => enviar('/tutor/etapa', { id, concluido: true }),
    reabrir: (id) => enviar('/tutor/etapa', { id, concluido: false }),
    mudar: (id) => abrirData(id),
    'nova-data': (prazo) => abrirData('', prazo),
    'cancelar-data': () => $('hjData').classList.add('hidden'),
    apagar: apagarData,
    'mes-antes': () => mudarMes(-1),
    'mes-depois': () => mudarMes(1),
    dia: (d) => { escolhido = d === escolhido ? '' : d; desenharCalendario(); },
    escrever: () => { $('hjGuia').open = true; $('hjGuia').scrollIntoView({ behavior: 'smooth' }); },
    pergunta: (p) => perguntarAoTutor('roteiro', `Quero escrever a parte que responde: “${p}” O que preciso ter em mãos e em que ordem penso as ideias?`),
    plano: () => perguntarAoTutor('plano', ''),
    'ouvir-agora': () => {
      const texto = [`${dia.faca_agora.titulo}.`, dia.faca_agora.texto, ...dia.cobrancas.map((c) => c.texto)].join(' ');
      if (!Som.falar(texto, { pedido: true })) mostrarToast('Este aparelho não tem voz em português instalada.', 6000);
    },
    'testar-som': testarSom,
    'ligar-avisos': ligarAvisos,
    'testar-aviso': testarAviso,
    'desligar-avisos': desligarAvisos,
  };

  $('aba-hoje').addEventListener('click', (ev) => {
    const el = ev.target.closest('[data-acao]');
    if (!el || !ACOES[el.dataset.acao]) return;
    ev.preventDefault();
    ACOES[el.dataset.acao](el.dataset.valor || '');
  });

  $('hjFechar').addEventListener('submit', async (ev) => {
    ev.preventDefault();
    const f = ev.target;
    if (await enviar('/tutor/dia/fechar', { dia: f.dataset.dia, ...Object.fromEntries(new FormData(f)) })) f.classList.add('hidden');
  });

  $('hjData').addEventListener('submit', async (ev) => {
    ev.preventDefault();
    const f = ev.target, corpo = Object.fromEntries(new FormData(f));
    if (!corpo.inicio && f.dataset.umDia) corpo.inicio = corpo.prazo;       // compromisso de um dia continua de um dia
    if (await enviar('/tutor/etapa', corpo)) f.classList.add('hidden');
  });

  ['som', 'voz'].forEach((chave) => {
    const caixa = $(chave === 'som' ? 'chkSom' : 'chkVoz');
    caixa.checked = Som.escolhas()[chave];
    caixa.addEventListener('change', () => Som.escolher({ [chave]: caixa.checked }));
  });

  document.addEventListener('visibilitychange', () => { if (!document.hidden) carregar(); manterTela(); });
  setInterval(carregar, 30000);
  carregar();
  conferirAvisos().catch(() => estadoAvisos('Não consegui conferir os avisos deste aparelho.'));
})();
