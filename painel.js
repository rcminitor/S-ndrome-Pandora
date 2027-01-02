/* ==========================================================================
   Painel de acompanhamento — páginas, janelas, KPIs, gráfico e galeria
   Sem dependências externas: funciona abrindo o index.html direto do disco.
   ========================================================================== */
(function () {
  'use strict';

  const STORE_KEY = 'pandora.registros.v1';
  const METAS_KEY = 'pandora.metas.v4';
  const INVENTARIO = window.PANDORA_ACERVO
    ? window.PANDORA_ACERVO.inventario()
    : (Array.isArray(window.DADOS_INVENTARIO) ? window.DADOS_INVENTARIO : []);
  const FICHAMENTOS = window.PANDORA_ACERVO
    ? window.PANDORA_ACERVO.fichamentos()
    : (Array.isArray(window.DADOS_FICHAMENTOS && window.DADOS_FICHAMENTOS.fichamentos)
      ? window.DADOS_FICHAMENTOS.fichamentos : []);
  const CODIGOS_FICHADOS = new Set(FICHAMENTOS.map((f) => String(f.codigo)));
  const normalizar = (valor) => String(valor || '')
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .toLowerCase();

  const IMAGENS = [
    ['Mapas mentais', 'Imagens/Mapas-Mentais/Mapa_Mental_Sindrome_de_Pandora.webp', 'Mapa mental — Síndrome de Pandora'],
    ['Mapas mentais', 'Imagens/Mapas-Mentais/Mapa Mental Estudo da Tese.png', 'Mapa mental — estudo da tese'],
    ['Mapas mentais', 'Imagens/Mapas-Mentais/Mapa_de_Pesquisa_Tese.jpeg', 'Mapa de pesquisa da tese'],
    ['Mapas mentais', 'Imagens/Mapas-Mentais/Complemento_tese.jpeg', 'Complemento da tese'],
    ['Cronogramas', 'Imagens/Cronogramas/Calendário_Artigo.jpeg', 'Calendário do artigo'],
    ['Fichamentos', 'Imagens/Fichamentos/FICHEIRO SMALL ADRENAL GLANDS IN CATS WITH FELINE INTERSTITIAL.png', 'Ficheiro — Small adrenal glands (#50)'],
    ['Fichamentos', 'Imagens/Fichamentos/Ficheiro_Stress in owned cats_behavioural .png', 'Ficheiro — Stress in owned cats'],
    ['Projeto IoT', 'Imagens/Projeto-IoT/pagina-1.png', 'Projeto IoT — caixa de areia'],
    ['Projeto IoT', 'Imagens/Projeto-IoT/pagina-2.png', 'Projeto IoT — fonte de água'],
    ['Projeto IoT', 'Imagens/Projeto-IoT/pagina-3.png', 'Projeto IoT — lista de componentes'],
    ['Ferramentas e método', 'Imagens/Ferramentas-e-Metodo/Sensores_IOT.png', 'Sensores IoT'],
    ['Ferramentas e método', 'Imagens/Ferramentas-e-Metodo/FerramentasIA.jpeg', 'Ferramentas de IA'],
    ['Ferramentas e método', 'Imagens/Ferramentas-e-Metodo/Ferramentas.jpeg', 'Ferramentas'],
    ['Ferramentas e método', 'Imagens/Ferramentas-e-Metodo/Ferramentas de Apoio.jpeg', 'Ferramentas de apoio'],
    ['Ferramentas e método', 'Imagens/Ferramentas-e-Metodo/Mendeley.jpeg', 'Mendeley'],
  ];

  // Plano de trás para frente a partir do prazo da qualificação: segunda, 31/05/2027.
  // Chave nova (v3): os cronogramas anteriores (v1, v2) continuam guardados no navegador.
  const CRONOGRAMA_KEY = 'pandora.cronograma.v3';
  const etapa = (id, nome, cat, catNome, inicio, prazo, obs, extra = {}) =>
    ({ id, nome, cat, catNome, inicio, prazo, obs, concluido: false, dataConclusao: null, ...extra });
  const CRONOGRAMA_PADRAO = [
    etapa('crono-1', 'Revisão Bibliográfica Sistemática & Fichamentos', 'pesquisa', 'Pesquisa', '2026-07-01', '2026-10-31',
      'Núcleo 1 (Fisiologia/HHA) e Núcleo 2 (Tecnologia/Comportamento), atingindo as 34 fontes prioritárias.',
      { concluido: true, dataConclusao: '2026-09-25' }),
    etapa('crono-q0', 'Qualificação: regras do PPGEE e sumário', 'artigo', 'Qualificação', '2026-12-21', '2027-01-02',
      'Regimento PPGEE/UFC 2025: a qualificação não exige artigo (Art. 56). Conferir com quantos dias de antecedência o documento vai à banca; fechar o sumário com o orientador.'),
    etapa('crono-q1', 'Qualificação: introdução e revisão (rascunho)', 'artigo', 'Qualificação', '2027-01-04', '2027-01-22',
      'Fichamentos e Estado da Arte já prontos: ler só as fontes desta parte.'),
    etapa('crono-q2', 'Qualificação: metodologia e proposta (rascunho)', 'artigo', 'Qualificação', '2027-01-25', '2027-02-05',
      'Começar pelo método do Artigo 3 (ultrassom) e seguir para o do Artigo 1. O que depende da CEUA (maio de 2027) entra como proposta.'),
    etapa('crono-q3a', 'Artigo 3 (CBM): manuscrito para a qualificação — prioridade', 'artigo', 'Artigo Científico', '2027-02-08', '2027-03-25',
      'Ultrassom da bexiga e das adrenais. Vai à qualificação como manuscrito. O que depende da CEUA entra sem resultado de dados reais. Carnaval: 08 a 10/02.'),
    etapa('crono-q3', 'Artigo 1 (CMPB): manuscrito para a qualificação', 'artigo', 'Artigo Científico', '2027-03-29', '2027-04-16',
      'Depois do Artigo 3, que tem prioridade. Vai à qualificação como manuscrito.'),
    etapa('crono-q4', 'Qualificação: versão completa revisada', 'artigo', 'Qualificação', '2027-04-19', '2027-04-23',
      'Juntar as partes e os dois manuscritos e revisar. Entrega ao orientador em 23/04.'),
    etapa('crono-q5', 'Leitura do orientador', 'artigo', 'Qualificação', '2027-04-26', '2027-05-04',
      'Sete dias úteis para o orientador ler a versão completa.'),
    etapa('crono-q6', 'Ajustes finais, ABNT e envio à banca', 'artigo', 'Qualificação', '2027-05-05', '2027-05-10',
      'Envio à banca em 10/05, três semanas antes. Confirmar a antecedência com o orientador.'),
    etapa('crono-q7', 'Apresentação da qualificação', 'artigo', 'Qualificação', '2027-05-11', '2027-05-28',
      'Slides e ensaio.'),
    etapa('crono-6', 'Qualificação: prazo final (UFC)', 'artigo', 'Qualificação', '2027-05-31', '2027-05-31',
      'Qualificação na segunda-feira, 31/05/2027.'),
    etapa('crono-q8', 'Artigo 1 (CMPB): ajustes e submissão', 'artigo', 'Artigo Científico', '2027-06-01', '2027-06-30',
      'Data provisória: depende da CEUA, prevista para maio de 2027. A defesa exige artigo aceito em revista A1/A2 da Engenharias IV (Art. 55, V).'),
    etapa('crono-2', 'Especificação e Arquitetura de Sensores IoT', 'iot', 'Projeto IoT', '2027-04-01', '2027-04-30',
      'Dimensionamento de células de carga, microfone INMP441, AHT10 e placa ESP32-S3-CAM. Fase da tese, com prazo final em 31/05/2027.'),
    etapa('crono-ceua', 'CEUA: submissão do protocolo', 'pesquisa', 'Ética', '2027-05-01', '2027-05-31',
      'Prevista para maio de 2027, com a carta de anuência do HV-UECE.'),
    etapa('crono-3', 'Montagem e Calibração dos Dispositivos (Bancada IoT)', 'iot', 'Projeto IoT', '2027-05-01', '2027-05-31',
      'Prototipagem da caixa de areia instrumentada e da fonte de água com pesagem contínua. Fase da tese, com prazo final em 31/05/2027.'),
    etapa('crono-5', 'Coleta Experimental de Dados Comportamentais', 'pesquisa', 'Experimentos', '2027-06-01', '2027-07-31',
      'Depende da CEUA (maio de 2027); datas a confirmar. Registro contínuo de frequência de uso, permanência, peso e eventos externos.'),
    etapa('crono-7', 'Desenvolvimento do Pipeline de IA e Análise de Padrões', 'ia', 'Inteligência Artificial', '2027-06-01', '2027-07-31',
      'Modelos para classificação de eventos e detecção precoce de "sickness behaviors" em felinos.'),
    etapa('crono-8', 'Redação Completa da Tese de Doutorado', 'tese', 'Tese', '2027-06-01', '2027-08-31',
      'Consolidação de todos os capítulos: introdução, revisão, metodologia experimental, resultados e discussão.'),
    etapa('crono-9', 'Depósito e Defesa da Tese de Doutorado', 'tese', 'Defesa', '2027-09-01', '2027-09-30',
      'Homologação final e defesa pública perante a comissão examinadora do Programa na UFC.',
      { prazoLimite: '2028-05-31' }),
  ];

  // 31/05/2027 é a data final da qualificação e não muda (Romulo, 26/12/2026): nem por arrasto, edição,
  // exclusão, cópia importada ou cronograma antigo salvo no navegador. As etapas que levam até ela
  // e as de sensores IoT não passam desse dia.
  const QUALIFICACAO = '2027-05-31';
  const ATE_A_QUALIFICACAO = /^crono-(q[0-7]a?|2|3)$/;
  function recusaData(id, inicio, prazo) {
    if (id === 'crono-6' && (inicio !== QUALIFICACAO || prazo !== QUALIFICACAO)) return 'A data da qualificação é fixa: 31/05/2027.';
    if (ATE_A_QUALIFICACAO.test(id) && prazo > QUALIFICACAO) return 'Esta etapa termina até 31/05/2027, data final da qualificação.';
    return '';
  }
  function fixarQualificacao(etapas) {
    const padrao = (id) => CRONOGRAMA_PADRAO.find((p) => p.id === id);
    etapas.forEach((e) => {
      if (recusaData(e.id, e.inicio, e.prazo)) Object.assign(e, { inicio: padrao(e.id).inicio, prazo: padrao(e.id).prazo });
      if (e.obs) e.obs = String(e.obs).replace('Fase da tese, depois da qualificação.', 'Fase da tese, com prazo final em 31/05/2027.');
    });
    if (!etapas.some((e) => e.id === 'crono-6')) etapas.push({ ...padrao('crono-6') });
    return etapas.sort((a, b) => a.prazo.localeCompare(b.prazo));
  }

  let cronograma = lerArray(CRONOGRAMA_KEY, CRONOGRAMA_PADRAO)
    .filter((item) => item && typeof item === 'object' && item.id && item.nome && item.prazo);
  if (!cronograma.length) cronograma = JSON.parse(JSON.stringify(CRONOGRAMA_PADRAO));
  // Decisões do Romulo que mudam etapas de um cronograma já salvo no navegador: cada uma é aplicada
  // uma única vez, só nas etapas listadas; conclusões e demais edições são mantidas.
  const CRONOGRAMA_AJUSTES = [
    // 23/12/2026: Artigos 3 e 1 na qualificação, prioridade para o 3.
    ['pandora.cronograma.ajuste-20261223', ['crono-q2', 'crono-q3a', 'crono-q3', 'crono-q4', 'crono-q8', 'crono-ceua']],
    // 26/12/2026: qualificação em 31/05/2027.
    ['pandora.cronograma.ajuste-20261226', ['crono-q3a', 'crono-q3', 'crono-q4', 'crono-q5', 'crono-q6', 'crono-q7', 'crono-6', 'crono-q8']],
  ];
  CRONOGRAMA_AJUSTES.filter(([chave]) => !ler(chave, false)).forEach(([chave, ids]) => {
    ids.forEach((id) => {
      const nova = JSON.parse(JSON.stringify(CRONOGRAMA_PADRAO.find((e) => e.id === id)));
      const atual = cronograma.find((e) => e.id === id);
      if (atual) Object.assign(atual, nova, { concluido: atual.concluido, dataConclusao: atual.dataConclusao });
      else if (id === 'crono-q3a' || id === 'crono-ceua') cronograma.push(nova);
    });
    cronograma.sort((a, b) => a.prazo.localeCompare(b.prazo));
    gravar(CRONOGRAMA_KEY, cronograma);
    gravar(chave, true);
  });
  fixarQualificacao(cronograma);
  let filtroCronoAtual = 'todos';

  // Gantt helpers (module-level so initGantt can read after each renderGantt)
  let gCS = null, gTotalMs = 0;
  const CAT_C = { pesquisa: '#6366f1', iot: '#f59e0b', artigo: '#10b981', ia: '#8b5cf6', tese: '#ef4444', geral: '#64748b' };
  function gMs(iso) { return new Date(iso + 'T12:00:00').getTime(); }
  function gIni(e, i) {
    if (e.inicio) return e.inicio;
    const d = new Date(e.prazo + 'T12:00:00');
    d.setDate(1);
    d.setMonth(d.getMonth() - 1);
    return d.toISOString().slice(0, 10);
  }

  const METAS_PADRAO = {
    iot:    { nome: '1. Elaborar os projetos IoT', unidade: 'tarefas', total: 12, feitoBase: 0, prazo: '2027-05-31', prazoFixo: true, campo: 'tarefasIot' },
    artigo: { nome: '2. Qualificação — escrever o artigo', unidade: 'páginas', total: 20, feitoBase: 0, prazo: '2027-05-31', prazoFixo: true, campo: 'pagArtigo' },
    tese:   { nome: '3. Apresentar a tese', unidade: 'páginas', total: 150, feitoBase: 0, prazo: '2027-09-30', prazoLimite: '2028-05-31', campo: 'pagTese' },
  };

  // ------------------------------------------------------------------ util
  const $ = (s, r = document) => r.querySelector(s);
  const $$ = (s, r = document) => Array.from(r.querySelectorAll(s));
  const esc = (t) => String(t).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const fmt = (n, d = 1) => (n == null || isNaN(n) ? '—' : Number(n).toLocaleString('pt-BR', { maximumFractionDigits: d }));
  const hoje = () => { const d = new Date(); d.setHours(0, 0, 0, 0); return d; };
  const diaLocal = (d = new Date()) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
  const parseData = (s) => { const [y, m, d] = s.split('-').map(Number); return new Date(y, m - 1, d); };
  const dataBR = (s) => parseData(s).toLocaleDateString('pt-BR');
  const semanasEntre = (a, b) => (b - a) / (7 * 864e5);

  function ler(key, padrao) {
    try { const v = JSON.parse(localStorage.getItem(key)); return v ?? padrao; } catch (e) { return padrao; }
  }
  function lerArray(key, padrao) {
    const v = ler(key, padrao);
    return Array.isArray(v) ? v : JSON.parse(JSON.stringify(padrao));
  }
  function lerObjeto(key) {
    const v = ler(key, {});
    return v && typeof v === 'object' && !Array.isArray(v) ? v : {};
  }
  function gravar(key, v) { try { localStorage.setItem(key, JSON.stringify(v)); } catch (e) { naoGravou(); } }

  // Semanas: derivadas dos dados do cofre + automáticas (dados_progresso.js) + complemento manual.
  // Fichamentos e artigos lidos são calculados dos dados_fichamentos.js e dados_leituras.js.
  // Um valor digitado (> 0) prevalece sobre o automático; horas, IoT e páginas são só manuais.
  const CAMPOS = ['paginasLidas', 'artigosLidos', 'fichamentos', 'pagQualificacao', 'pagArtigo', 'pagTese', 'tarefasIot', 'horas'];
  const autoBruto = window.DADOS_PROGRESSO && window.DADOS_PROGRESSO.semanas;
  const AUTO = Array.isArray(autoBruto) ? autoBruto : [];
  let manuais = lerArray(STORE_KEY, [])
    .filter((item) => item && typeof item === 'object' && typeof item.semana === 'string');
  let registros = [];
  function getMondayISO(iso) {
    const d = new Date(iso.slice(0, 10) + 'T12:00:00');
    const offset = (d.getDay() + 6) % 7;
    d.setDate(d.getDate() - offset);
    return d.toISOString().slice(0, 10);
  }
  function derivarDosDados() {
    const fichMap = {}, leitMap = {};
    const fichamentos = window.PANDORA_ACERVO
      ? window.PANDORA_ACERVO.fichamentos()
      : FICHAMENTOS;
    const leituras = Array.isArray(window.DADOS_LEITURAS) ? window.DADOS_LEITURAS : [];
    fichamentos.forEach((f) => {
      if (!f.data) return;
      const s = getMondayISO(f.data);
      fichMap[s] = (fichMap[s] || 0) + 1;
    });
    leituras.forEach((l) => {
      if (!l.eu_li || l.eu_li_estado === 'parte') return;   // artigo lido = marcado como inteiro
      const s = getMondayISO(l.eu_li);
      leitMap[s] = (leitMap[s] || 0) + 1;
    });
    return { fichMap, leitMap };
  }
  function mesclar() {
    const { fichMap, leitMap } = derivarDosDados();
    const mapa = {};
    AUTO.forEach((a) => {
      mapa[a.semana] = { semana: a.semana, obs: '', auto: a };
      CAMPOS.forEach((k) => { mapa[a.semana][k] = +a[k] || 0; });
    });
    const semanasDerivadas = new Set([...Object.keys(fichMap), ...Object.keys(leitMap)]);
    semanasDerivadas.forEach((s) => {
      if (!mapa[s]) { mapa[s] = { semana: s, obs: '' }; CAMPOS.forEach((k) => { mapa[s][k] = 0; }); }
      if (fichMap[s] != null) mapa[s].fichamentos = fichMap[s];
      if (leitMap[s] != null) mapa[s].artigosLidos = leitMap[s];
      mapa[s].derivado = true;
    });
    manuais.forEach((m) => {
      const r = mapa[m.semana] || (mapa[m.semana] = { semana: m.semana, obs: '' });
      CAMPOS.forEach((k) => { if (+m[k] > 0) r[k] = +m[k]; else if (r[k] == null) r[k] = 0; });
      if (m.obs) r.obs = m.obs;
      r.manual = true;
    });
    registros = Object.values(mapa).sort((a, b) => a.semana.localeCompare(b.semana));
  }
  mesclar();
  const metasSalvas = lerObjeto(METAS_KEY);
  // Junta o que está salvo (ou veio de uma cópia) ao padrão; prazo fixo sempre vem do padrão.
  const montarMetas = (salvas) => Object.fromEntries(Object.entries(METAS_PADRAO).map(([k, padrao]) => {
    const salva = salvas[k];
    return [k, { ...padrao, ...(salva && typeof salva === 'object' && !Array.isArray(salva) ? salva : {}),
      ...(padrao.prazoFixo ? { prazo: padrao.prazo, prazoFixo: true } : {}) }];
  }));
  let metas = montarMetas(metasSalvas);
  const salvarRegistros = () => { manuais.sort((a, b) => a.semana.localeCompare(b.semana)); gravar(STORE_KEY, manuais); mesclar(); renderTudo(); };

  const escrita = (r) => (+r.pagQualificacao || 0) + (+r.pagArtigo || 0) + (+r.pagTese || 0);
  const METRICAS = {
    leitura: { nome: 'Páginas lidas', f: (r) => +r.paginasLidas || 0, cor: 'var(--blue-light)' },
    escrita: { nome: 'Páginas escritas', f: escrita, cor: 'var(--orange-primary)' },
    horas:   { nome: 'Horas de estudo', f: (r) => +r.horas || 0, cor: 'var(--pink-primary)' },
    iot:     { nome: 'Tarefas IoT', f: (r) => +r.tarefasIot || 0, cor: '#22c55e' },
  };

  const media = (a) => (a.length ? a.reduce((s, x) => s + x, 0) / a.length : null);
  const desvio = (a) => { if (a.length < 2) return 0; const m = media(a); return Math.sqrt(a.reduce((s, x) => s + (x - m) ** 2, 0) / (a.length - 1)); };

  // Φ(x) — aproximação de Abramowitz & Stegun 26.2.17
  function phi(x) {
    const t = 1 / (1 + 0.2316419 * Math.abs(x));
    const d = 0.3989423 * Math.exp(-x * x / 2);
    const p = d * t * (0.3193815 + t * (-0.3565638 + t * (1.781478 + t * (-1.821256 + t * 1.330274))));
    return x > 0 ? 1 - p : p;
  }

  function progressoMeta(k, usarLimite) {
    const m = usarLimite && metas[k].prazoLimite ? { ...metas[k], prazo: metas[k].prazoLimite } : metas[k];
    const feito = (+m.feitoBase || 0) + registros.reduce((s, r) => s + (+r[m.campo] || 0), 0);
    const falta = Math.max(0, m.total - feito);
    const semanas = Math.max(0, semanasEntre(hoje(), parseData(m.prazo)));
    const serie = registros.map((r) => +r[m.campo] || 0);
    let prob = null;
    if (falta === 0 || m.concluidoManual) prob = 1;
    else if (semanas <= 0) prob = 0;
    else if (serie.length >= 2) {
      const mu = media(serie), sd = Math.max(desvio(serie), mu * 0.15, 0.5);
      prob = 1 - phi((falta - semanas * mu) / (Math.sqrt(semanas) * sd));
    }
    const pct = m.concluidoManual ? 1 : Math.min(1, feito / (m.total || 1));
    return { ...m, feito, falta, semanas, pct, prob, ritmoNecessario: semanas > 0 ? falta / semanas : null, ritmo: media(serie) };
  }

  // ---------------------------------------------------- páginas (rotas)
  // Fichamentos agora é uma visão dentro do Acervo; o endereço antigo continua valendo.
  function modoAcervo(modo) {
    const fich = modo === 'fichamentos';
    const f = $('#acervoFontes'), h = $('#acervoFichamentos');
    if (f) f.hidden = fich;
    if (h) h.hidden = !fich;
    $$('#acervoModo [data-modo]').forEach((b) => b.classList.toggle('pn-btn-primary', b.dataset.modo === modo));
  }
  // Visão geral e Galeria agora são seções do Painel; os endereços antigos continuam valendo.
  const ALIAS_PAINEL = { 'tab-overview': 'visao', 'tab-galeria': 'galeria' };
  function modoPainel(modo) {
    [['visao', 'Visao'], ['galeria', 'Galeria']].forEach(([k, nome]) => {
      const e = $('#painel' + nome);
      if (e) e.hidden = k !== modo;
    });
    $$('#painelModo [data-modo]').forEach((b) => b.classList.toggle('pn-btn-primary', b.dataset.modo === modo));
  }
  function irPara(id, inicial) {
    if (ALIAS_PAINEL[id]) { modoPainel(ALIAS_PAINEL[id]); id = 'tab-painel'; }
    else if (id === 'tab-painel' && !inicial) modoPainel('visao');
    if (id === 'tab-fichamentos') { id = 'tab-inventory'; modoAcervo('fichamentos'); }
    else if (id === 'tab-leitura') id = 'tab-agentes';          // endereço antigo da leitura
    else if (id === 'tab-inventory' && !inicial) modoAcervo('fontes');
    const pane = document.getElementById(id);
    if (!pane) return;
    if (!pane.classList.contains('tab-pane')) {   // âncora de dentro de uma aba (ex.: #leitura-card-51)
      const dona = pane.closest('.tab-pane');
      if (dona && !dona.classList.contains('active')) irPara(dona.id, true);
      if (dona) pane.scrollIntoView({ block: 'start' });
      return;
    }
    const btn = $(`.tab-btn[data-tab="${id}"]`);
    $$('.tab-btn').forEach((b) => { b.classList.toggle('active', b === btn); b.setAttribute('aria-selected', b === btn); });
    $$('.tab-pane').forEach((p) => p.classList.toggle('active', p.id === id));
    if (!inicial && location.hash !== '#' + id) history.replaceState(null, '', '#' + id);
    if (btn) {
      const nav = btn.parentElement;
      if (nav && nav.scrollWidth > nav.clientWidth) nav.scrollTo({ left: btn.offsetLeft - nav.clientWidth / 2 + btn.offsetWidth / 2, behavior: 'smooth' });
    }
  }
  function initRotas() {
    $$('.tab-btn').forEach((b) => b.addEventListener('click', () => irPara(b.dataset.tab)));
    $$('#acervoModo [data-modo]').forEach((b) => b.addEventListener('click', () => modoAcervo(b.dataset.modo)));
    $$('#painelModo [data-modo]').forEach((b) => b.addEventListener('click', () => modoPainel(b.dataset.modo)));
    window.pandoraIrPara = irPara;
    document.addEventListener('click', (e) => {
      const g = e.target.closest('[data-goto]');
      if (g) {
        fecharModal();
        irPara(g.dataset.goto);
        if (g.dataset.filterNucleo) {
          const pill = $(`.filter-pill[data-filter="${g.dataset.filterNucleo}"]`);
          if (pill) pill.click();
        }
        const nav = $('.tab-nav-wrapper');
        if (nav) window.scrollTo({ top: Math.max(0, nav.offsetTop - 80), behavior: 'smooth' });
      }
    });
    window.addEventListener('hashchange', () => irPara(location.hash.slice(1)));
    const h0 = location.hash.slice(1);
    irPara(h0 === 'tab-fichamentos' || h0 === 'tab-leitura' || ALIAS_PAINEL[h0] || (h0 && $(`.tab-btn[data-tab="${h0}"]`)) ? h0 : 'tab-painel', true);
    if ('scrollRestoration' in history) history.scrollRestoration = 'manual';
    if (location.hash) window.scrollTo(0, 0);
  }

  // ------------------------------------------------------------ janelas
  let modalAberto = null, focoAnterior = null;
  function abrirModal(id) {
    const m = document.getElementById(id);
    if (!m || m === modalAberto) return;      // trocar o PDF na mesma janela não a fecha
    fecharModal();
    focoAnterior = document.activeElement;
    m.hidden = false;
    requestAnimationFrame(() => m.classList.add('open'));
    document.body.style.overflow = 'hidden';
    modalAberto = m;
    $('.pn-modal-close', m).focus();
  }
  function fecharModal() {
    if (!modalAberto) return;
    const m = modalAberto; modalAberto = null;
    if (m.querySelector('#secTravei')) window.pandoraTravei.fechar();
    m.classList.remove('open');
    setTimeout(() => { m.hidden = true; }, 200);
    document.body.style.overflow = '';
    if (focoAnterior) focoAnterior.focus();
  }
  window.abrirModal = abrirModal;
  window.fecharModal = fecharModal;
  function initModais() {
    document.addEventListener('click', (e) => {
      const t = e.target.closest('[data-modal]');
      if (t) { abrirModal(t.dataset.modal); return; }
      if (e.target.closest('.pn-modal-close') || e.target.classList.contains('pn-modal')) fecharModal();
    });
    document.addEventListener('keydown', (e) => {
      if (!modalAberto) return;
      if (e.key === 'Escape') { fecharModal(); return; }
      if (modalAberto.id === 'modalImg') { if (e.key === 'ArrowRight') navLb(1); if (e.key === 'ArrowLeft') navLb(-1); }
    });
  }

  // ------------------------------------------------------------ galeria
  let galFiltro = 'Todas', galVisiveis = [], lbIdx = 0;
  function renderGaleriaLista() { galVisiveis = IMAGENS.filter((i) => galFiltro === 'Todas' || i[0] === galFiltro); }
  function renderGaleria() {
    if (!$('#galFiltros') || !$('#pnGallery')) return;
    const cats = ['Todas', ...new Set(IMAGENS.map((i) => i[0]))];
    $('#galFiltros').innerHTML = cats.map((c) => `<button class="filter-pill ${c === galFiltro ? 'active' : ''}" data-gal="${esc(c)}" type="button">${esc(c)}</button>`).join('');
    galVisiveis = IMAGENS.filter((i) => galFiltro === 'Todas' || i[0] === galFiltro);
    $('#pnGallery').innerHTML = galVisiveis.map((i, n) => `
      <figure class="pn-thumb" data-idx="${n}" tabindex="0" role="button" aria-label="Ampliar ${esc(i[2])}">
        <img src="${encodeURI(i[1])}" alt="${esc(i[2])}" loading="lazy" onerror="this.closest('figure').classList.add('pn-missing')">
        <figcaption><span>${esc(i[0])}</span>${esc(i[2])}</figcaption>
      </figure>`).join('');
    if ($('#galeriaCount')) $('#galeriaCount').textContent = IMAGENS.length;
  }
  function abrirLb(n) { $('#modalImg').classList.remove('zoom'); lbIdx = n; const i = galVisiveis[n]; $('#lbImg').src = encodeURI(i[1]); $('#lbImg').alt = i[2]; $('#lbCap').textContent = `${i[2]} · ${n + 1}/${galVisiveis.length}`; if (!modalAberto) abrirModal('modalImg'); }
  function navLb(d) { abrirLb((lbIdx + d + galVisiveis.length) % galVisiveis.length); }
  function abrirDestaque(f) {
    galVisiveis = $$(`.pn-open-img[data-grupo="${f.dataset.grupo}"]`).map((x) => ['', x.dataset.src, x.dataset.cap]);
    abrirLb($$(`.pn-open-img[data-grupo="${f.dataset.grupo}"]`).indexOf(f));
  }
  function initGaleria() {
    document.addEventListener('click', (e) => { const f = e.target.closest('.pn-open-img'); if (f) abrirDestaque(f); });
    document.addEventListener('keydown', (e) => { const f = e.target.closest && e.target.closest('.pn-open-img'); if (f && (e.key === 'Enter' || e.key === ' ')) { e.preventDefault(); abrirDestaque(f); } });
    const filtros = $('#galFiltros'), galeria = $('#pnGallery'), imagem = $('#lbImg');
    if (filtros) filtros.addEventListener('click', (e) => { const b = e.target.closest('[data-gal]'); if (b) { galFiltro = b.dataset.gal; renderGaleria(); } });
    if (galeria) {
      galeria.addEventListener('click', (e) => { const f = e.target.closest('.pn-thumb'); if (f) { renderGaleriaLista(); abrirLb(+f.dataset.idx); } });
      galeria.addEventListener('keydown', (e) => { const f = e.target.closest('.pn-thumb'); if (f && (e.key === 'Enter' || e.key === ' ')) { e.preventDefault(); abrirLb(+f.dataset.idx); } });
    }
    if (imagem) imagem.addEventListener('click', () => $('#modalImg').classList.toggle('zoom'));
    if ($('.pn-lb-prev')) $('.pn-lb-prev').addEventListener('click', () => navLb(-1));
    if ($('.pn-lb-next')) $('.pn-lb-next').addEventListener('click', () => navLb(1));
  }

  // --------------------------------------------------------------- KPIs
  function kpi(icone, valor, rotulo, detalhe, tendencia) {
    const t = tendencia == null ? '' : `<span class="pn-trend ${tendencia >= 0 ? 'up' : 'down'}">${tendencia >= 0 ? '▲' : '▼'} ${fmt(Math.abs(tendencia), 0)}%</span>`;
    return `<div class="pn-kpi">${icone ? `<img class="pn-kpi-img" src="${encodeURI(icone)}" alt="" loading="lazy">` : ''}<div class="pn-kpi-top">${t}</div><div class="pn-kpi-val">${valor}</div><div class="pn-kpi-lbl">${rotulo}</div><div class="pn-kpi-det">${detalhe}</div></div>`;
  }
  function tendencia(f) {
    if (registros.length < 2) return null;
    const ult = f(registros[registros.length - 1]);
    const ant = media(registros.slice(-5, -1).map(f));
    return ant ? ((ult - ant) / ant) * 100 : null;
  }
  // ----------------------------------------------------- cópia em arquivo
  // Tudo que o Painel guarda só no navegador e que ele não consegue recalcular.
  function montarCopia() {
    return {
      exportado: new Date().toISOString(), metas, registros: manuais,
      cronograma, foco: lerObjeto(FOCO_KEY),
    };
  }
  const DATA_ISO = /^\d{4}-\d{2}-\d{2}$/;
  const etapaValida = (e) => e && typeof e === 'object' && e.id && e.nome && DATA_ISO.test(e.prazo)
    && (!e.inicio || DATA_ISO.test(e.inicio)) && (!e.dataConclusao || DATA_ISO.test(e.dataConclusao));
  // Junta o tempo de foco por dia e fica com o maior valor: importar uma cópia antiga não apaga o que veio depois.
  function juntarFoco(atual, copia) {
    const saida = { ...atual };
    Object.entries(copia && typeof copia === 'object' ? copia : {}).forEach(([dia, t]) => {
      if (!DATA_ISO.test(dia) || !t) return;
      const a = saida[dia] || {};
      saida[dia] = {
        escrita: Math.max(+a.escrita || 0, +t.escrita || 0),
        leitura: Math.max(+a.leitura || 0, +t.leitura || 0),
      };
    });
    return saida;
  }
  // Cópias antigas, sem cronograma nem foco, continuam valendo. Confere o arquivo inteiro antes de
  // trocar qualquer dado: um registro ruim não pode deixar metade da cópia aplicada.
  const semanaValida = (r) => r && typeof r === 'object' && DATA_ISO.test(r.semana);
  function aplicarCopia(j) {
    if (!j || !Array.isArray(j.registros) || !j.registros.every(semanaValida)) throw new Error('formato');
    const etapas = Array.isArray(j.cronograma) ? j.cronograma : [];
    if (!etapas.every(etapaValida)) throw new Error('cronograma');
    const partes = [`${j.registros.length} semana(s)`];
    manuais = j.registros;
    if (j.metas) { metas = montarMetas(j.metas); gravar(METAS_KEY, metas); renderMetasForm(); }
    if (j.foco) { gravar(FOCO_KEY, juntarFoco(lerObjeto(FOCO_KEY), j.foco)); partes.push('tempo de foco'); }
    if (etapas.length && confirm(`Trocar o cronograma deste navegador pelo do arquivo (${etapas.length} etapas)?`)) {
      cronograma = etapas; salvarCronograma(); partes.push('cronograma');
    }
    salvarRegistros();
    return partes.join(', ');
  }

  // ----------------------------------------------------------- registro
  function renderTabela() {
    const t = $('#pnTabela');
    if (!registros.length) { t.innerHTML = '<tbody><tr><td>Nenhuma semana registrada.</td></tr></tbody>'; return; }
    t.innerHTML = `<thead><tr><th>Semana</th><th>Origem</th><th>Pág. lidas</th><th>Artigos</th><th>Fichamentos</th><th>Qualificação (pág.)</th><th>Artigo (pág.)</th><th>Tese (pág.)</th><th>IoT</th><th>Horas</th><th>Obs.</th><th></th></tr></thead><tbody>` +
      registros.slice().reverse().map((r) => `<tr><td>${dataBR(r.semana)}</td><td title="${r.derivado ? 'Calculado dos dados do cofre' : ''}${r.auto ? ' · Painel de Estudo (progresso.py)' : ''}${r.manual ? ' · complemento manual' : ''}">${r.derivado ? '📊' : ''}${r.auto ? '🤖' : ''}${r.manual ? '✍️' : ''}</td><td>${fmt(r.paginasLidas)}</td><td>${fmt(r.artigosLidos)}</td><td>${fmt(r.fichamentos)}</td><td>${fmt(r.pagQualificacao || 0)}</td><td>${fmt(r.pagArtigo)}</td><td>${fmt(r.pagTese)}</td><td>${fmt(r.tarefasIot)}</td><td>${fmt(r.horas)}</td><td>${esc(r.obs || '')}</td><td><button class="pn-btn pn-btn-sm" data-edit="${r.semana}" type="button">${r.manual ? 'Editar' : 'Completar'}</button>${r.manual ? ` <button class="pn-btn pn-btn-sm pn-btn-danger" data-del="${r.semana}" type="button">Excluir manual</button>` : ''}</td></tr>`).join('') + '</tbody>' +
      `<caption class="pn-muted" style="caption-side:bottom;text-align:left;padding-top:8px">📊 = calculado dos dados do cofre (fichamentos e leituras) · 🤖 = Painel de Estudo (progresso.py) · ✍️ = complemento manual. Um valor digitado prevalece sobre o automático; horas, IoT e páginas são só manuais.${window.DADOS_PROGRESSO ? ` Painel atualizado em ${dataBR(window.DADOS_PROGRESSO.atualizado.slice(0, 10))}.` : ''}</caption>`;
  }
  function segundaDe(d) { const x = new Date(d); const dia = (x.getDay() + 6) % 7; x.setDate(x.getDate() - dia); return diaLocal(x); }
  function initRegistro() {
    const f = $('#pnForm');
    f.semana.value = segundaDe(hoje());
    f.addEventListener('submit', (e) => {
      e.preventDefault();
      const r = Object.fromEntries(new FormData(f));
      r.semana = segundaDe(parseData(r.semana));
      ['paginasLidas', 'artigosLidos', 'fichamentos', 'pagQualificacao', 'pagArtigo', 'pagTese', 'tarefasIot', 'horas'].forEach((k) => { r[k] = Math.max(0, +r[k] || 0); });
      manuais = manuais.filter((x) => x.semana !== r.semana).concat(r);
      salvarRegistros();
      toast(`Semana de ${dataBR(r.semana)} salva.`);
    });
    f.addEventListener('reset', () => setTimeout(() => { f.semana.value = segundaDe(hoje()); }));
    $('#pnTabela').addEventListener('click', (e) => {
      const d = e.target.closest('[data-del]'), ed = e.target.closest('[data-edit]');
      if (d && confirm(`Apagar a semana de ${dataBR(d.dataset.del)}?`)) { manuais = manuais.filter((x) => x.semana !== d.dataset.del); salvarRegistros(); }
      if (ed) { const r = manuais.find((x) => x.semana === ed.dataset.edit) || { semana: ed.dataset.edit }; f.reset(); setTimeout(() => { Object.keys(r).forEach((k) => { if (f[k]) f[k].value = r[k]; }); f.semana.value = ed.dataset.edit; }); f.scrollIntoView({ behavior: 'smooth' }); toast(`Semana de ${dataBR(ed.dataset.edit)} carregada no formulário acima.`); }
    });
    $('#pnExport').addEventListener('click', () => {
      const blob = new Blob([JSON.stringify(montarCopia(), null, 2)], { type: 'application/json' });
      const a = Object.assign(document.createElement('a'), { href: URL.createObjectURL(blob), download: 'acompanhamento_semanal.json' });
      a.click(); URL.revokeObjectURL(a.href);
    });
    $('#pnImport').addEventListener('change', async (e) => {
      const file = e.target.files[0]; if (!file) return;
      try {
        toast(`Importado: ${aplicarCopia(JSON.parse(await file.text()))}.`);
      } catch (err) { toast('Arquivo inválido.'); }
      e.target.value = '';
    });
    $('#pnClear').addEventListener('click', () => { if (confirm('Apagar todos os registros semanais deste navegador? Exporte antes se quiser guardar.')) { manuais = []; salvarRegistros(); } });
  }

  // -------------------------------------------------------------- metas
  function renderMetasForm() {
    $('#pnMetasForm').innerHTML = Object.entries(metas).map(([k, m]) => `
      <fieldset class="pn-fieldset"><legend>${esc(m.nome)}</legend>
        <label>Meta total (${m.unidade})<input type="number" min="1" step="1" data-k="${k}" data-f="total" value="${m.total}"></label>
        <label>Já feito antes dos registros<input type="number" min="0" step="0.5" data-k="${k}" data-f="feitoBase" value="${m.feitoBase}"></label>
        <label>Prazo${m.prazoFixo ? ' (data fixa)' : ''}<input type="date" data-k="${k}" data-f="prazo" value="${m.prazo}"${m.prazoFixo ? ' disabled' : ''}></label>
        ${m.prazoLimite ? `<label>Prazo limite<input type="date" data-k="${k}" data-f="prazoLimite" value="${m.prazoLimite}"></label>` : ''}
        <label style="display:flex; align-items:center; gap:8px; cursor:pointer; margin-top:6px;">
          <input type="checkbox" data-k="${k}" data-f="concluidoManual" ${m.concluidoManual ? 'checked' : ''} style="cursor:pointer; width:auto;">
          <span>Marco concluído</span>
        </label>
      </fieldset>`).join('') + `<p class="pn-muted pn-span3">Os valores iniciais são apenas exemplos editáveis — ajuste-os à sua realidade e às normas do programa. O prazo de 31/05/2027 é fixo.</p>`;
  }

  function renderGantt() {
    const el = $('#pnTimeline');
    if (!el) return;
    if (!cronograma.length) { el.innerHTML = '<p class="pn-muted">Nenhuma etapa no cronograma ainda.</p>'; return; }

    const starts = cronograma.map((e, i) => gMs(gIni(e, i)));
    const ends = cronograma.map((e) => gMs(e.prazo));
    const csDate = new Date(Math.min(...starts)); csDate.setDate(1);
    const ceDate = new Date(Math.max(...ends)); ceDate.setMonth(ceDate.getMonth() + 1, 0);
    gCS = csDate; gTotalMs = ceDate.getTime() - csDate.getTime();

    const pL = (ms) => ((ms - csDate.getTime()) / gTotalMs * 100).toFixed(2) + '%';
    const pW = (s, e) => (Math.max(0, e - s) / gTotalMs * 100).toFixed(2) + '%';

    const MESES = ['Jan', 'Fev', 'Mar', 'Abr', 'Mai', 'Jun', 'Jul', 'Ago', 'Set', 'Out', 'Nov', 'Dez'];
    const months = []; const mIt = new Date(csDate);
    while (mIt <= ceDate) { months.push(new Date(mIt)); mIt.setMonth(mIt.getMonth() + 1); }

    const todayMs = new Date().setHours(12, 0, 0, 0);
    // A linha do tempo começa depois da coluna de nomes: a fração vale só para o espaço que sobra.
    const todayPos = todayMs >= csDate.getTime() && todayMs <= ceDate.getTime()
      ? ((todayMs - csDate.getTime()) / gTotalMs).toFixed(4) : null;
    const minW = Math.max(680, months.length * 80);

    el.innerHTML = `
<div class="gantt-scroll">
  <div class="gantt-canvas" style="min-width:${minW}px">
    <div class="gantt-head">
      <div class="gantt-namecol"></div>
      <div class="gantt-tlcol" style="height:28px">
        ${months.map((m) => `<div class="gantt-mlbl" style="left:${pL(m)}">${MESES[m.getMonth()]} ${m.getFullYear()}</div>`).join('')}
      </div>
    </div>
    ${cronograma.map((e, i) => {
      const ini = gIni(e, i);
      const color = CAT_C[e.cat] || CAT_C.geral;
      return `<div class="gantt-row" data-id="${e.id}">
        <div class="gantt-namecol">
          <span class="gantt-dot" style="background:${color}"></span>
          <span class="gantt-lbl" title="${esc(e.nome)}">${esc(e.nome)}</span>
          ${e.id === 'crono-6' ? '' : `<button type="button" class="gantt-delbtn" data-gdel="${e.id}" title="Excluir">×</button>`}
        </div>
        <div class="gantt-tlcol">
          ${months.map((m) => `<div class="gantt-gridln" style="left:${pL(m)}"></div>`).join('')}
          <div class="gantt-bar${e.concluido ? ' gantt-done' : ''}"
            data-gedit="${e.id}" data-ini="${ini}"
            style="left:${pL(gMs(ini))};width:${pW(gMs(ini), gMs(e.prazo))};background:${e.concluido ? '#10b981' : color}"
            title="${esc(e.nome)} — ${dataBR(ini)} → ${dataBR(e.prazo)}">
            <span>${esc(e.nome.length > 22 ? e.nome.slice(0, 20) + '…' : e.nome)}</span>
          </div>
        </div>
      </div>`;
    }).join('')}
    ${todayPos != null ? `<div class="gantt-today" title="Hoje" style="left:calc(var(--gantt-nomes) + (100% - var(--gantt-nomes)) * ${todayPos})"></div>` : ''}
  </div>
</div>
<div class="gantt-footer">
  <button type="button" class="pn-btn pn-btn-sm" id="btnGanttAdd">+ Nova etapa</button>
  <div class="gantt-leg">
    ${Object.entries(CAT_C).map(([k, c]) => `<span><i style="background:${c}"></i>${k}</span>`).join('')}
    <span><i style="background:#22c55e"></i>hoje</span>
  </div>
</div>`;
  }

  function initMetas() {
    renderMetasForm();
    $('#pnMetasForm').addEventListener('change', (e) => {
      const i = e.target; if (!i.dataset.k) return;
      const val = i.type === 'checkbox' ? i.checked : (i.type === 'number' ? Math.max(0, +i.value || 0) : i.value);
      metas[i.dataset.k] = { ...metas[i.dataset.k], [i.dataset.f]: val };
      gravar(METAS_KEY, metas); renderTudo();
    });
  }

  function initGantt() {
    const el = $('#pnTimeline');
    if (!el) return;
    const modal = $('#modalGanttEditar');

    // Abrir modal de edição ao clicar numa barra
    el.addEventListener('click', (ev) => {
      const del = ev.target.closest('[data-gdel]');
      const bar = ev.target.closest('[data-gedit]');
      const add = ev.target.closest('#btnGanttAdd');

      if (del) {
        const id = del.dataset.gdel;
        const item = cronograma.find((x) => x.id === id);
        if (item && confirm(`Excluir a etapa "${item.nome}"?`)) {
          cronograma = cronograma.filter((x) => x.id !== id);
          salvarCronograma();
          toast('Etapa removida do cronograma.');
        }
        return;
      }
      if (add) {
        const m = $('#formNovaEtapaModal');
        if (m) { m.removeAttribute('hidden'); m.classList.add('open'); }
        return;
      }
      if (bar && modal) {
        const id = bar.dataset.gedit;
        const item = cronograma.find((x) => x.id === id);
        if (!item) return;
        const idx = cronograma.indexOf(item);
        modal.querySelector('#geId').value = id;
        modal.querySelector('#geNome').value = item.nome;
        modal.querySelector('#geInicio').value = item.inicio || gIni(item, idx);
        modal.querySelector('#gePrazo').value = item.prazo;
        modal.querySelector('#gePrazo').max = ATE_A_QUALIFICACAO.test(id) ? QUALIFICACAO : '';
        ['#geInicio', '#gePrazo'].forEach((s) => { modal.querySelector(s).disabled = id === 'crono-6'; });
        modal.querySelector('#geCat').value = item.cat || 'geral';
        modal.querySelector('#geObs').value = item.obs || '';
        modal.removeAttribute('hidden'); modal.classList.add('open');
      }
    });

    // Modal de edição — salvar / fechar
    if (modal) {
      const fecharModal = () => { modal.classList.remove('open'); modal.setAttribute('hidden', ''); };
      modal.querySelector('.pn-modal-close').addEventListener('click', fecharModal);
      modal.querySelector('#geCancelar').addEventListener('click', fecharModal);
      modal.addEventListener('click', (ev) => { if (ev.target === modal) fecharModal(); });
      modal.querySelector('#ganttEditForm').addEventListener('submit', (ev) => {
        ev.preventDefault();
        const id = modal.querySelector('#geId').value;
        const item = cronograma.find((x) => x.id === id);
        if (!item) return;
        const newIni = modal.querySelector('#geInicio').value;
        const newPrazo = modal.querySelector('#gePrazo').value;
        if (!newIni || !newPrazo || newIni > newPrazo) { toast('O início não pode ser depois do prazo.'); return; }   // um dia só vale
        const recusa = recusaData(id, newIni, newPrazo);
        if (recusa) { toast(recusa); return; }
        item.nome = modal.querySelector('#geNome').value.trim();
        item.inicio = newIni;
        item.prazo = newPrazo;
        const catEl = modal.querySelector('#geCat');
        if (item.cat !== catEl.value) {   // sem trocar a categoria, a etiqueta da etapa ("Qualificação") fica
          item.cat = catEl.value;
          item.catNome = catEl.selectedOptions[0]?.textContent || item.cat;
        }
        item.obs = modal.querySelector('#geObs').value.trim();
        fecharModal();
        salvarCronograma();
        toast('Etapa atualizada.');
      });
    }

    // Arrastar barra para mover datas (mouse e toque usam as mesmas três funções)
    let drag = null;
    const pegarBarra = (bar, x) => {
      const item = cronograma.find((e) => e.id === bar.dataset.gedit);
      if (!item || item.id === 'crono-6') return;   // a data da qualificação é fixa
      const ini = item.inicio || gIni(item, cronograma.indexOf(item));
      const tlcol = bar.closest('.gantt-tlcol');
      drag = { bar, item, origIni: ini, origPrazo: item.prazo, startX: x, tlW: tlcol.getBoundingClientRect().width };
      bar.classList.add('dragging');
    };
    const moverBarra = (x) => {
      const delta = ((x - drag.startX) / drag.tlW) * gTotalMs;
      const durMs = gMs(drag.origPrazo) - gMs(drag.origIni);
      const newIniMs = gMs(drag.origIni) + delta;
      drag.bar.style.left = ((newIniMs - gCS.getTime()) / gTotalMs * 100).toFixed(2) + '%';
      drag.previewIni = diaLocal(new Date(newIniMs));
      drag.previewPrazo = diaLocal(new Date(newIniMs + durMs));
    };
    const soltarBarra = () => {
      const { bar, item, origIni, previewIni, previewPrazo } = drag;
      drag = null;
      bar.classList.remove('dragging');
      const recusa = previewIni ? recusaData(item.id, previewIni, previewPrazo) : '';
      if (recusa) { toast(recusa); renderGantt(); return; }
      if (previewIni && previewIni !== origIni) {
        item.inicio = previewIni;
        item.prazo = previewPrazo;
        salvarCronograma();
        toast('Etapa movida.');
      }
    };
    el.addEventListener('mousedown', (ev) => {
      const bar = ev.target.closest('[data-gedit]');
      if (!bar || !gCS || ev.button !== 0) return;
      ev.preventDefault();
      pegarBarra(bar, ev.clientX);
    });
    document.addEventListener('mousemove', (ev) => { if (drag && gCS) moverBarra(ev.clientX); });
    document.addEventListener('mouseup', () => { if (drag) soltarBarra(); });

    // No celular o dedo que passa pela barra quase sempre está rolando a tela. Só segurar a barra
    // por um instante a solta para arrastar; antes disso, rolar é rolar e as datas não mudam.
    const ESPERA_TOQUE = 400, FOLGA_TOQUE = 8;
    let espera = null, toque = null;
    const largarEspera = () => { clearTimeout(espera); espera = null; toque = null; };
    el.addEventListener('touchstart', (ev) => {
      largarEspera();
      const bar = ev.target.closest('[data-gedit]');
      if (!bar || !gCS || ev.touches.length !== 1) return;
      const t = ev.touches[0];
      toque = { x: t.clientX, y: t.clientY };
      espera = setTimeout(() => {
        espera = null;
        pegarBarra(bar, toque.x);
        if (drag && navigator.vibrate) navigator.vibrate(15);
      }, ESPERA_TOQUE);
    }, { passive: true });
    el.addEventListener('touchmove', (ev) => {
      const t = ev.touches[0];
      if (drag && gCS) { ev.preventDefault(); moverBarra(t.clientX); return; }
      if (toque && Math.hypot(t.clientX - toque.x, t.clientY - toque.y) > FOLGA_TOQUE) largarEspera();
    }, { passive: false });
    el.addEventListener('touchend', (ev) => {
      largarEspera();
      if (!drag) return;                       // toque curto: segue para o clique, que abre a edição
      ev.preventDefault();
      soltarBarra();
    });
    el.addEventListener('touchcancel', () => {
      largarEspera();
      if (drag) { drag = null; renderGantt(); }   // o sistema interrompeu o gesto: nada muda
    });
    // Segurar a barra não pode abrir o menu do navegador no meio do gesto.
    el.addEventListener('contextmenu', (ev) => { if (drag || espera) ev.preventDefault(); });
  }

  // -------------------------------------------------------- cronograma
  function salvarCronograma() {
    fixarQualificacao(cronograma);
    carimbarMudancas();
    gravar(CRONOGRAMA_KEY, cronograma);
    renderCronograma();
    renderGantt();
    sincronizarTutor();
  }

  function renderCronograma() {
    const listEl = $('#pnCronogramaList');
    if (!listEl) return;

    const total = cronograma.length;
    const concluidos = cronograma.filter(e => e.concluido).length;
    const pct = total ? Math.round((concluidos / total) * 100) : 0;

    const txtEl = $('#cronoStatusTexto');
    if (txtEl) txtEl.textContent = `${concluidos} de ${total} etapas concluídas (${pct}%)`;

    const barEl = $('#cronoProgBar');
    if (barEl) barEl.style.width = `${pct}%`;

    let itens = cronograma;
    if (filtroCronoAtual === 'pendentes') itens = cronograma.filter(e => !e.concluido);
    else if (filtroCronoAtual === 'concluidos') itens = cronograma.filter(e => e.concluido);

    if (itens.length === 0) {
      listEl.innerHTML = `<div class="pn-empty" style="padding:24px 12px;"><p class="pn-muted">Nenhuma etapa encontrada neste filtro.</p></div>`;
      return;
    }

    const agora = hoje();
    listEl.innerHTML = itens.map(e => {
      const dPrazo = parseData(e.prazo);
      const atrasado = !e.concluido && dPrazo < agora;
      const statusClasse = e.concluido ? 'concluido' : (atrasado ? 'atrasado' : 'pendente');

      let badgePrazo = '';
      if (e.concluido) {
        badgePrazo = `<span class="crono-prazo-badge" title="Data de conclusão">✓ Concluído${e.dataConclusao ? ' em ' + dataBR(e.dataConclusao) : ''}</span>`;
      } else if (atrasado) {
        badgePrazo = `<span class="crono-prazo-badge" style="color:#ef4444; border-color:rgba(239,68,68,0.3); background:rgba(239,68,68,0.1);">Atrasado (${dataBR(e.prazo)})</span>`;
      } else {
        const dias = Math.ceil((dPrazo - agora) / (1000 * 60 * 60 * 24));
        badgePrazo = `<span class="crono-prazo-badge">${e.id === 'crono-6' ? 'Data fixa' : 'Prazo'}: ${dataBR(e.prazo)} (${dias}d)</span>`;
      }

      return `
        <div class="crono-item ${statusClasse}" data-id="${esc(e.id)}">
          <div class="crono-left">
            <button type="button" class="crono-check-btn" data-action="toggle" title="${e.concluido ? 'Marcar como pendente' : 'Marcar como concluído'}" aria-label="${e.concluido ? 'Concluído' : 'Pendente'}">
              ${e.concluido ? '<svg viewBox="0 0 24 24" width="16" height="16" fill="currentColor"><path d="M9 16.17L4.83 12l-1.42 1.41L9 19 21 7l-1.41-1.41z"/></svg>' : ''}
            </button>
            <div class="crono-info">
              <div class="crono-title">
                <span class="text">${esc(e.nome)}</span>
                <span class="crono-cat-tag">${esc(e.catNome || e.cat)}</span>
              </div>
              ${e.obs ? `<div class="crono-desc">${esc(e.obs)}</div>` : ''}
            </div>
          </div>
          <div class="crono-right">
            ${badgePrazo}
            ${e.id === 'crono-6' ? '' : '<button type="button" class="crono-del-btn" data-action="del" title="Excluir etapa" aria-label="Excluir">🗑</button>'}
          </div>
        </div>
      `;
    }).join('');
  }

  function initCronograma() {
    renderCronograma();

    const listEl = $('#pnCronogramaList');
    if (listEl) {
      listEl.addEventListener('click', (e) => {
        const btn = e.target.closest('button');
        if (!btn) return;
        const itemEl = btn.closest('.crono-item');
        if (!itemEl) return;
        const id = itemEl.dataset.id;
        const item = cronograma.find(x => x.id === id);
        if (!item) return;

        if (btn.dataset.action === 'toggle') {
          item.concluido = !item.concluido;
          item.dataConclusao = item.concluido ? diaLocal() : null;
          salvarCronograma();
          toast(item.concluido ? `Etapa "${item.nome}" marcada como CONCLUÍDA!` : `Etapa "${item.nome}" marcada como pendente.`);
        } else if (btn.dataset.action === 'del') {
          if (confirm(`Deseja excluir a etapa "${item.nome}" do cronograma?`)) {
            cronograma = cronograma.filter(x => x.id !== id);
            salvarCronograma();
            toast('Etapa removida.');
          }
        }
      });
    }

    // Filtros
    $$('#cronoFiltros .pn-seg-btn').forEach(btn => {
      btn.addEventListener('click', () => {
        $$('#cronoFiltros .pn-seg-btn').forEach(b => b.classList.remove('active'));
        btn.classList.add('active');
        filtroCronoAtual = btn.dataset.filtro;
        renderCronograma();
      });
    });

    // Reset para padrão
    const btnReset = $('#btnResetCrono');
    if (btnReset) {
      btnReset.addEventListener('click', () => {
        if (confirm('Deseja restaurar as etapas padrão do cronograma do doutorado?')) {
          cronograma = JSON.parse(JSON.stringify(CRONOGRAMA_PADRAO));
          salvarCronograma();
          toast('Cronograma restaurado com as etapas padrão.');
        }
      });
    }

    // Modal Nova Etapa
    const modal = $('#formNovaEtapaModal');
    const btnNova = $('#btnNovaEtapa');
    const fechar = $('#fecharNovaEtapa');
    const cancelar = $('#cancelarNovaEtapa');
    const form = $('#formNovaEtapa');

    const abreModal = () => { if (modal) { modal.removeAttribute('hidden'); modal.classList.add('open'); } };
    const fechaModal = () => { if (modal) { modal.classList.remove('open'); modal.setAttribute('hidden', ''); } };

    if (btnNova) btnNova.addEventListener('click', abreModal);
    if (fechar) fechar.addEventListener('click', fechaModal);
    if (cancelar) cancelar.addEventListener('click', fechaModal);

    if (form) {
      form.addEventListener('submit', (ev) => {
        ev.preventDefault();
        const nome = $('#novaEtapaNome').value.trim();
        const prazo = $('#novaEtapaPrazo').value;
        const catSelect = $('#novaEtapaCat');
        const cat = catSelect ? catSelect.value : 'geral';
        const catNome = catSelect && catSelect.selectedOptions[0] ? catSelect.selectedOptions[0].textContent : cat;
        const obs = $('#novaEtapaObs').value.trim();

        if (!nome || !prazo) return;

        const nova = {
          id: 'crono-' + Date.now(),
          nome,
          cat,
          catNome,
          prazo,
          obs,
          concluido: false,
          dataConclusao: null
        };

        cronograma.push(nova);
        salvarCronograma();
        fechaModal();
        form.reset();
        toast('Nova etapa adicionada ao cronograma!');
      });
    }
  }

  // -------------------------------------------------------------- toast
  function toast(msg, ms = 2600) {
    let t = $('#pnToast');
    if (!t) { t = Object.assign(document.createElement('div'), { id: 'pnToast', className: 'pn-toast' }); t.setAttribute('role', 'status'); document.body.appendChild(t); }
    t.textContent = msg; t.classList.add('show'); clearTimeout(t._h); t._h = setTimeout(() => t.classList.remove('show'), ms);
  }
  // Navegador cheio ou em modo privado: o que foi digitado some ao fechar a página, e o Romulo precisa saber.
  function naoGravou() {
    toast('⚠ Não gravei: o navegador recusou (sem espaço ou em modo privado). Isto se perde ao fechar a página.', 9000);
  }

  function renderIotCusto() {
    const el = $('#pnIotChart'); if (!el) return;
    const itens = [['ESP32-S3-CAM', 120], ['INMP441', 57.8], ['DS3231 (opcional)', 47.98], ['AHT10', 23.8], ['Célula 5 kg', 22.9], ['Célula 20 kg', 21.9], ['HX711', 11.8]];
    el.innerHTML = '<p class="pn-muted" style="margin-bottom:8px">Participação de cada componente no custo total (R$ 306,18)</p><div class="pn-hbars">' +
      itens.map(([n, v]) => `<div class="pn-hbar"><span>${n}</span><div><i style="width:${(v / 120) * 100}%;background:var(--pink-primary)"></i></div><b>${fmt((v / 306.18) * 100, 0)}%</b></div>`).join('') + '</div>';
  }

  // ------------------------------------------------------------- PDFs
  // Os PDFs NÃO são publicados no site: ficam só no cofre, no PC do Romulo.
  // Abrem pelo Painel de Estudo local (servidor.py, rota /pdf), que lê do cofre.
  // Sem o painel ligado, o leitor oferece o DOI ou a busca do artigo.
  const PAINEL_LOCAL = (() => {
    try {
      const q = new URLSearchParams(location.search).get('painel_local') || '';
      if (/^http:\/\/(127\.0\.0\.1|localhost):\d{2,5}$/.test(q)) return q;
    } catch (e) { /* ignora */ }
    return 'http://127.0.0.1:8765';
  })();
  function cofreUrl(caminho) {
    if (!caminho) return '';
    const rel = caminho.replace(/\\/g, '/').replace(/^PDF\//, '');
    return `${PAINEL_LOCAL}/pdf?id=${encodeURIComponent('acervo:' + rel)}`;
  }
  async function painelLocalLigado() {
    try {
      const r = await fetch(`${PAINEL_LOCAL}/api/ping`, { signal: AbortSignal.timeout(1500) });
      return r.ok;
    } catch (e) { return false; }
  }
  window.PAINEL_LOCAL_URL = PAINEL_LOCAL;
  window.cofreUrl = cofreUrl;
  window.painelLocalLigado = painelLocalLigado;
  window.pandoraToast = toast;
  window.pandoraNaoGravou = naoGravou;
  // Sem o painel do computador, o artigo abre do Drive privado dele, nunca de DOI ou busca na internet.
  function originalDrive(caminho) {
    const alvo = String(caminho || '').replace(/\\/g, '/');
    const itens = (window.DADOS_TRADUCOES && window.DADOS_TRADUCOES.itens) || [];
    const t = itens.find((i) => `${i.pasta}/${i.nome}.pdf` === alvo);
    const id = String((t && t.original) || ((window.DADOS_ORIGINAIS && window.DADOS_ORIGINAIS.itens) || {})[alvo] || '');
    return /^[A-Za-z0-9_-]{20,}$/.test(id) ? id : '';
  }
  function linkPublico(caminho) {
    const id = originalDrive(caminho);
    if (id) return { url: `https://drive.google.com/file/d/${id}/view`, rotulo: 'Abrir no meu Drive ↗' };
    const arquivo = String(caminho || '').replace(/\\/g, '/').split('/').pop();
    return { url: 'https://drive.google.com/drive/search?q=' + encodeURIComponent(arquivo), rotulo: 'Procurar no meu Drive ↗' };
  }
  window.linkPublicoDoPdf = linkPublico;   // usado pelo guia de leitura e pelo Ajudante com o painel desligado

  // Artigo em inglês com tradução no Drive privado (dados_traducoes.js): abre a tradução.
  // Só os artigos em inglês têm entrada lá; os demais continuam abrindo o PDF original.
  const ID_DRIVE = /^[A-Za-z0-9_-]{20,}$/;
  function traducaoDrive(caminho) {
    const alvo = String(caminho || '').replace(/\\/g, '/');
    const itens = (window.DADOS_TRADUCOES && window.DADOS_TRADUCOES.itens) || [];
    const t = itens.find((i) => `${i.pasta}/${i.nome}.pdf` === alvo);
    return t && ID_DRIVE.test(String(t.traducao || '')) ? t.traducao : '';
  }
  window.traducaoDoPdf = traducaoDrive;   // usado pelo botão do Acervo (app.js)

  // Com o painel do computador ligado, a tradução abre da pasta do projeto (PDF/Traduções);
  // sem ele, ou sem o arquivo lá, vem do Drive (pedido do Romulo em 29/12/2026).
  async function traducaoNoProjeto(caminho) {
    const nome = String(caminho || '').replace(/\\/g, '/').split('/').pop().replace(/\.pdf$/i, '');
    const url = cofreUrl(`PDF/Traduções/${nome} — tradução.pdf`);
    try {
      const r = await fetch(url, { method: 'HEAD', signal: AbortSignal.timeout(2500), targetAddressSpace: 'loopback' });
      return r.ok ? url : '';
    } catch (e) { return ''; }
  }
  window.traducaoNoProjeto = traducaoNoProjeto;   // usado pelo guia de leitura (ajudante_tutor.js)

  // Tradução feita neste computador: o painel local mostra o original e o português lado a lado. Vazio se não houver.
  async function traducaoLadoALado(urlDoPdf) {
    const id = encodeURIComponent(new URL(urlDoPdf).searchParams.get('id'));
    try {
      const r = await fetch(`${PAINEL_LOCAL}/api/traducao/existe?id=${id}`, { signal: AbortSignal.timeout(2500) });
      return (await r.json()).existe ? `${PAINEL_LOCAL}/traducao?id=${id}` : '';
    } catch (e) { return ''; }
  }

  const PDFS = window.DADOS_PDFS || [];
  let pdfPasta = 'Todas', pdfTexto = '';
  function renderPdfs() {
    const pastas = ['Todas', ...new Set(PDFS.map((d) => d.pasta))];
    $('#pdfFiltros').innerHTML = pastas.map((c) => `<button class="filter-pill ${c === pdfPasta ? 'active' : ''}" data-pasta="${esc(c)}" type="button">${esc(c.replace(/^PDF\//, ''))}</button>`).join('');
    const t = pdfTexto.toLowerCase();
    const lista = PDFS.filter((d) => (pdfPasta === 'Todas' || d.pasta === pdfPasta) && (d.nome + ' ' + d.pasta).toLowerCase().includes(t));
    const grupos = {};
    lista.forEach((d) => (grupos[d.pasta] = grupos[d.pasta] || []).push(d));
    $('#pdfLista').innerHTML = Object.entries(grupos).map(([g, itens]) => `
      <div class="content-card"><h3 class="card-title">${esc(g)} <small class="pn-muted">(${itens.length})</small></h3>
      <div class="pn-pdfs">${itens.map((d) => `<div class="pn-pdf"><span class="pn-pdf-ico">PDF</span><div><strong>${esc(d.nome)}</strong><small>${fmt(d.kb / 1024)} MB</small></div>
        <div class="pn-actions"><button class="pn-btn pn-btn-sm" data-pdf="${esc(d.arquivo)}" data-nome="${esc(d.nome)}" type="button">${traducaoDrive(d.arquivo) ? 'Ler tradução' : 'Ler (painel local)'}</button></div></div>`).join('')}</div></div>`).join('') || '<p class="pn-muted">Nenhum PDF encontrado.</p>';
    $('#pdfContagem').textContent = `${lista.length} de ${PDFS.length} PDFs`;
    if ($('#pdfBadge')) $('#pdfBadge').textContent = PDFS.length;
  }
  function initPdfs() {
    if (!$('#pdfLista')) return;
    $('#pdfFiltros').addEventListener('click', (e) => { const b = e.target.closest('[data-pasta]'); if (b) { pdfPasta = b.dataset.pasta; renderPdfs(); } });
    $('#pdfBusca').addEventListener('input', (e) => { pdfTexto = e.target.value; renderPdfs(); });
    document.addEventListener('click', async (e) => {
      const b = e.target.closest('[data-pdf]'); if (!b) return;
      const { pdf, nome } = b.dataset;
      const idTrad = b.dataset.versao === 'original' ? '' : traducaoDrive(pdf);
      const orig = $('#pdfOriginal');
      if (orig) { orig.hidden = !idTrad; orig.dataset.pdf = pdf; orig.dataset.nome = nome; }
      if ($('#pdfAvisoTrad')) $('#pdfAvisoTrad').hidden = !idTrad;
      if ($('#pdfTravei')) $('#pdfTravei').dataset.arquivo = pdf;      // o artigo desta janela pode não ser a leitura atual
      if (idTrad) {
        $('#pdfTitulo').textContent = `${nome} · tradução`;
        const local = await traducaoNoProjeto(pdf);
        $('#pdfNovaAba').href = local || `https://drive.google.com/file/d/${idTrad}/view`;
        $('#pdfFrame').removeAttribute('srcdoc');
        $('#pdfFrame').src = local || `https://drive.google.com/file/d/${idTrad}/preview`;
        if ($('#pdfTraducao')) $('#pdfTraducao').hidden = true;
        abrirModal('modalPdf');
        return;
      }
      if (!(await painelLocalLigado())) {
        const pub = linkPublico(pdf);
        toast('Painel de Estudo desligado: abrindo o PDF pelo seu Drive.');
        window.open(pub.url, '_blank', 'noopener');
        return;
      }
      const url = cofreUrl(pdf);
      const ladoALado = await traducaoLadoALado(url);
      const mostra = b.dataset.versao === 'original' ? '' : ladoALado;      // o português primeiro; o PDF fica a um clique
      $('#pdfTitulo').textContent = mostra ? `${nome} · original e tradução` : nome;
      $('#pdfNovaAba').href = mostra || url;
      $('#pdfFrame').removeAttribute('srcdoc');
      $('#pdfFrame').src = mostra || url;
      if (orig) orig.hidden = !mostra;
      if ($('#pdfAvisoTrad')) $('#pdfAvisoTrad').hidden = !mostra;
      const trad = $('#pdfTraducao');
      if (trad) { trad.href = ladoALado; trad.hidden = !ladoALado || Boolean(mostra); }
      abrirModal('modalPdf');
    });
    renderPdfs();
  }

  // --------------------------------------------------------- Pomodoro
  function initPomodoro() {
    const el = $('#pomoTempo'); if (!el) return;
    let resta = 25 * 60, timer = null, modo = 'foco';
    const hojeK = () => 'pandora.pomo.' + diaLocal();      // a página pode ficar aberta de um dia para o outro
    const pinta = () => {
      el.textContent = String(Math.floor(resta / 60)).padStart(2, '0') + ':' + String(resta % 60).padStart(2, '0');
      $('#pomoCiclos').textContent = +ler(hojeK(), 0) + ' bloco(s) de foco hoje';
    };
    const para = () => { clearInterval(timer); timer = null; $('#pomoIniciar').textContent = 'Continuar'; };
    const tick = () => {
      if (--resta > 0) return pinta();
      para();
      if (modo === 'foco') { gravar(hojeK(), +ler(hojeK(), 0) + 1); toast('Tempo de foco encerrado. O bloco fecha quando você escrever, no modo Escrever.'); }
      else toast('Pausa encerrada. Hora de voltar.');
      modo = 'foco'; resta = 25 * 60; $('#pomoIniciar').textContent = 'Iniciar'; pinta();
    };
    $('#pomoIniciar').addEventListener('click', () => { if (timer) return para(); timer = setInterval(tick, 1000); $('#pomoIniciar').textContent = 'Pausar'; });
    $('#pomoPausa').addEventListener('click', () => { para(); modo = 'pausa'; resta = 5 * 60; $('#pomoIniciar').textContent = 'Iniciar pausa'; pinta(); });
    $('#pomoZerar').addEventListener('click', () => { para(); modo = 'foco'; resta = 25 * 60; $('#pomoIniciar').textContent = 'Iniciar'; pinta(); });
    pinta();
  }

  // ------------------------------------------------------------- Tutor
  // O Tutor (Painel IA, neste computador) também guarda datas e tempo de foco, para o celular e o
  // notebook mostrarem o mesmo dia. Com ele desligado, o site segue sozinho, como antes.
  const TUTOR = 'http://127.0.0.1:8000';
  const APARELHO_KEY = 'pandora.aparelho';
  const EXCLUIDAS_KEY = 'pandora.cronograma.excluidas';   // { id: quando }: apagar também precisa chegar lá
  const CAMPOS_DA_ETAPA = ['nome', 'inicio', 'prazo', 'obs', 'concluido'];
  const doTutor = { foco: {}, ativo: null, ligado: false };
  let filaDoTutor = Promise.resolve();

  const etapaMudou = (a, b) => CAMPOS_DA_ETAPA.some((c) => String(a[c] ?? '') !== String(b[c] ?? ''));

  // Cada etapa mudada guarda a hora da mudança: entre o site e o Tutor vale a mais nova.
  function carimbarMudancas() {
    const antes = new Map(lerArray(CRONOGRAMA_KEY, CRONOGRAMA_PADRAO).map((e) => [e.id, e]));
    const apagadas = lerObjeto(EXCLUIDAS_KEY);
    cronograma.forEach((e) => {
      const a = antes.get(e.id);
      if (!a || etapaMudou(a, e)) e.em = Math.max(Date.now(), ((a && a.em) || 0) + 1);
      antes.delete(e.id);
      delete apagadas[e.id];
    });
    antes.forEach((a, id) => { apagadas[id] = Math.max(Date.now(), (a.em || 0) + 1); });
    gravar(EXCLUIDAS_KEY, apagadas);
  }

  // O que já estava mudado neste navegador antes desta ligação vai como a mudança mais antiga possível
  // (logo depois da última decisão de plano), para não passar por cima de nada feito no Tutor.
  function carimbarAntigas() {
    const plano = Math.max(...CRONOGRAMA_AJUSTES.map(([chave]) =>
      parseData(chave.slice(-8).replace(/(\d{4})(\d\d)(\d\d)/, '$1-$2-$3')).getTime())) + 1;
    const apagadas = lerObjeto(EXCLUIDAS_KEY);
    let alguma = false;
    cronograma.forEach((e) => {
      const p = CRONOGRAMA_PADRAO.find((x) => x.id === e.id);
      if (!e.em && (!p || etapaMudou({ ...p, obs: e.obs }, e))) { e.em = plano; alguma = true; }
    });
    CRONOGRAMA_PADRAO.forEach((p) => {
      if (!apagadas[p.id] && !cronograma.some((e) => e.id === p.id)) { apagadas[p.id] = plano; alguma = true; }
    });
    if (!alguma) return;
    gravar(EXCLUIDAS_KEY, apagadas);
    gravar(CRONOGRAMA_KEY, cronograma);
  }

  // Traz para cá o que mudou no Tutor (pelo celular, por exemplo).
  function juntarDoTutor(edicoes) {
    const apagadas = lerObjeto(EXCLUIDAS_KEY);
    let alguma = false;
    edicoes.forEach(({ do_plano, ...vinda }) => {
      const i = cronograma.findIndex((e) => e.id === vinda.id), aqui = cronograma[i];
      if (vinda.em <= ((aqui ? aqui.em : apagadas[vinda.id]) || 0)) return;
      if (vinda.excluida) {
        if (!aqui) return;
        cronograma.splice(i, 1);
        apagadas[vinda.id] = vinda.em;
      } else {
        if (aqui) cronograma[i] = { ...aqui, ...vinda };
        else cronograma.push(vinda);
        delete apagadas[vinda.id];
      }
      alguma = true;
    });
    if (!alguma) return;
    fixarQualificacao(cronograma);
    gravar(EXCLUIDAS_KEY, apagadas);
    gravar(CRONOGRAMA_KEY, cronograma);
    renderCronograma();
    renderGantt();
  }

  function esteNavegador() {
    let id = ler(APARELHO_KEY, '');
    if (!id) { id = 'site-' + Math.random().toString(36).slice(2, 10); gravar(APARELHO_KEY, id); }
    return id;
  }

  async function pedirTutor(caminho, corpo) {
    const r = await fetch(TUTOR + caminho, {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(corpo), signal: AbortSignal.timeout(4000),
    });
    if (!r.ok) throw new Error(`o Tutor respondeu com erro ${r.status}`);
    return r.json();
  }

  // Um pedido de cada vez: o que mudar no meio vai no seguinte.
  function sincronizarTutor() {
    filaDoTutor = filaDoTutor.then(trocarComTutor).catch((e) => console.warn('[Painel] Tutor:', e.message));
    return filaDoTutor;
  }

  async function trocarComTutor() {
    const local = lerObjeto(FOCO_ATIVO_KEY);
    let r;
    try {
      r = await pedirTutor('/tutor/sincronizar', {
        aparelho: esteNavegador(), foco: lerObjeto(FOCO_KEY),
        edicoes: [...cronograma.filter((e) => e.em),
          ...Object.entries(lerObjeto(EXCLUIDAS_KEY)).map(([id, em]) => ({ id, em, excluida: true }))],
        ativo: local.inicio ? { tipo: local.tipo, inicio: local.inicio } : null,
      });
    } catch (e) { doTutor.ligado = false; return; }          // Tutor desligado: nada muda aqui
    doTutor.ligado = true;
    doTutor.foco = r.foco;
    doTutor.ativo = r.ativo && { tipo: r.ativo.tipo, dia: r.ativo.dia, duracao: r.ativo.duracao,
      inicio: Date.now() - r.ativo.feitos * 1000, noTutor: true };
    const aqui = lerObjeto(FOCO_ATIVO_KEY);
    if (doTutor.ativo && aqui.inicio) {
      // Um cronômetro só. Se o do Tutor não é este mesmo, o daqui conta até o outro começar.
      if (r.assumiu) localStorage.removeItem(FOCO_ATIVO_KEY);
      else encerrarFoco({ ...aqui, duracao: Math.min(aqui.duracao, Math.max(0, (doTutor.ativo.inicio - aqui.inicio) / 1000)) }, false);
    }
    juntarDoTutor(r.edicoes);
    renderHoje();
  }

  async function pararNoTutor() {
    try {
      const r = await pedirTutor('/tutor/foco/parar', {});
      doTutor.ativo = null;
      if (r.aviso) toast(r.aviso);
    } catch (e) { return toast('O Tutor não respondeu; o bloco continua contando. Confira se o Painel IA está ligado.', 9000); }
    await sincronizarTutor();
    renderHoje();
  }

  // ------------------------------------------------------------- Hoje
  // Rotina combinada com o Romulo, igual à do Google Agenda: blocos de seg a sáb
  // de 21/12/2026 até 28/05/2027, a sexta antes da qualificação; gatos todos os dias.
  const ROTINA_INICIO = '2026-12-21', ROTINA_FIM = '2027-05-28';
  const ROTINA_DIA = [
    ['06:00', '07:30', 'gatos', 'Gatos'],
    ['08:00', '09:30', 'escrita', 'Escrita 1'],
    ['09:45', '11:15', 'escrita', 'Escrita 2'],
    ['11:30', '12:30', 'leitura', 'Leitura 1'],
    ['13:30', '15:00', 'escrita', 'Escrita 3'],
    ['15:15', '16:45', 'escrita', 'Escrita 4'],
    ['17:00', '18:00', 'leitura', 'Leitura 2'],
    ['19:00', '20:00', 'gatos', 'Gatos'],
    ['20:45', '21:45', 'leitura', 'Leitura 3: preparar a escrita de amanhã'],
  ];
  const META_FOCO = { escrita: 6 * 3600, leitura: 3 * 3600 };
  const DURACAO_FOCO = { escrita: 90 * 60, leitura: 60 * 60 };
  const NOME_FOCO = { escrita: 'Escrita', leitura: 'Leitura' };
  const FOCO_KEY = 'pandora.foco.v1';          // { 'AAAA-MM-DD': { escrita: s, leitura: s } }
  const FOCO_ATIVO_KEY = 'pandora.foco.ativo'; // { tipo, dia, inicio (ms), duracao (s) }
  const hojeEstado = { tipo: null, palavras: undefined };
  let hojeRelogio = null;

  const minDoDia = (hhmm) => { const [h, m] = hhmm.split(':').map(Number); return h * 60 + m; };
  const durTexto = (s) => {
    const m = Math.floor(s / 60);
    if (m < 60) return `${m} min`;
    return `${Math.floor(m / 60)} h` + (m % 60 ? ` ${String(m % 60).padStart(2, '0')} min` : '');
  };
  const relogio = (s) => {
    s = Math.max(0, Math.round(s));
    return `${Math.floor(s / 3600)}:${String(Math.floor(s / 60) % 60).padStart(2, '0')}:${String(s % 60).padStart(2, '0')}`;
  };
  const diasAte = (iso) => Math.round((parseData(iso) - hoje()) / 864e5);
  const segundaLocal = () => { const d = hoje(); d.setDate(d.getDate() - ((d.getDay() + 6) % 7)); return diaLocal(d); };

  function blocosDeHoje(agora = new Date()) {
    const dia = diaLocal(agora), min = agora.getHours() * 60 + agora.getMinutes();
    const util = agora.getDay() !== 0 && ROTINA_INICIO <= dia && dia <= ROTINA_FIM;
    return ROTINA_DIA
      .filter(([, , tipo]) => tipo === 'gatos' ? dia <= ROTINA_FIM : util)
      .map(([ini, fim, tipo, nome]) => {
        const a = minDoDia(ini), b = minDoDia(fim);
        return { ini, fim, tipo, nome, estado: b <= min ? 'feito' : a <= min ? 'agora' : 'depois' };
      });
  }

  function etapaDaVez(dia) {
    const pend = cronograma.filter((e) => !e.concluido).map((e) => ({ e, ini: e.inicio || gIni(e, cronograma.indexOf(e)) }));
    const vencidas = pend.filter((x) => x.e.prazo < dia).map((x) => x.e);
    const ativa = pend.filter((x) => x.ini <= dia && dia <= x.e.prazo).sort((a, b) => a.e.prazo.localeCompare(b.e.prazo))[0];
    const proxima = pend.filter((x) => x.ini > dia).sort((a, b) => a.ini.localeCompare(b.ini))[0];
    return { ativa: ativa && ativa.e, proxima, vencidas };
  }

  // O tempo deste navegador mais o que veio do Tutor (celular, notebook, outro navegador).
  function focoDoDia(dia = diaLocal()) {
    const t = lerObjeto(FOCO_KEY)[dia] || {}, fora = doTutor.foco[dia] || {};
    return { escrita: (+t.escrita || 0) + (+fora.escrita || 0), leitura: (+t.leitura || 0) + (+fora.leitura || 0) };
  }
  function focoAtivo() {
    if (doTutor.ativo) return doTutor.ativo;
    const a = lerObjeto(FOCO_ATIVO_KEY);
    return a.inicio && NOME_FOCO[a.tipo] && a.duracao > 0 ? a : null;
  }
  function decorrido(a) { return Math.min(a.duracao, Math.max(0, (Date.now() - a.inicio) / 1000)); }
  // Guarda no dia o tempo do bloco (no máximo a duração dele) e encerra.
  function encerrarFoco(a, aviso) {
    const seg = Math.round(decorrido(a));
    const t = lerObjeto(FOCO_KEY), d = t[a.dia] || {};
    d[a.tipo] = (+d[a.tipo] || 0) + seg;
    t[a.dia] = d;
    gravar(FOCO_KEY, t);
    try { localStorage.removeItem(FOCO_ATIVO_KEY); } catch (e) { /* modo privado */ }
    clearInterval(hojeRelogio); hojeRelogio = null;
    if (aviso) toast(`${NOME_FOCO[a.tipo]}: ${durTexto(seg)} contados.`);
  }

  function tipoSugerido(blocos) {
    if (hojeEstado.tipo) return hojeEstado.tipo;
    const b = blocos.find((x) => x.estado !== 'feito' && x.tipo !== 'gatos');
    return b ? b.tipo : 'escrita';
  }

  function barraFoco(tipo, seg) {
    const pct = Math.min(100, Math.round((seg / META_FOCO[tipo]) * 100));
    return `<div class="pn-hoje-meta">
        <span>${NOME_FOCO[tipo]}: <strong>${durTexto(seg)}</strong> de ${durTexto(META_FOCO[tipo])}</span>
        <div class="pn-bar" role="progressbar" aria-label="${NOME_FOCO[tipo]} de hoje" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${pct}"><div style="width:${pct}%"></div></div>
      </div>`;
  }

  function textoPalavras() {
    const p = hojeEstado.palavras;
    if (p === undefined) return 'Contando as palavras no painel local…';
    if (!p) return 'Palavras: ligue o painel local (Iniciar painel.bat) para contar o que está em Notas\\Tese\\Overleaf.';
    const pag = p.semana && p.semana.semana === segundaLocal() ? (+p.semana.pagQualificacao || 0) + (+p.semana.pagTese || 0) + (+p.semana.pagArtigo || 0) : 0;
    const projetos = p.projetos || [], ras = p.rascunho || {};
    const totalRas = (+ras.word || 0) + (+ras.obsidian || 0);
    const rasHtml = totalRas ? `<br>Rascunho, à parte: Word ${fmt(ras.word, 0)} · Obsidian ${fmt(ras.obsidian, 0)} palavras.` : '';
    if (!projetos.length) return `Overleaf: guarde o ZIP do projeto (Menu → Source) em Notas\\Tese\\Overleaf para contar as palavras.${rasHtml}`;
    const lista = projetos.map((x) => {
      const dias = -diasAte(x.copia);
      const velha = dias > 7 ? ` <strong>Há ${dias} dias sem cópia nova.</strong>` : '';
      return `<br>${esc(x.nome)}: ${fmt(x.palavras, 0)} palavras, cópia de ${dataBR(x.copia)}.${velha}${x.aviso ? ` <strong>Atenção: ${esc(x.aviso)}.</strong>` : ''}`;
    }).join('');
    return `Overleaf: <strong>${fmt(p.palavras, 0)}</strong> palavras · nesta semana: <strong>${fmt(pag)}</strong> página(s) (cerca de ${fmt(pag * p.ppp, 0)} palavras).${lista}${rasHtml}`;
  }

  function renderHoje() {
    const el = $('#pnHoje'); if (!el) return;
    const agora = new Date(), dia = diaLocal(agora);
    const blocos = blocosDeHoje(agora);
    const qualif = QUALIFICACAO;
    const faltam = diasAte(qualif);
    const { ativa, proxima, vencidas } = etapaDaVez(dia);
    const foco = focoDoDia(dia), ativo = focoAtivo();
    if (ativo && dia === ativo.dia) foco[ativo.tipo] += decorrido(ativo);
    const tipo = ativo ? ativo.tipo : tipoSugerido(blocos);
    const agoraB = blocos.find((b) => b.estado === 'agora'), depois = blocos.find((b) => b.estado === 'depois');
    const dataLonga = agora.toLocaleDateString('pt-BR', { weekday: 'long', day: '2-digit', month: '2-digit' });

    let etapaHtml;
    if (ativa) {
      const d = diasAte(ativa.prazo);
      etapaHtml = `<p class="pn-hoje-etapa"><strong>${esc(ativa.nome)}</strong></p>
        ${ativa.obs ? `<p class="pn-muted">${esc(ativa.obs)}</p>` : ''}
        <p>Termina em ${dataBR(ativa.prazo)} (${d === 0 ? 'hoje' : d === 1 ? 'falta 1 dia' : `faltam ${d} dias`}).</p>`;
    } else if (proxima) {
      etapaHtml = `<p class="pn-hoje-etapa">Próxima: <strong>${esc(proxima.e.nome)}</strong></p><p class="pn-muted">Começa em ${dataBR(proxima.ini)}.</p>`;
    } else {
      etapaHtml = '<p class="pn-muted">Nenhuma etapa pendente no cronograma.</p>';
    }
    if (vencidas.length) {
      etapaHtml += `<p class="pn-hoje-alerta">${vencidas.length === 1 ? 'Uma etapa passou do prazo' : `${vencidas.length} etapas passaram do prazo`} sem ser marcada como concluída: ${vencidas.map((e) => esc(e.nome)).join('; ')}.</p>`;
    }

    const agendaTopo = (dia < ROTINA_INICIO ? `A rotina de escrita começa em ${dataBR(ROTINA_INICIO)}. ` : '')
      + (agoraB ? `Agora: <strong>${esc(agoraB.nome)}</strong>, até ${agoraB.fim}.`
        : depois ? `Próximo: <strong>${esc(depois.nome)}</strong>, às ${depois.ini}.`
        : dia > ROTINA_FIM ? 'A rotina da qualificação terminou.' : agora.getDay() === 0 ? 'Domingo livre.'
        : dia < ROTINA_INICIO ? '' : 'Blocos de hoje encerrados.');

    el.innerHTML = `
      <div class="pn-card-head">
        <h3 class="card-title" id="hojeTitulo">Hoje · ${esc(dataLonga)}</h3>
        <span class="pn-hoje-prazo">${faltam > 0 ? `Faltam <strong>${faltam}</strong> dias para a qualificação (${dataBR(qualif)})`
          : faltam === 0 ? '<strong>Hoje é o prazo da qualificação.</strong>' : `Prazo da qualificação: ${dataBR(qualif)}`}</span>
      </div>
      <div class="pn-hoje-grid">
        <div>
          <h4>Etapa da vez</h4>
          ${etapaHtml}
          <button class="pn-btn" data-goto="tab-metas" type="button">Ver o cronograma</button>
          ${doTutor.ligado ? `<a class="pn-btn" href="${TUTOR}" target="_blank" rel="noopener">Abrir o Tutor</a>` : ''}
          <h4>Foco de hoje</h4>
          ${barraFoco('escrita', foco.escrita)}
          ${barraFoco('leitura', foco.leitura)}
          <div class="pn-hoje-timer">
            <div class="pn-actions" role="group" aria-label="O que o bloco conta">
              ${['escrita', 'leitura'].map((t) => `<button class="pn-btn${t === tipo ? ' pn-btn-primary' : ''}" type="button" data-hoje-tipo="${t}" aria-pressed="${t === tipo}"${ativo ? ' disabled' : ''}>${NOME_FOCO[t]}</button>`).join('')}
            </div>
            <span class="pn-hoje-relogio" id="hojeRelogio">${relogio(ativo ? ativo.duracao - decorrido(ativo) : DURACAO_FOCO[tipo])}</span>
            <button class="pn-btn pn-btn-primary" type="button" data-hoje-acao="${ativo ? 'parar' : 'iniciar'}">${ativo ? 'Encerrar bloco' : `Iniciar bloco de ${durTexto(DURACAO_FOCO[tipo])}`}</button>
          </div>
          <p class="pn-muted pn-hoje-palavras">${textoPalavras()}</p>
        </div>
        <div>
          <h4>Agenda do dia</h4>
          <p>${agendaTopo}</p>
          ${blocos.length ? `<ol class="pn-hoje-agenda">${blocos.map((b) => `
            <li class="t-${b.tipo} ${b.estado}"${b.estado === 'agora' ? ' aria-current="time"' : ''}>
              <span class="pn-hoje-hora">${b.ini}–${b.fim}</span><span>${esc(b.nome)}</span>
              <span class="pn-hoje-tag">${b.estado === 'agora' ? 'agora' : b.estado === 'feito' ? 'passou' : ''}</span>
            </li>`).join('')}</ol>` : ''}
        </div>
      </div>`;
    if (ativo && !hojeRelogio) hojeRelogio = setInterval(tickHoje, 1000);
  }

  function tickHoje() {
    const a = focoAtivo();
    if (!a) { clearInterval(hojeRelogio); hojeRelogio = null; return renderHoje(); }
    if (decorrido(a) >= a.duracao) {
      if (a.noTutor) { doTutor.ativo = null; sincronizarTutor(); }      // o Tutor conta o bloco inteiro
      else encerrarFoco(a, false);
      toast(`Bloco de ${NOME_FOCO[a.tipo].toLowerCase()} concluído: ${durTexto(a.duracao)}. Faça uma pausa.`);
      return renderHoje();
    }
    const r = $('#hojeRelogio');
    if (r) r.textContent = relogio(a.duracao - decorrido(a));
  }

  async function carregarPalavras() {
    try {
      const r = await fetch(`${PAINEL_LOCAL}/api/progresso`, { signal: AbortSignal.timeout(2500) });
      hojeEstado.palavras = r.ok ? await r.json() : null;
    } catch (e) { hojeEstado.palavras = null; }
    const p = $('#pnHoje .pn-hoje-palavras');
    if (p) p.innerHTML = textoPalavras();
  }

  function initHoje() {
    const el = $('#pnHoje'); if (!el) return;
    const a = focoAtivo();
    if (a && decorrido(a) >= a.duracao) encerrarFoco(a, false);   // bloco que terminou com a página fechada
    el.addEventListener('click', (e) => {
      const t = e.target.closest('[data-hoje-tipo]');
      if (t) { hojeEstado.tipo = t.dataset.hojeTipo; return renderHoje(); }
      const acao = e.target.closest('[data-hoje-acao]');
      if (!acao) return;
      const ativo = focoAtivo();
      if (ativo && ativo.noTutor) return pararNoTutor();
      if (ativo) encerrarFoco(ativo, true);
      else {
        const tipo = tipoSugerido(blocosDeHoje());
        gravar(FOCO_ATIVO_KEY, { tipo, dia: diaLocal(), inicio: Date.now(), duracao: DURACAO_FOCO[tipo] });
        toast(`Bloco de ${NOME_FOCO[tipo].toLowerCase()} iniciado.`);
      }
      renderHoje();
      const b = $('#pnHoje [data-hoje-acao]'); if (b) b.focus();
      sincronizarTutor();
    });
    carimbarAntigas();
    renderHoje();
    carregarPalavras();
    sincronizarTutor();
    document.addEventListener('visibilitychange', () => { if (!document.hidden) sincronizarTutor(); });
    setInterval(() => {
      if (doTutor.ligado && !document.hidden) sincronizarTutor();
      else if (!hojeRelogio) renderHoje();
    }, 60 * 1000);
  }

  const falhasPainel = new Set();
  function executarEtapa(nome, tarefa) {
    try {
      tarefa();
    } catch (erro) {
      console.error(`[Painel] Falha em ${nome}:`, erro);
      falhasPainel.add(nome);
      const painel = $('#tab-painel');
      if (painel && !$('#pnFalhaAviso')) {
        const aviso = document.createElement('div');
        aviso.id = 'pnFalhaAviso';
        aviso.className = 'scientific-alert pn-runtime-alert';
        aviso.innerHTML = '<div><strong>O painel carregou parcialmente.</strong> Um dado salvo no navegador não pôde ser lido. As demais funções continuam disponíveis; recarregue a página e, se necessário, exporte e refaça apenas o registro afetado.</div>';
        painel.prepend(aviso);
      }
    }
  }

  function renderTudo() {
    [
      ['histórico', renderTabela],
      ['metas', renderGantt], ['cronograma', renderCronograma], ['hoje', renderHoje],
    ].forEach(([nome, tarefa]) => executarEtapa(nome, tarefa));
  }

  document.addEventListener('DOMContentLoaded', () => {
    [
      ['navegação', initRotas], ['janelas', initModais], ['IoT', renderIotCusto],
      ['PDFs', initPdfs], ['Pomodoro', initPomodoro], ['galeria', initGaleria],
      ['imagens', renderGaleria], ['registro semanal', initRegistro],
      ['configuração de metas', initMetas], ['cronograma interativo', initCronograma],
      ['gantt', initGantt], ['hoje', initHoje],
    ].forEach(([nome, tarefa]) => executarEtapa(nome, tarefa));
    renderTudo();
  });
})();
