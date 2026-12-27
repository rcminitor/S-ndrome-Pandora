// Aba "Revisar meu texto": o botão "Verificar tudo" (contas do código, sem modelo) e a leitura em voz alta.
// Aponta e pergunta; nunca troca o texto dele.
(() => {
  const $ = (id) => document.getElementById(id);
  const h = (s) => escapeHtml(String(s ?? '')).replace(/"/g, '&quot;');
  const SEM_VOZ = 'Este aparelho não tem voz em português instalada.';

  function fontesCitadas(fontes) {
    return fontes.map((f) => {
      const links = [
        f.pdf ? `<a href="/pdf?caminho=${encodeURIComponent(f.pdf)}" target="_blank" rel="noopener">Abrir o PDF</a>` : '',
        f.doi ? `<a href="https://doi.org/${h(f.doi)}" target="_blank" rel="noopener">DOI</a>` : '',
        f.doi ? `<a href="https://scite.ai/reports/${h(f.doi)}" target="_blank" rel="noopener">scite</a>` : '',
        f.doi ? `<a href="https://pubmed.ncbi.nlm.nih.gov/?term=${encodeURIComponent(f.doi)}" target="_blank" rel="noopener">PubMed</a>` : '',
      ].join('');
      return `<li><div>${h(f.referencia)}</div>
        <div class="sub">linha ${f.linhas.join(', ')} · ${f.confirmada ? '✔️ referência conferida' : '⚠️ referência ainda não conferida'}</div>
        <div class="ver-links">${links}</div></li>`;
    }).join('');
  }

  function mostrar(r, texto) {
    const itens = r.itens.map((i) => (i.linhas.length
      ? `<details class="ver-item" open><summary>⚠️ <strong>${h(i.titulo)}</strong> (${i.linhas.length})</summary><ul>${i.linhas.map((l) => `<li>${h(l)}</li>`).join('')}</ul></details>`
      : `<p class="ver-certo">✔️ <strong>${h(i.titulo)}.</strong> ${h(i.certo)}</p>`)).join('');
    const falta = r.falta.map((f, n) => `<li><strong>${h(f.nome)}.</strong> ${f.como ? h(f.como)
      : `<button type="button" class="secondary btn-sm" data-pedido="${n}">Copiar o pedido com o meu texto</button>`}</li>`).join('');
    const saida = $('checagemSaida');
    saida.innerHTML = `<div class="ver">
      <p><strong>${r.total ? `${r.total} ponto(s) para você olhar.` : 'O código não achou nada para corrigir.'}</strong> Ele aponta; quem corrige é você.</p>
      ${itens}
      ${r.fontes.length ? `<h4>Fontes que você citou</h4><ul>${fontesCitadas(r.fontes)}</ul>` : ''}
      <h4>O que falta você conferir</h4><ul>${falta}</ul>
      <button type="button" class="primary btn-sm" data-tutor="1">Pedir agora a leitura do Tutor (usa a placa de vídeo)</button></div>`;
    saida.onclick = (ev) => {
      const pedido = ev.target.closest('[data-pedido]');
      if (pedido) copiarPedido(r.falta[+pedido.dataset.pedido].pedido, texto);
      if (ev.target.closest('[data-tutor]')) {
        if ($('selModoTutor').value !== 'revisao') selecionarModoVisual('revisao');
        $('rascunhoTese').value = texto;
        revisarPreBanca();
        $('bancaOutput').scrollIntoView({ behavior: 'smooth', block: 'center' });
      }
    };
  }

  // O mesmo caminho da cópia para IA externa: leva as regras na frente, barra dado pessoal e anota o uso.
  async function copiarPedido(pedido, texto) {
    const d = await postJson('/tese/copiar-nuvem', { capitulo: $('selCapitulo').value, rascunho: texto });
    if (d.bloqueado) return alert('Cópia bloqueada por segurança (LGPD).\n\n' + d.avisos.join('\n'));
    await navigator.clipboard.writeText(`${pedido}\n\n${d.texto}`);
    mostrarToast('Copiado. Cole no Claude.');
  }

  async function verificarTudo() {
    const texto = $('rascunhoTese').value.trim();
    if (!texto) return mostrarToast('Escreva ou cole o seu texto.');
    const saida = $('checagemSaida');
    saida.classList.remove('hidden');
    saida.textContent = 'Conferindo o seu texto...';
    try { mostrar(await postJson('/tese/verificar-tudo', { texto, capitulo: $('selCapitulo').value }), texto); }
    catch (e) { saida.textContent = 'Erro: ' + e.message; }
  }

  // Ouvir o próprio texto ajuda a achar o que o olho pula.
  function botaoDeOuvir(id, pegar) {
    const botao = $(id), rotulo = botao.textContent;
    const parou = () => { delete botao.dataset.lendo; botao.textContent = rotulo; };
    botao.addEventListener('click', () => {
      if (botao.dataset.lendo) { Som.calar(); return parou(); }
      const texto = pegar().trim();
      if (!texto) return mostrarToast('Não há texto para ler.');
      if (!Som.falar(texto, { pedido: true, aoTerminar: parou })) return mostrarToast(SEM_VOZ, 6000);
      botao.dataset.lendo = '1';
      botao.textContent = '⏹ Parar de ler';
    });
  }

  $('btnVerificar').addEventListener('click', verificarTudo);
  botaoDeOuvir('btnOuvir', () => $('rascunhoTese').value);
  botaoDeOuvir('btnOuvirResposta', () => $('bancaOutput').innerText);
})();
