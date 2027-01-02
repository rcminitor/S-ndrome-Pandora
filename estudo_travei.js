/* "Li e travei", no modo Ler, logo depois do PDF: pergunta o que travou, onde e o que ele já entendeu, e só então
   o Tutor explica aquele ponto. "Li tudo e não guardei" fica em leitura_comentada.js. Nada aqui escreve texto da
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

  $('traveiOpcoes').insertAdjacentHTML('beforeend', Object.entries(TRAVAS)
    .map(([id, t]) => `<label><input type="radio" name="trava" value="${id}"> ${t.rotulo}</label>`).join(''));
  $('traveiOpcoes').onchange = () => {
    const trava = form.elements.trava.value;
    $('traveiGuardar').hidden = trava !== 'guardar';
    $('traveiCampos').hidden = trava === 'guardar';
    $('traveiPergunta').textContent = TRAVAS[trava].pergunta || '';
    saida.innerHTML = '';
  };

  form.onsubmit = async (e) => {
    e.preventDefault();
    const artigo = foco.artigo(), { trava, trecho, entendi } = form.elements;
    if (!artigo) { avisar('Escolha um artigo em “O que ler”.'); return; }
    let leitura;
    try {
      const dados = await window.pandoraBaixarTextos('DADOS_LEITURA_COMENTADA');
      leitura = (dados?.itens || []).find((i) => String(i.codigo) === artigo.codigo);
    } catch (erro) { avisar(erro.message); return; }
    const corpo = pedidoTrava(trava.value, trecho.value, entendi.value, artigo, leitura);
    if (!corpo) { avisar('A IA ainda não leu este artigo. Cole o trecho em que você travou.'); trecho.focus(); return; }
    window.pandoraTutor.consultar(corpo, 'O Tutor está lendo o que travou…', (html) => { if (foco.artigo() === artigo) saida.innerHTML = html; });
  };

  // O que ele digitou fica com o artigo: marcar "Li inteiro" troca a leitura atual e não pode apagar nem misturar.
  const escritos = {};
  const campos = ['trecho', 'entendi'].map((n) => form.elements[n]);
  campos.forEach((campo) => { campo.oninput = () => { escritos[foco.artigo()?.codigo] = campos.map((x) => x.value); }; });
  document.addEventListener('pandora:foco', () => {
    const dele = escritos[foco.artigo()?.codigo] || [];
    campos.forEach((campo, i) => { campo.value = dele[i] || ''; });
    saida.innerHTML = '';
  });

  // O PDF ao lado, para responder olhando o texto. A janela abre já no clique; depois do teste o navegador a bloquearia.
  $('traveiPdf').onclick = async () => {
    const artigo = foco.artigo();
    if (!artigo) return;
    const janela = window.open('', 'pandoraPdf', 'popup,width=900,height=950');
    const url = (await window.painelLocalLigado()) ? window.cofreUrl(artigo.arquivo) : window.linkPublicoDoPdf(artigo.arquivo)?.url;
    if (janela && url) { janela.location = url; return; }
    janela?.close();
    avisar(url ? 'O navegador bloqueou a janela. Libere as janelas deste site.' : 'Ligue o Painel de Estudo no PC para abrir o PDF.');
  };
})();
