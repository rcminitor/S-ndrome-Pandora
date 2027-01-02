/* Botão "Travei" da aba Estudo: uma ação por trava. Cinco perguntam ao Tutor (explicar, filtrar fontes, roteiro
   de três frases, ordenar tópicos e conferir se já há base); a sexta é o rascunho livre, sem IA.
   "Não sei se vale ler" e "Li e não guardei" ficam em leitura_comentada.js. Nada aqui escreve texto da
   qualificação, da tese ou dos artigos: o Tutor explica, escolhe, ordena e pergunta. */
(function () {
  'use strict';
  const sos = document.getElementById('secTravei');
  if (!sos || !window.pandoraTutor) return;

  // --- regras (sem tela, testadas em tests/test_travei.py) --------------------------------------
  // O que vai ao Tutor em cada trava; null quando ainda não há o que mandar.
  // ctx: artigo aberto, leitura (o que a IA anotou dele), lidas (códigos) e evidencias (as do bloco).
  const PEDIDOS = {
    explicar(texto, { artigo, leitura }) {
      const de = artigo ? `Artigo: “${artigo.titulo}”${artigo.ano ? ` (${artigo.ano})` : ''}.\n\n` : '';
      if (texto) return `${de}Trecho difícil:\n${texto}`;
      if (!leitura) return null;
      const pontos = (leitura.pontos_principais || []).map((p) => `- ${p.ponto} (p. ${p.pagina_pdf} do PDF)`);
      return `${de}O que a IA anotou ao ler o PDF inteiro:\n${[leitura.impressao, ...pontos].join('\n')}`.slice(0, 6000);
    },
    fontes: (texto) => texto || null,
    topicos(texto, { evidencias }) {
      if (!texto || !evidencias.length) return texto || null;       // sem evidência dele, o Tutor procura no acervo por este texto
      return `Ideia ou pergunta do parágrafo: ${texto}\n\nEvidências que guardei, com a página (onde está NÃO CONFIRMADO, ainda não conferi no PDF):\n\n${evidencias.join('\n\n')}`;
    },
    // Um tópico por linha, numerado: o servidor confere pelo número se algum ficou de fora.
    ordem(texto) {
      const topicos = texto.split('\n').map((l) => l.replace(/^\s*(?:[-*•]|\d+[.)])\s*/, '').trim()).filter(Boolean);
      return topicos.length > 1 ? topicos.map((t, i) => `T${i + 1}. ${t}`).join('\n') : null;
    },
    base: (texto) => texto || null,
  };
  function pedidoTrava(trava, texto, ctx) {
    const rascunho = PEDIDOS[trava](texto.trim(), ctx);
    return rascunho && { modo: trava, rascunho, lidas: ctx.lidas, auto_evidencias: !ctx.evidencias.length };
  }
  // As fontes de "Fique com estas" na resposta do filtro, com a página e o motivo que o Tutor deu.
  function fontesEscolhidas(texto, evidencias) {
    return texto.split(/^\s*2\.\s*\*\*/m)[0].split('\n').flatMap((linha) => {
      const [, arquivo, pagina, resto] = /\[([^[\]|]+)\|\s*p\.\s*(\d+)\s*\]\W*(.*)/.exec(linha) || [];
      const ev = arquivo && evidencias.find((e) => e.codigo && e.arquivo === arquivo.trim() && e.pagina === Number(pagina));
      return ev ? [{ codigo: ev.codigo, titulo: ev.titulo_artigo, pagina: ev.pagina, motivo: resto.split('→')[0].trim() }] : [];
    });
  }
  // O bloco de "O que ler" que tem mais destas fontes; no empate, o da fonte mais importante.
  function blocoDasFontes(fontes, blocoDe) {
    const ids = fontes.map((f) => blocoDe(f.codigo)?.id).filter(Boolean);
    const vezes = (id) => ids.filter((x) => x === id).length;
    return ids.reduce((melhor, id) => (vezes(id) > vezes(melhor) ? id : melhor), ids[0] || '');
  }
  const relogio = (ms) => { const s = Math.ceil(ms / 1000); return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`; };
  // --- fim das regras ---------------------------------------------------------------------------

  const FALTA = {
    explicar: 'A IA ainda não leu este artigo. Cole o trecho difícil.',
    ordem: 'Escreva pelo menos dois tópicos, um por linha.',
  };
  const ESPERA = {
    explicar: 'O Tutor está lendo o texto…',
    fontes: 'O Tutor está procurando no acervo…',
    topicos: 'O Tutor está montando as três frases…',
    ordem: 'O Tutor está ordenando…',
    base: 'O Tutor está conferindo o que você já leu…',
  };
  const $ = (id) => document.getElementById(id);
  const avisar = (msg) => window.pandoraToast?.(msg);
  const foco = window.pandoraFoco;
  const lidas = () => foco.artigos().filter((a) => foco.marca(a).estado !== 'nao_lido').map((a) => a.codigo);
  const leituraDaIA = async (artigo) => {
    const dados = await window.pandoraBaixarTextos('DADOS_LEITURA_COMENTADA');
    return (dados?.itens || []).find((i) => String(i.codigo) === artigo.codigo);
  };

  sos.querySelectorAll('form[data-trava]').forEach((form) => {
    const trava = form.dataset.trava, campo = form.elements.texto, saida = form.querySelector('.es-tutor');
    // A pergunta que ele já escreveu no modo Escrever não precisa ser escrita de novo.
    if (trava === 'fontes' || trava === 'topicos') {
      form.parentElement.addEventListener('toggle', () => { if (!campo.value) campo.value = window.pandoraTutor.pergunta(); });
    }
    form.onsubmit = async (e) => {
      e.preventDefault();
      const ctx = { artigo: foco.artigo(), leitura: null, lidas: lidas(), evidencias: [] };
      if (trava === 'topicos') {
        ctx.evidencias = window.pandoraTutor.evidencias();
        if (!ctx.evidencias) return;
      }
      if (trava === 'explicar' && !campo.value.trim() && ctx.artigo) {
        try { ctx.leitura = await leituraDaIA(ctx.artigo); } catch (erro) { avisar(erro.message); return; }
      }
      const corpo = pedidoTrava(trava, campo.value, ctx);
      if (!corpo) { avisar(FALTA[trava] || 'Escreva no campo primeiro.'); campo.focus(); return; }
      const r = await window.pandoraTutor.consultar(corpo, ESPERA[trava], (html) => { saida.innerHTML = html; });
      const fontes = r?.valeu && trava === 'fontes' ? fontesEscolhidas(r.texto, r.evidencias) : [];
      if (fontes.length) oferecerGuardar(saida, corpo.rascunho, fontes);
      if (r?.valeu && trava === 'topicos') {
        const guardou = window.pandoraTutor.adotarRoteiro(campo.value.trim(), r.semLinks);
        saida.insertAdjacentHTML('beforeend', `<p>Comece pela frase 2, a do dado: é a mais fácil. ${guardou ? 'Este roteiro já está no passo 2 do modo Escrever. ' : ''}</p><p><button type="button" class="pn-btn pn-btn-primary" data-ir-escrever>Ir escrever</button></p>`);
      }
    };
  });
  // Guarda as fontes que ficaram no bloco escolhido, já marcado o mais provável. A página ainda é do Tutor: ele confere depois.
  function oferecerGuardar(saida, pergunta, fontes) {
    const caixa = document.createElement('div');
    caixa.innerHTML = '<label class="es-campo">Guardar em qual bloco? </label><button type="button" class="pn-btn pn-btn-primary">Guardar estas fontes no bloco</button>';
    const lista = $('escBloco').cloneNode(true);
    lista.removeAttribute('id');
    lista.value = window.pandoraTutor.blocoComecado() || blocoDasFontes(fontes, (c) => foco.blocoDe(foco.achar(c)));
    caixa.firstElementChild.append(lista);
    caixa.lastElementChild.onclick = () => {
      if (!lista.value) { avisar('Escolha o bloco primeiro.'); lista.focus(); return; }
      const nome = lista.selectedOptions[0].textContent;
      const { novas, aberto } = window.pandoraTutor.guardarFontes(pergunta, fontes.map((f) => ({ ...f, titulo: foco.achar(f.codigo)?.titulo || f.titulo })), lista.value);
      caixa.innerHTML = `<p>${novas ? `Guardei ${novas === 1 ? '1 fonte' : `${novas} fontes`} no bloco “${nome}”, como NÃO CONFIRMADO. Abra cada página e troque a afirmação pelas suas palavras.` : `Estas fontes já estavam no bloco “${nome}”.`}</p>`
        + (aberto ? '<p><button type="button" class="pn-btn pn-btn-primary" data-ir-evidencias>Ver as evidências</button></p>'
          : `<p>O parágrafo que você já começou não mudou. Estas fontes aparecem quando você abrir o bloco “${nome}” no passo 1 do modo Escrever.</p>`);
    };
    saida.append(caixa);
  }
  sos.addEventListener('click', (e) => {
    if (e.target.closest('[data-ir-escrever]')) window.pandoraTutor.abrirEscrita();
    if (e.target.closest('[data-ir-evidencias]')) window.pandoraTutor.abrirEvidencias();
  });

  // --- rascunho livre: cinco minutos sem corrigir; o texto e o fim do tempo ficam neste navegador ---
  const CHAVE = 'pandora_rascunho_livre_v1';
  const DURACAO = 5 * 60 * 1000;
  const livre = { texto: '', fim: 0 };                     // fim: quando o tempo acaba; 0 = ainda não começou
  try { Object.assign(livre, JSON.parse(localStorage.getItem(CHAVE))); } catch (e) { /* ilegível: começa vazio */ }
  const campoLivre = $('livreTexto');
  let relogioLigado = null;
  const faltam = () => Math.max(0, livre.fim - Date.now());
  window.pandoraRascunhoLivre = { faltam };                // estudo_escrever.js trava a revisão enquanto isto correr

  function guardarLivre(mudou) {
    Object.assign(livre, mudou);
    try { localStorage.setItem(CHAVE, JSON.stringify(livre)); } catch (e) { window.pandoraNaoGravou?.(); }
  }
  function mostrarLivre() {
    const resta = faltam(), comecou = livre.fim > 0;
    $('livreCampo').hidden = !comecou;
    $('livreComecar').hidden = comecou;
    $('livreParar').hidden = !resta;
    $('livreLevar').hidden = !comecou || resta > 0;
    $('livreTempo').textContent = resta ? `Faltam ${relogio(resta)}. Não corrija, só escreva.` : comecou ? 'Tempo encerrado. A revisão está liberada.' : '';
    if (resta && !relogioLigado) relogioLigado = setInterval(mostrarLivre, 1000);
    if (!resta && relogioLigado) {
      clearInterval(relogioLigado);
      relogioLigado = null;
      avisar('Rascunho livre encerrado. Agora você pode levar o texto e revisar.');
    }
  }
  $('livreComecar').onclick = () => { guardarLivre({ fim: Date.now() + DURACAO }); mostrarLivre(); campoLivre.focus(); };
  $('livreParar').onclick = () => { guardarLivre({ fim: Date.now() }); mostrarLivre(); };
  $('livreLevar').onclick = () => {
    if (campoLivre.value.trim() && !window.pandoraTutor.receberTexto(campoLivre.value)) return;
    campoLivre.value = '';
    guardarLivre({ texto: '', fim: 0 });
    mostrarLivre();
  };
  campoLivre.value = livre.texto;
  campoLivre.oninput = () => guardarLivre({ texto: campoLivre.value });
  mostrarLivre();
})();
