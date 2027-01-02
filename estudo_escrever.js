/* Aba Estudo: os modos Ler e Escrever, o rascunho dele e o Tutor respondendo nesta mesma tela.
   Todo bloco de estudo fecha com escrita: a IA dá o roteiro, ele escreve, o Tutor orienta e pergunta. Nada aqui escreve texto da qualificação, da tese ou dos artigos.
   O rascunho fica neste navegador; só vai ao Tutor do computador dele quando ele clica. */
(function () {
  'use strict';
  const pane = document.getElementById('tab-agentes');
  if (!pane) return;

  // --- regras (sem tela, testadas em tests/test_estudo_modos.py) -------------------------------
  // Fluxo de eventos do Tutor: devolve os eventos completos e a sobra que ainda está chegando.
  function lerEventos(buffer) {
    const blocos = buffer.replace(/\r\n/g, '\n').split('\n\n');
    const sobra = blocos.pop();
    const eventos = [];
    for (const bloco of blocos) {
      let nome = 'message', dados = '';
      for (const linha of bloco.split('\n')) {
        if (linha.startsWith('event:')) nome = linha.slice(6).trim();
        else if (linha.startsWith('data:')) dados += linha.slice(5).trim();
      }
      if (dados) eventos.push({ nome, dados: JSON.parse(dados) });
    }
    return { eventos, sobra };
  }

  const sobre = (artigo) => {
    const quem = [artigo.autor, artigo.ano].filter(Boolean).join(', ');
    return `Estou estudando só este artigo: “${artigo.titulo}”${quem ? ` (${quem})` : ''}. `;
  };

  // O que vai ao Tutor em cada modo; null quando ainda não há o que mandar.
  function pedido(modo, artigo, anotacao, bloco) {
    if (modo === 'escrever') {
      const rascunho = bloco.texto.trim();
      if (!rascunho) return null;
      // Na primeira vez o Tutor compara com o roteiro. Depois, a sessão dele já sabe o que foi dito e o que mudou.
      return bloco.sessao ? { modo: 'revisao', rascunho, sessao_id: bloco.sessao } : { modo: 'revisao', rascunho, historico_tutor: bloco.roteiro };
    }
    if (!artigo) return null;
    return {
      modo: 'banca',
      rascunho: sobre(artigo)
        + 'Faça perguntas sobre ele, uma de cada vez, e espere a minha resposta.'
        + (anotacao.trim() ? `\n\nO que anotei, com as minhas palavras:\n${anotacao.trim()}` : ''),
    };
  }

  // Com evidências dele, o roteiro usa só elas; sem nenhuma, o Tutor procura no acervo.
  // O travessão que o cartão põe entre código e título sai, para não virar aviso de estilo sobre um texto que não é dele.
  function pedidoRoteiro(tema, pergunta, evidencias) {
    return {
      modo: 'roteiro',
      auto_evidencias: !evidencias.length,
      rascunho: `Bloco de estudo “${tema}”, que fecha com um parágrafo só. Pergunta que o parágrafo responde: ${pergunta.trim()}\n\n`
        + (evidencias.length ? `Evidências que guardei, com a página (onde está NÃO CONFIRMADO, ainda não conferi no PDF):\n\n${evidencias.join('\n\n').replaceAll(' — ', ': ')}` : 'Ainda não guardei evidência para este parágrafo.'),
    };
  }

  // O bloco só fecha com escrita. Devolve o que ainda falta; vazio quando já pode fechar.
  function faltaNoBloco(bloco) {
    if (!bloco.tema) return 'escolher o bloco de estudo, no passo 1';
    if (!bloco.roteiro) return 'o roteiro, no passo 1';
    if (!bloco.texto.trim()) return 'o seu texto, no passo 2';
    return bloco.devolutiva ? '' : 'pedir orientações ao Tutor, neste passo';
  }

  // Roteiro pronto de dados_roteiros.js, no mesmo formato do que o Tutor monta: uma ideia por frase, com a fonte e a página.
  function textoDoRoteiro(r) {
    return `${r.partes.map((p, i) => `${i + 1}. ${p.ideia.replace(/\.$/, '')} (${p.fonte}).`).join('\n')}\n\n**Cuidado:** ${r.cuidado}`;
  }
  // O roteiro pronto vale enquanto ele não escolheu outra pergunta nem pediu outro roteiro.
  function comPronto(bloco, prontos) {
    const r = !bloco.pergunta && !bloco.roteiro && prontos.find((p) => p.bloco === bloco.tema);
    return r ? { ...bloco, pergunta: r.pergunta, roteiro: textoDoRoteiro(r) } : bloco;
  }

  // O arquivo de cada parágrafo em Notas/Tese. O servidor tira estes sinais e corta o nome em 70 letras: o corte daqui preserva o número.
  function nomeDoArquivo(nomeDoBloco, n) {
    const fim = ` — parágrafo ${n}`;
    return `Rascunho — ${nomeDoBloco.replace(/[\\/:*?"<>|#^[\]]/g, '')}`.slice(0, 70 - fim.length).trim() + fim;
  }
  // A pergunta vai no cabeçalho, que a contagem de palavras pula. No corpo, só o texto dele.
  const paraArquivo = (bloco, nomeDoBloco) => `---\nbloco: ${JSON.stringify(nomeDoBloco)}\npergunta: ${JSON.stringify(bloco.pergunta)}\n---\n\n${bloco.texto.trim()}\n`;
  const doArquivo = (md) => md.replace(/^---\n[\s\S]*?\n---\n/, '').trim();

  // Mesma conta de contar_palavras (painel_local/progresso.py): senão o número daria um salto ao salvar.
  const contar = (texto) => (texto.match(/[\p{L}\p{N}]+/gu) || []).length;
  // Palavras de hoje = o rascunho de agora menos o do último dia anterior. Apagar rascunho antigo não deixa o dia negativo.
  function palavrasDeHoje(guardado, dia, total) {
    const antes = !guardado ? total : guardado.dia === dia ? guardado.antes : guardado.total;
    return { dia, total, antes: Math.min(antes, total) };
  }

  // [arquivo.pdf | p. 3] vira o link da página no PDF, com o código da fonte no lugar do nome do arquivo.
  function ligarPaginas(texto, evidencias) {
    return texto.replace(/\[([^[\]|]+)\|\s*p\.\s*(\d+)\s*\](?!\()/g, (inteiro, arquivo, pagina) => {
      const ev = evidencias.find((e) => e.url_pdf && e.arquivo === arquivo.trim() && e.pagina === Number(pagina));
      return ev ? `[${ev.codigo ? `#${ev.codigo}` : 'PDF'}, p. ${pagina} do PDF](${ev.url_pdf.replace(/\(/g, '%28').replace(/\)/g, '%29')})` : inteiro;
    });
  }

  // A placa de vídeo faz uma tarefa grande por vez (porteiro_gpu.py). `gpu` vem do /status do Tutor; devolve o aviso
  // de quem está na frente, ou vazio quando a vez já é do Tutor.
  function avisoDaFila(gpu) {
    const outra = (gpu?.tarefas || []).find((t) => t.tipo === 'grande' && t.nome !== 'pré-banca (stream)');
    return outra ? `A placa de vídeo está ocupada com outra tarefa: ${outra.nome.replace(/\s*\(.*/, '')}, desde ${outra.inicio.slice(0, 5)}. O Tutor está na fila e espera até 10 minutos.` : '';
  }

  // SOS "Li e não guardei": as perguntas da IA vão como orientação anterior, e a resposta dele é contestada.
  function contestacao(artigo, perguntas, resposta) {
    return {
      modo: 'banca',
      rascunho: sobre(artigo) + 'Li e não guardei. Conteste a minha resposta: diga o que o artigo não sustenta, '
        + 'em que página eu confiro cada ponto, e termine com uma pergunta mais difícil.',
      historico_tutor: perguntas,
      resposta_aluno: resposta,
    };
  }
  // --- fim das regras ---------------------------------------------------------------------------

  const TUTOR = 'http://127.0.0.1:8000';
  const CHAVE_MODO = 'pandora_estudo_modo';
  const CHAVE_RASCUNHO = 'pandora_escrita_rascunho_v1';
  const CHAVE_FEITOS = 'pandora_roteiros_feitos_v1';        // { id do roteiro pronto: quando o parágrafo fechou }
  const CHAVE_PALAVRAS = 'pandora_palavras_v1';
  const META_DO_DIA = 300;                                  // palavras, decisão dele em 02/01/2027
  // arquivo, versao e salvo: o parágrafo em Notas/Tese, a impressão digital dele no disco e o último texto que foi para lá.
  const BLOCO_VAZIO = { tema: '', pergunta: '', texto: '', roteiro: '', devolutiva: '', sessao: null, fechado: '', arquivo: '', versao: '', salvo: '' };
  const MAX_EVIDENCIAS = 5;
  const $ = (id) => document.getElementById(id);
  const esc = (t) => String(t ?? '').replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
  const avisar = (msg) => window.pandoraToast?.(msg);
  const ler = (chave) => { try { return localStorage.getItem(chave); } catch (e) { return null; } };
  const gravar = (chave, valor) => { try { localStorage.setItem(chave, valor); } catch (e) { window.pandoraNaoGravou?.(); } };

  let modo = ler(CHAVE_MODO) === 'escrever' ? 'escrever' : 'ler';
  const conversas = { ler: null, escrever: null };     // uma conversa por modo: { sessao, pedido, html }
  let ocupado = false;
  const ESPERE = 'O Tutor ainda está respondendo. Espere terminar.';

  // --- modos ------------------------------------------------------------------------------------
  function mudarModo(novo) {
    modo = novo;
    gravar(CHAVE_MODO, modo);
    mostrarModo();
  }
  function mostrarModo() {
    pane.dataset.modo = modo;
    pane.querySelectorAll('[data-estudo-modo]').forEach((b) => {
      const ativo = b.dataset.estudoModo === modo;
      b.classList.toggle('active', ativo);
      b.setAttribute('aria-pressed', String(ativo));
    });
    $('tutorTitulo').textContent = modo === 'ler' ? 'Extra: o Tutor me pergunta sobre o artigo' : '4. Melhorar com o Tutor e fechar o bloco';
    $('tutorPedir').textContent = modo === 'ler' ? 'Pedir perguntas' : 'Pedir orientações';
    mostrarConversa();
    if (modo === 'escrever') { carregarPlano(); contarPalavras().then(salvarTexto); }   // conta antes de gravar: é o ponto de partida do dia
  }
  pane.querySelectorAll('[data-estudo-modo]').forEach((b) => { b.onclick = () => mudarModo(b.dataset.estudoModo); });
  window.pandoraEstudoModo = (novo) => { if (novo !== modo) mudarModo(novo); };

  // Explicar com o PDF fechado e escrever com as evidências fechadas.
  const fecharAoAbrir = (abre, fecha) => pane.addEventListener('click', (e) => {
    const passo = e.target.closest('summary')?.parentElement;
    if (passo?.id === abre && !passo.open && $(fecha)) $(fecha).open = false;
  });
  fecharAoAbrir('secNotas', 'secPdf');
  fecharAoAbrir('secRascunho', 'secPergunta');

  // --- evidências: guardadas em Ler, usadas em Escrever -----------------------------------------
  let artigoDaEvidencia = null;
  function mostrarEvidencia() {
    const a = window.pandoraFoco?.artigo();
    if (!a || a.codigo === artigoDaEvidencia) return;      // não apaga o que ele está preenchendo
    artigoDaEvidencia = a.codigo;
    window.pandoraEscrita.montar($('evidenciaLeitura'), String(a.codigo), a.titulo, true);
  }
  window.pandoraEscrita.montar($('evidenciasEscrita'), '', '', true);

  // --- o bloco: pergunta, roteiro, texto dele e devolutiva ---------------------------------------
  const pergunta = $('escPergunta'), texto = $('escTexto');
  let bloco = { ...BLOCO_VAZIO };
  try { Object.assign(bloco, JSON.parse(ler(CHAVE_RASCUNHO))); } catch (e) { /* rascunho ilegível: começa vazio */ }

  function guardar(mudou) {
    Object.assign(bloco, mudou);
    gravar(CHAVE_RASCUNHO, JSON.stringify(bloco));
    mostrarSituacao();
  }
  function mostrarSituacao() {
    const falta = faltaNoBloco(emUso());
    const atual = prontoDe(emUso());
    const proximo = abertos().some((r) => r.bloco === bloco.tema && r !== atual);
    const parte = proximo ? 'parágrafo' : 'bloco';
    $('escSituacao').textContent = bloco.fechado ? `✓ Fechado em ${bloco.fechado}. ${noCofre() ? `O texto está em Notas/Tese/${bloco.arquivo}.md.` : 'O texto ainda não foi para o cofre: copie antes de começar outro.'}`
      : falta ? `Para fechar o ${parte}, falta ${falta}.`
      : `Use as orientações para melhorar o texto no passo 2. Depois, feche o ${parte}.`;
    $('escFechar').textContent = `Fechar o ${parte}`;
    $('escNovo').textContent = bloco.fechado && proximo ? 'Escrever o próximo parágrafo' : 'Começar outro bloco';
    $('escFechar').disabled = Boolean(falta || bloco.fechado);
  }
  const temas = () => window.pandoraFoco?.blocos() || [];
  const tema = () => temas().find((t) => t.id === bloco.tema);
  const PRONTOS = window.DADOS_ROTEIROS?.itens || [];
  const feitos = () => { try { return JSON.parse(ler(CHAVE_FEITOS)) || {}; } catch (e) { return {}; } };
  const abertos = () => PRONTOS.filter((r) => !feitos()[r.id]);
  const prontoDe = (b) => PRONTOS.find((r) => r.bloco === b.tema && textoDoRoteiro(r) === b.roteiro);
  const emUso = () => comPronto(bloco, abertos());
  const comecou = () => Boolean(bloco.pergunta || bloco.texto || bloco.roteiro);
  // Enquanto ele não começa a escrever, o bloco é o do roteiro pronto ainda aberto; sem nenhum, o do artigo que ele está estudando.
  function seguirArtigo() {
    if (!comecou()) {
      bloco.tema = abertos()[0]?.bloco || window.pandoraFoco?.blocoDe(window.pandoraFoco.artigo())?.id || '';
    }
    mostrarTema();
  }
  function mostrarTema() {
    const { pergunta: aPergunta, roteiro } = emUso();
    $('escBloco').value = bloco.tema;
    if (pergunta.value !== aPergunta) pergunta.value = aPergunta;
    $('escRoteiroCaixa').hidden = !roteiro;
    $('escRoteiro').innerHTML = roteiro && formatar(roteiro);
    window.pandoraEscrita.limitar($('evidenciasEscrita'), tema()?.codigos || [], bloco.tema);
    mostrarPronto();
    mostrarSituacao();
  }
  // O que ler antes de escrever, no passo 1. O clique em data-pdf é o mesmo da lista de PDFs (painel.js).
  const prontoDaqui = () => prontoDe(emUso()) || abertos().find((r) => r.bloco === bloco.tema);
  function mostrarPronto() {
    const r = prontoDaqui();
    const usando = Boolean(r) && r === prontoDe(emUso());
    const doBloco = PRONTOS.filter((p) => p.bloco === bloco.tema);
    $('escPronto').hidden = !r;
    $('escRoteiroPedir').hidden = usando;
    $('escPronto').innerHTML = r ? `<p class="pn-m0"><strong>Ler antes de escrever${doBloco.length > 1 ? ` · parágrafo ${doBloco.indexOf(r) + 1} de ${doBloco.length}` : ''}</strong></p>
      <ul class="ef-lista">${r.ler.map((a) => `<li class="ef-item"><div><strong>${esc(a.citacao)}</strong><br>${esc(a.paginas)}<br><small>${esc(a.motivo)}</small></div>
        <button type="button" class="pn-btn pn-btn-sm" data-pdf="${esc(a.arquivo)}" data-nome="${esc(a.citacao)}">Abrir</button></li>`).join('')}</ul>
      <button type="button" class="pn-btn pn-btn-primary" id="escProntoUsar">${usando ? 'Já li: escrever com o roteiro' : 'Usar o roteiro pronto deste bloco'}</button>` : '';
  }
  $('escPronto').onclick = (e) => {
    if (!e.target.closest('#escProntoUsar')) return;
    const r = prontoDaqui();
    guardar({ pergunta: r.pergunta, roteiro: textoDoRoteiro(r) });
    mostrarTema();
    $('secPergunta').open = false;
    window.pandoraTutor.abrirEscrita();
    texto.focus({ preventScroll: true });
  };
  $('escBloco').innerHTML = '<option value="">Escolha o bloco</option>' + temas().map((t) => `<option value="${esc(t.id)}">${esc(t.nome)}</option>`).join('');
  $('escBloco').onchange = (e) => {
    guardar({ tema: e.target.value });
    mostrarTema();
  };
  function mostrarBloco() {
    texto.value = bloco.texto;
    conversas.escrever = bloco.devolutiva ? { sessao: bloco.sessao, pedido: null, html: formatar(bloco.devolutiva) } : null;
    seguirArtigo();
  }
  // Ao começar a escrever, o roteiro pronto passa a ser o deste bloco.
  pergunta.oninput = () => guardar({ ...emUso(), pergunta: pergunta.value });
  texto.oninput = () => { guardar({ ...emUso(), texto: texto.value }); agendarSalvar(); mostrarHoje(); };
  texto.onchange = () => salvarTexto();

  // --- o texto dele no cofre: Notas/Tese, pela rota de seções do painel do computador -------------
  // O navegador guarda cada letra. O cofre recebe quando ele para de digitar, sai do campo ou troca de aba.
  // Cada gravação faz o painel do computador rodar todos os testes e publicar: no máximo uma a cada 10 minutos, e ao fechar o parágrafo.
  const ESPERA_SALVAR = 30000, INTERVALO_SALVAR = 600000;
  let ultimaGravacao = 0;
  const noCofre = () => Boolean(bloco.arquivo) && bloco.salvo === bloco.texto.trim();
  const mostrarSalvo = (msg) => { $('escSalvo').textContent = msg; };
  let relogio = null, filaDeSalvar = Promise.resolve();
  function agendarSalvar() {
    clearTimeout(relogio);
    relogio = setTimeout(salvarTexto, ESPERA_SALVAR);
    mostrarSalvo('Salvo neste navegador. Vai para o cofre em até 10 minutos, ou ao fechar o parágrafo.');
  }
  async function painelLocal(caminho, corpo) {
    const r = await fetch(window.PAINEL_LOCAL_URL + caminho, {
      ...(corpo && { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(corpo) }),
      signal: AbortSignal.timeout(10000), targetAddressSpace: 'loopback',
    });
    const d = await r.json();
    if (!r.ok && !d.conflito) throw new Error(d.erro || `o painel respondeu ${r.status}`);
    return d;
  }
  const lerSecao = (nome) => painelLocal(`/api/secao?nome=${encodeURIComponent(nome)}`);
  // Uma gravação por vez: a seguinte já parte da versão que a anterior deixou no disco.
  function salvarTexto(jaAgora) {
    clearTimeout(relogio);
    const falta = ultimaGravacao + INTERVALO_SALVAR - Date.now();
    if (!jaAgora && falta > 0 && !noCofre()) {
      relogio = setTimeout(salvarTexto, falta);
      return filaDeSalvar;
    }
    return (filaDeSalvar = filaDeSalvar.then(sincronizarTexto));
  }
  async function sincronizarTexto() {
    const meu = bloco;                                       // se ele começar outro parágrafo no meio, este termina sem tocar no novo
    const aqui = () => meu.texto.trim();
    const anotar = (mudou) => { Object.assign(meu, mudou); if (meu === bloco) guardar({}); };
    if (!meu.arquivo && !aqui()) return;
    try {
      if (meu.arquivo) {
        const d = await lerSecao(meu.arquivo);
        if (d.versao && d.versao !== meu.versao) {           // mudou fora daqui, no Obsidian por exemplo
          if (aqui() === meu.salvo) {
            anotar({ texto: doArquivo(d.texto), versao: d.versao, salvo: doArquivo(d.texto) });
            if (meu === bloco) texto.value = meu.texto;
          } else {                                           // os dois mudaram: o daqui vai para outro arquivo e nada se perde
            avisar(`“${meu.arquivo}” mudou fora do painel. O texto daqui vai para outro arquivo.`);
            anotar({ arquivo: '', versao: '', salvo: '' });
          }
        } else if (!d.versao) {                              // ele apagou ou mudou o nome: só volta se houver texto novo
          anotar({ versao: '' });
          if (aqui() === meu.salvo) { mostrarSalvo(`“${meu.arquivo}” não está mais em Notas/Tese. O texto continua neste navegador.`); return; }
        }
      }
      const nome = temas().find((t) => t.id === meu.tema)?.nome || 'Sem bloco';
      for (let n = 1; !meu.arquivo; n++) {
        const d = await lerSecao(nomeDoArquivo(nome, n));
        if (!d.versao) anotar({ arquivo: d.nome });
        else if (doArquivo(d.texto) === aqui()) anotar({ arquivo: d.nome, versao: d.versao, salvo: aqui() });   // já tinha ido, e a resposta se perdeu
      }
      const enviado = aqui();
      if (enviado && enviado !== meu.salvo) {                // campo vazio não apaga o que já está no cofre
        const d = await painelLocal('/api/secao', { nome: meu.arquivo, texto: paraArquivo(meu, nome), versao: meu.versao });
        if (d.conflito) { agendarSalvar(); return; }
        ultimaGravacao = Date.now();
        anotar({ versao: d.versao, salvo: enviado });
      }
      if (meu !== bloco) return;
      if (noCofre()) mostrarSalvo(`Salvo no cofre às ${new Date().toLocaleTimeString('pt-BR', { timeStyle: 'short' })}: Notas/Tese/${meu.arquivo}.md`);
      contarPalavras();
    } catch (e) {
      if (meu === bloco && !noCofre()) mostrarSalvo(`Salvo só neste navegador: não consegui gravar no cofre (${e instanceof TypeError || e.name === 'TimeoutError' ? 'o painel do computador não respondeu' : e.message}).`);
    }
  }
  async function contarPalavras() {
    try {
      const { rascunho } = await painelLocal('/api/progresso');
      let antes = null;
      try { antes = JSON.parse(ler(CHAVE_PALAVRAS)); } catch (e) { /* contagem ilegível: recomeça */ }
      const p = palavrasDeHoje(antes, new Date().toLocaleDateString('sv-SE'), rascunho.obsidian + rascunho.word);
      gravar(CHAVE_PALAVRAS, JSON.stringify(p));
      doDia = p;
      mostrarHoje();
    } catch (e) { /* painel do computador desligado: a contagem fica como está */ }
  }
  // O que está no cofre mais o que ele escreveu aqui depois da última gravação: a conta anda enquanto ele digita.
  let doDia = null;
  function mostrarHoje() {
    if (!doDia) return;
    const hoje = Math.max(0, doDia.total - doDia.antes + contar(bloco.texto) - contar(bloco.salvo));
    $('escHoje').textContent = hoje >= META_DO_DIA ? `Hoje: ${hoje} palavras. Meta do dia cumprida.` : `Hoje: ${hoje} de ${META_DO_DIA} palavras`;
  }
  document.addEventListener('visibilitychange', () => { if (modo === 'escrever') salvarTexto(); });

  function abrirEvidencias() {
    if (modo !== 'escrever') mudarModo('escrever');
    $('secPergunta').open = $('escEvidencias').open = true;
    $('escEvidencias').scrollIntoView({ block: 'start' });
  }
  // As evidências da lista do passo 1; null (com aviso) quando passam de cinco.
  function evidenciasDoBloco() {
    const evidencias = window.pandoraEscrita.visiveis($('evidenciasEscrita'));
    if (evidencias.length <= MAX_EVIDENCIAS) return evidencias;
    abrirEvidencias();
    avisar(`Há ${evidencias.length} evidências na lista. Filtre até ficar com ${MAX_EVIDENCIAS} ou menos.`);
    return null;
  }
  $('escRoteiroPedir').onclick = async () => {
    if (ocupado) { avisar(ESPERE); return; }
    if (!tema()) { avisar('Escolha o bloco de estudo.'); $('escBloco').focus(); return; }
    const aPergunta = pergunta.value.trim();
    if (!aPergunta) { avisar('Escreva primeiro a pergunta do parágrafo.'); pergunta.focus(); return; }
    const evidencias = evidenciasDoBloco();
    if (!evidencias) return;
    $('escRoteiroCaixa').hidden = false;
    $('escRoteiroCaixa').open = $('secRascunho').open = true;
    $('secPergunta').open = false;                          // escrever com as evidências fechadas
    $('secRascunho').scrollIntoView({ block: 'start' });
    const r = await consultar(pedidoRoteiro(tema().nome, aPergunta, evidencias), 'O Tutor está montando o roteiro…', (html) => { $('escRoteiro').innerHTML = html; });
    if (r.valeu) { guardar({ pergunta: aPergunta, roteiro: r.texto }); mostrarTema(); }
  };
  $('escCopiar').onclick = async () => {
    if (!texto.value.trim()) { avisar('O parágrafo ainda está vazio.'); return; }
    try { await navigator.clipboard.writeText(texto.value); avisar('Copiado. Cole no Overleaf.'); }
    catch (e) { avisar('Não foi possível copiar automaticamente.'); }
  };
  $('escFechar').onclick = () => {
    const agora = new Date();
    const hoje = agora.toLocaleDateString('pt-BR');
    const r = prontoDe(bloco);
    if (r) gravar(CHAVE_FEITOS, JSON.stringify({ ...feitos(), [r.id]: hoje }));
    const proximo = abertos().some((p) => p.bloco === bloco.tema);
    if (!proximo) window.pandoraFoco.fecharBloco(bloco.tema, hoje);    // o bloco fecha com o último parágrafo pronto
    guardar({ fechado: agora.toLocaleString('pt-BR', { dateStyle: 'short', timeStyle: 'short' }) });
    avisar(proximo ? 'Parágrafo fechado. O próximo já tem roteiro.' : 'Bloco fechado. Ele aparece marcado em “O que ler”.');
    salvarTexto(true).then(mostrarSituacao);
  };
  $('escNovo').onclick = async () => {
    if (ocupado) { avisar(ESPERE); return; }
    await salvarTexto(true);
    const guardado = noCofre() || !bloco.texto.trim();
    const aviso = (bloco.fechado ? '' : `Este parágrafo ainda não fechou: falta ${faltaNoBloco(bloco) || 'clicar em Fechar'}. `)
      + (guardado ? 'O texto está em Notas/Tese. Começar outro?' : 'O texto não foi para o cofre e vai ser descartado. Copie antes o que quiser guardar. Começar outro mesmo assim?');
    if (comecou() && !(bloco.fechado && guardado) && !confirm(aviso)) return;
    bloco = { ...BLOCO_VAZIO };
    guardar({});
    mostrarSalvo('');
    mostrarBloco();
    mostrarConversa();
    abrirBloco();
  };
  function abrirBloco() {
    $('secPergunta').open = true;
    $('secPergunta').scrollIntoView({ block: 'start' });
  }
  $('escDaLeitura').onclick = () => {
    const daLeitura = window.pandoraFoco?.blocoDe(window.pandoraFoco.artigo());
    mudarModo('escrever');
    if (daLeitura && !comecou()) { bloco.tema = daLeitura.id; mostrarTema(); }
    abrirBloco();
    if (daLeitura && bloco.tema !== daLeitura.id) avisar(`Você ainda está no bloco “${tema()?.nome || 'sem nome'}”. Comece outro para escrever sobre esta leitura.`);
  };

  // As perguntas do capítulo da vez vêm do Plano mestre, pelo Tutor ligado.
  let planoLido = false;
  async function carregarPlano() {
    if (planoLido || !pane.classList.contains('active')) return;
    planoLido = true;
    try {
      const r = await fetch(TUTOR + '/tutor/como-escrever', { signal: AbortSignal.timeout(4000), targetAddressSpace: 'loopback' });
      if (!r.ok) throw new Error(String(r.status));
      const capitulos = (await r.json()).capitulos || [];
      if (!capitulos.length) return;
      $('escPlano').innerHTML = capitulos.map((c) => `<p class="pn-m0"><strong>${esc(c.titulo)}</strong></p>
        <div class="pn-actions pn-wrap">${c.perguntas.map((p) => `<button type="button" class="pn-btn pn-btn-sm es-quebra" data-esc-pergunta="${esc(p)}">${esc(p)}</button>`).join('')}</div>`).join('');
      $('escAjuda').innerHTML = capitulos[0].paragrafo.map((p) => `<li><strong>${esc(p.nome)}:</strong> ${esc(p.pergunta)}</li>`).join('');
      $('escAjudaCaixa').hidden = false;
    } catch (e) { planoLido = false; }                      // Tutor desligado: tenta de novo depois
  }
  $('escPlano').onclick = (e) => {
    const b = e.target.closest('[data-esc-pergunta]');
    if (b) { guardar({ pergunta: b.dataset.escPergunta }); mostrarTema(); }
  };

  // --- Tutor nesta tela -------------------------------------------------------------------------
  const saida = $('tutorSaida');

  // A resposta vem de um modelo: HTML vira texto, e link só se for de página.
  function formatar(md) {
    const t = document.createElement('template');
    t.innerHTML = window.pandoraMdHtml(String(md).replace(/&/g, '&amp;').replace(/</g, '&lt;'));
    t.content.querySelectorAll('img').forEach((i) => i.remove());
    t.content.querySelectorAll('a').forEach((a) => {
      if (!/^https?:/i.test(a.getAttribute('href') || '')) a.removeAttribute('href');
      else { a.target = '_blank'; a.rel = 'noopener'; }        // o PDF abre ao lado, sem sair do estudo
    });
    return t.innerHTML;
  }
  const avisosHtml = (avisos) => (avisos?.length ? `<p class="pn-muted">${avisos.map((a) => '⚠ ' + esc(a)).join('<br>')}</p>` : '');

  function mostrarConversa() {
    const c = conversas[modo];
    saida.innerHTML = c ? c.html : '';
    $('tutorResponder').hidden = !(c && c.sessao);
  }

  // Manda o pedido ao Tutor e pinta a resposta enquanto ela chega. `valeu`: veio inteira e não foi recusa.
  async function consultar(corpo, espera, pintar) {
    const botoes = [...['tutorPedir', 'tutorEnviar', 'escRoteiroPedir'].map($), ...document.querySelectorAll('#secTravei form button')];
    const r = { texto: '', evidencias: [], sessao: corpo.sessao_id || null, valeu: false };
    const falhou = (motivo) => pintar(`<p role="alert">${r.texto ? 'Resposta incompleta. ' : ''}${esc(motivo)}</p>${r.texto ? formatar(r.texto) : ''}`);
    let fim = false, ultimo = Date.now(), aviso = '';         // ultimo: quando chegou o último pedaço da resposta
    const esperando = () => pintar((r.texto ? `<div style="white-space:pre-wrap">${esc(r.texto)}</div>` : `<p class="pn-muted">${esc(espera)}</p>`) + (aviso && `<p role="status">⏳ ${esc(aviso)}</p>`));
    ocupado = true;
    botoes.forEach((b) => { b.disabled = true; });
    esperando();
    // Sem resposta há alguns segundos: pergunta quem está usando a placa.
    const vigia = setInterval(async () => {
      const antes = ultimo;
      if (Date.now() - antes < 4000) return;
      let novo = aviso;
      try { novo = avisoDaFila((await (await fetch(TUTOR + '/status', { signal: AbortSignal.timeout(8000), targetAddressSpace: 'loopback' })).json()).gpu); } catch (e) { /* sem notícia: fica como está */ }
      if (fim || ultimo !== antes || novo === aviso) return;
      aviso = novo;
      esperando();
    }, 5000);
    try {
      const resposta = await fetch(TUTOR + '/tese/pre-banca/stream', {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(corpo), targetAddressSpace: 'loopback',
      });
      if (!resposta.ok) { falhou((await resposta.json().catch(() => ({}))).detail || `O Tutor recusou o pedido (${resposta.status}).`); return r; }
      const leitor = resposta.body.getReader(), dec = new TextDecoder();
      let buffer = '';
      while (!fim) {
        const { value, done } = await leitor.read();
        if (done) break;
        const lido = lerEventos(buffer + dec.decode(value, { stream: true }));
        buffer = lido.sobra;
        for (const ev of lido.eventos) {
          if (ev.dados.sessao_id) r.sessao = ev.dados.sessao_id;
          if (ev.nome === 'chunk') { r.texto += ev.dados.texto || ''; ultimo = Date.now(); aviso = ''; esperando(); }
          else if (ev.nome === 'done') {
            fim = true;
            r.texto = ev.dados.avaliacao || r.texto;
            r.valeu = Boolean(r.texto) && !ev.dados.recusado;
            r.evidencias = ev.dados.evidencias_usadas || [];
            const ligado = ligarPaginas(r.texto, r.evidencias);
            r.semLinks = ligado.replace(/\[([^\]]+)\]\(https?:[^)]*\)/g, '$1');      // no passo 2 ele escreve com tudo fechado
            pintar(avisosHtml(ev.dados.avisos) + formatar(ligado));
          } else if (ev.nome === 'error') { fim = true; falhou(ev.dados.detail || 'O Tutor falhou no meio da resposta.'); }
        }
      }
      if (!fim) falhou('A ligação com o Tutor caiu. Peça de novo.');
    } catch (e) {
      falhou('Não consegui falar com o Tutor. Ele só responde no computador, com o Tutor ligado (botão no passo do Tutor).');
    } finally {
      fim = true;
      clearInterval(vigia);
      ocupado = false;
      botoes.forEach((b) => { b.disabled = false; });
    }
    return r;
  }

  async function perguntar(corpo) {
    if (ocupado) return;
    const daqui = modo;                                     // ele pode trocar de modo enquanto espera
    const conversa = { sessao: corpo.sessao_id || null, pedido: { modo: corpo.modo, rascunho: corpo.rascunho }, html: '' };
    conversas[daqui] = conversa;
    const r = await consultar(corpo, 'O Tutor está lendo…', (html) => {
      conversa.html = html;
      if (modo === daqui && conversas[daqui] === conversa) saida.innerHTML = html;
    });
    conversa.sessao = r.sessao;
    if (daqui === 'escrever' && r.valeu) guardar({ devolutiva: r.texto, sessao: r.sessao });
    if (modo === daqui) $('tutorResponder').hidden = !conversa.sessao;
  }

  // Rascunho livre correndo (estudo_travei.js): primeiro escrever, depois corrigir.
  function revisaoTravada() {
    const minutos = modo === 'escrever' && Math.ceil((window.pandoraRascunhoLivre?.faltam() || 0) / 60000);
    if (minutos) avisar(`Rascunho livre: a revisão abre em ${minutos} min. Continue escrevendo.`);
    return Boolean(minutos);
  }
  $('tutorPedir').onclick = () => {
    if (revisaoTravada()) return;
    const corpo = pedido(modo, window.pandoraFoco?.artigo(), $('ajComentEstudo')?.value || '', bloco);
    if (!corpo) { avisar(modo === 'escrever' ? 'Escreva o parágrafo no passo 2 primeiro.' : 'Escolha um artigo primeiro.'); return; }
    perguntar(corpo);
  };
  window.pandoraContestar = (perguntas, resposta) => {       // leitura_comentada.js
    const artigo = window.pandoraFoco?.artigo();
    if (!artigo) return;
    if (ocupado) { avisar(ESPERE); return; }
    window.pandoraEstudoModo('ler');
    $('secTutor').open = true;
    $('secTutor').scrollIntoView({ block: 'start' });
    perguntar(contestacao(artigo, perguntas, resposta));
  };
  $('tutorResponder').onsubmit = (e) => {
    e.preventDefault();
    const c = conversas[modo], resposta = $('tutorResposta').value.trim();
    if (!c || !resposta || ocupado || revisaoTravada()) return;
    // No modo Escrever vai o texto de agora: ele pode ter corrigido depois da primeira devolutiva.
    const corpo = modo === 'escrever' ? pedido(modo, null, '', bloco) : c.pedido;
    if (!corpo) { avisar('Escreva o parágrafo no passo 2 primeiro.'); return; }
    $('tutorResposta').value = '';
    perguntar({ ...corpo, historico_tutor: '', resposta_aluno: resposta, sessao_id: c.sessao });
  };

  // O que o botão Travei usa daqui (estudo_travei.js).
  window.pandoraTutor = {
    consultar(corpo, espera, pintar) {
      if (!ocupado) return consultar(corpo, espera, pintar);
      avisar(ESPERE);
      return null;
    },
    pergunta: () => emUso().pergunta,
    evidencias: evidenciasDoBloco,
    // Sem roteiro ainda, o de três frases vale como o do bloco. Devolve se ficou com ele.
    adotarRoteiro(perguntaDele, roteiro) {
      if (bloco.roteiro || bloco.fechado) return false;
      guardar({ pergunta: bloco.pergunta || perguntaDele, roteiro });
      mostrarBloco();
      return true;
    },
    // O bloco em que ele já começou a trabalhar; vazio se ainda não começou nenhum.
    blocoComecado: () => (comecou() ? bloco.tema : ''),
    // As fontes do filtro entram no bloco escolhido como evidências a conferir. O passo 1 só muda para esse bloco
    // se não houver outro parágrafo começado. Devolve quantas são novas e se o bloco é o que está aberto.
    guardarFontes(perguntaDele, fontes, idDoBloco) {
      if (!bloco.texto && !bloco.roteiro && !bloco.fechado && ['', perguntaDele].includes(bloco.pergunta.trim())) {
        guardar({ tema: idDoBloco, pergunta: perguntaDele });
        mostrarBloco();
      }
      const novas = window.pandoraEscrita.acrescentar(fontes, idDoBloco, temas().find((t) => t.id === idDoBloco).nome);
      return { novas, aberto: bloco.tema === idDoBloco };
    },
    abrirEvidencias,
    // O rascunho livre entra no fim do parágrafo dele, sem apagar nada. Devolve se entrou.
    receberTexto(novo) {
      if (bloco.fechado) { avisar('O bloco aberto já foi fechado. Comece outro bloco antes de levar este texto.'); return false; }
      guardar({ ...emUso(), texto: [bloco.texto.trim(), novo.trim()].filter(Boolean).join('\n\n') });
      texto.value = bloco.texto;
      salvarTexto();
      this.abrirEscrita();
      return true;
    },
    abrirEscrita() {
      if (modo !== 'escrever') mudarModo('escrever');
      $('secRascunho').open = true;
      $('secRascunho').scrollIntoView({ block: 'start' });
    },
  };

  document.addEventListener('pandora:foco', () => {
    conversas.ler = null;                                   // outro artigo, outra conversa
    mostrarEvidencia();
    seguirArtigo();
    if (modo === 'ler') mostrarConversa();
  });
  document.addEventListener('pandora:tutor-ligado', () => { if (modo === 'escrever') carregarPlano(); });
  mostrarEvidencia();
  mostrarBloco();
  mostrarModo();
})();
