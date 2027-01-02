/* "Travei": gaveta ao lado da leitura (folha por cima, no celular), sem sair do texto. Pergunta o que travou, onde e
   o que ele já entendeu, e só então o Tutor explica aquele ponto. "Li tudo e não guardei" fica em leitura_comentada.js. Nada aqui escreve texto da
   qualificação, da tese ou dos artigos. */
(function () {
  'use strict';
  const form = document.getElementById('traveiForm');
  if (!form || !window.pandoraTutor) return;

  // --- regras (sem tela, testadas em tests/test_travei.py) --------------------------------------
  // rotulo: a opção na tela. pergunta: o que ele responde. pede: o que o Tutor precisa explicar.
  const TRAVAS = {
    palavra: { rotulo: 'Uma palavra ou sigla', pergunta: 'Qual palavra? Cole também a frase em que ela aparece.',
      pede: 'o que esta palavra ou sigla quer dizer nesta frase' },
    metodo: { rotulo: 'Como eles fizeram o estudo', pergunta: 'Que parte do método? Cole o trecho.',
      pede: 'o que os autores fizeram, na ordem, e para que serve cada passo' },
    numeros: { rotulo: 'Os números, uma tabela ou a estatística', pergunta: 'Qual número, tabela ou teste? Cole o trecho ou a legenda.',
      pede: 'o que foi comparado com o quê e o que esse resultado permite dizer' },
    conclusao: { rotulo: 'O que eles concluíram', pergunta: 'Que conclusão não ficou clara? Cole o trecho.',
      pede: 'qual é a conclusão e de que resultado ela vem' },
    guardar: { rotulo: 'Li tudo e não guardei' },
  };
  // O pedido ao Tutor; null quando não há trecho nem leitura da IA para explicar.
  // leitura: o que a IA anotou do artigo, com a página. O que ele entendeu vai como resposta, para o Tutor conferir.
  function pedidoTrava(trava, trecho, entendi, artigo, leitura) {
    const t = TRAVAS[trava];
    const notas = leitura ? [leitura.impressao, ...(leitura.pontos_principais || []).map((p) => `- ${p.ponto} (p. ${p.pagina_pdf} do PDF)`)].join('\n') : '';
    if (!trecho.trim() && !notas) return null;
    const pedido = {
      modo: 'explicar',
      rascunho: [`Artigo: “${artigo.titulo}”${artigo.ano ? ` (${artigo.ano})` : ''}.`, `Ele leu e travou aqui: ${t.rotulo.toLowerCase()}. Explique ${t.pede}.`,
        trecho.trim() && `Trecho em que ele travou:\n${trecho.trim()}`,
        notas && `O que a IA anotou ao ler o PDF inteiro:\n${notas}`].filter(Boolean).join('\n\n').slice(0, 6000),
    };
    return entendi.trim() ? { ...pedido, historico_tutor: 'O que você entendeu até aí?', resposta_aluno: entendi.trim() } : pedido;
  }
  // --- fim das regras ---------------------------------------------------------------------------

  const $ = (id) => document.getElementById(id);
  const avisar = (msg) => window.pandoraToast?.(msg);
  const foco = window.pandoraFoco, saida = $('traveiSaida');
  let daJanela = null;                                     // o artigo da janela do PDF; sem ela, vale a leitura atual
  const artigo = () => daJanela || foco.artigo();

  $('traveiOpcoes').insertAdjacentHTML('beforeend', Object.entries(TRAVAS)
    .map(([id, t]) => `<label><input type="radio" name="trava" value="${id}"> ${t.rotulo}</label>`).join(''));
  $('traveiOpcoes').onchange = () => {
    const trava = form.elements.trava.value;
    $('traveiGuardar').hidden = trava !== 'guardar';
    $('traveiCampos').hidden = trava === 'guardar';
    $('traveiPergunta').textContent = TRAVAS[trava].pergunta || '';
    saida.innerHTML = '';
    document.dispatchEvent(new CustomEvent('pandora:travei'));
  };

  form.onsubmit = async (e) => {
    e.preventDefault();
    const lendo = artigo(), { trava, trecho, entendi } = form.elements;
    if (!lendo) { avisar('Escolha um artigo em “O que ler”.'); return; }
    let leitura;
    try {
      const dados = await window.pandoraBaixarTextos('DADOS_LEITURA_COMENTADA');
      leitura = (dados?.itens || []).find((i) => String(i.codigo) === lendo.codigo);
    } catch (erro) { avisar(erro.message); return; }
    const corpo = pedidoTrava(trava.value, trecho.value, entendi.value, lendo, leitura);
    if (!corpo) { avisar('A IA ainda não leu este artigo. Cole o trecho em que você travou.'); trecho.focus(); return; }
    window.pandoraTutor.consultar(corpo, 'O Tutor está lendo o que travou…', (html) => { if (artigo() === lendo) saida.innerHTML = html; });
  };

  // O que ele digitou fica com o artigo: trocar de leitura não pode apagar nem misturar.
  const escritos = {};
  let mostrado = null;
  const campos = ['trecho', 'entendi'].map((n) => form.elements[n]);
  campos.forEach((campo) => { campo.oninput = () => { escritos[artigo()?.codigo] = campos.map((x) => x.value); }; });
  function mostrarArtigo() {
    const a = artigo();
    if (a !== mostrado) {
      mostrado = a;
      const dele = escritos[a?.codigo] || [];
      campos.forEach((campo, i) => { campo.value = dele[i] || ''; });
      saida.innerHTML = '';
      $('traveiArtigo').textContent = a ? [a.titulo, a.ano].filter(Boolean).join(', ') : 'Escolha um artigo em “O que ler”.';
    }
    document.dispatchEvent(new CustomEvent('pandora:travei'));
  }
  document.addEventListener('pandora:foco', mostrarArtigo);

  // --- a gaveta: abre por qualquer [data-travei] e fica dentro da janela do PDF quando o botão está nela ---
  const gaveta = $('secTravei');
  let botao = null;
  // A página fica mais estreita com a gaveta ao lado: o texto que ele lia continua na mesma altura da tela.
  function semPular(mudar) {
    const pdf = $('ajPdfFrame') || $('secPdf'), altura = () => pdf?.getBoundingClientRect().top || 0;
    const antes = altura();
    mudar();
    window.scrollBy({ top: altura() - antes, behavior: 'instant' });
  }
  function abrir(de) {
    fechar();
    botao = de;
    const lugar = de.closest('.pn-modal') || document.body;
    lugar.append(gaveta);
    semPular(() => lugar.classList.add('com-travei'));
    gaveta.hidden = false;
    const arquivo = de.dataset.arquivo;
    daJanela = arquivo ? foco.artigos().find((a) => a.arquivo === arquivo) : null;
    mostrarArtigo();
    $('traveiTitulo').focus({ preventScroll: true });
  }
  function fechar() {
    if (gaveta.hidden) return;
    semPular(() => gaveta.parentElement.classList.remove('com-travei'));
    gaveta.hidden = true;
    daJanela = null;
    (botao.isConnected ? botao : document.querySelector('#secPdf [data-travei]'))?.focus({ preventScroll: true });      // o passo do PDF se redesenha
  }
  document.addEventListener('click', (e) => {
    const b = e.target.closest('[data-travei]');
    if (b) abrir(b);
  });
  $('traveiFechar').onclick = fechar;
  // Na captura: Esc fecha só a gaveta; a janela do PDF continua aberta.
  document.addEventListener('keydown', (e) => {
    if (e.key !== 'Escape' || gaveta.hidden) return;
    if (!gaveta.closest('.pn-modal') && document.querySelector('.pn-modal.open')) return;      // outra janela está por cima
    e.stopPropagation();
    fechar();
  }, true);
  window.pandoraTravei = { artigo, fechar };
})();
