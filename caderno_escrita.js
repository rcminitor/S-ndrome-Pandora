/* Anotações privadas do aluno. Uma chave por registro preserva inclusões em abas diferentes. */
(() => {
  'use strict';
  const prefixo = 'pandora.escrita.1.';
  const destinos = ['Qualificação', 'Artigo 3', 'Artigo 1', 'Artigo 2', 'Tese'];
  const campos = {
    evidencia: { afirmacao: 'Afirmação sustentada pela fonte', local: 'Página, tabela ou figura', limite: 'Limite da evidência', destino: 'Entrega', manuscrito: 'Título curto do manuscrito (opcional)', secao: 'Seção ou capítulo' },
    decisao: { destino: 'Entrega', manuscrito: 'Título curto do manuscrito (opcional)', secao: 'Seção ou capítulo', questao: 'Decisão pendente', trecho: 'Trecho ou referência para a orientação', situacao: 'Situação' },
    busca: { base: 'Base consultada', data: 'Data da busca', termos: 'Expressão de busca', criterios: 'Critérios de seleção', proximos: 'Trabalhos mais próximos e implicações para a lacuna' },
    ensaio: { pergunta: 'Pergunta da banca', resposta: 'Minha resposta de memória', conferencia: 'Conferência na fonte e ponto a corrigir', revisar: 'Revisar em' }
  };
  const nomes = { evidencia: 'Evidência', decisao: 'Decisão de escrita', busca: 'Busca bibliográfica', ensaio: 'Ensaio de banca' };
  const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;'}[c]));
  const opcoes = valores => valores.map(v => '<option>' + esc(v) + '</option>').join('');
  function dataLocal(data) {
    return [data.getFullYear(), String(data.getMonth()+1).padStart(2,'0'), String(data.getDate()).padStart(2,'0')].join('-');
  }
  function registros() {
    return Object.keys(localStorage).filter(k => k.startsWith(prefixo)).map(k => JSON.parse(localStorage.getItem(k))).sort((a,b) => (destinos.indexOf(a.destino) - destinos.indexOf(b.destino)) || a.id.localeCompare(b.id));
  }
  function formulario(tipo, codigo, titulo, existente) {
    const form = document.createElement('form');
    form.className = 'pn-form';
    for (const [campo, nome] of Object.entries(campos[tipo])) {
      const label = document.createElement('label');
      label.textContent = nome;
      const lista = campo === 'destino' ? destinos : campo === 'situacao' ? ['Pendente', 'Resolvida'] : null;
      const curto = ['data','revisar','base','local','secao','manuscrito'].includes(campo);
      const input = document.createElement(lista ? 'select' : curto ? 'input' : 'textarea');
      if (lista) input.innerHTML = opcoes(lista);
      if (campo === 'data' || campo === 'revisar') input.type = 'date';
      input.required = campo !== 'manuscrito';
      input.name = campo;
      if (campo === 'revisar' && !existente) {
        const amanha = new Date();
        amanha.setDate(amanha.getDate() + 1);
        input.value = dataLocal(amanha);
        input.defaultValue = input.value;
      }
      if (existente) input.value = existente[campo];
      label.append(input);
      form.append(label);
    }
    const botao = document.createElement('button');
    botao.className = 'pn-btn pn-btn-primary';
    botao.textContent = 'Salvar ' + nomes[tipo].toLocaleLowerCase();
    form.append(botao);
    form.onsubmit = e => {
      e.preventDefault();
      const valores = Object.fromEntries(Array.from(new FormData(form), ([k,v]) => [k,v.trim()]));
      if (Object.entries(valores).some(([k,v]) => k !== 'manuscrito' && !v)) { alert('Preencha os campos com texto.'); return; }
      const id = existente?.id || crypto.randomUUID();
      try {
        localStorage.setItem(prefixo + id, JSON.stringify({ id, tipo, codigo, titulo, ...valores }));
      } catch { alert('O navegador recusou a gravação. Os campos continuam disponíveis para cópia.'); return; }
      if (existente) form.remove();
      else form.reset();
      atualizar();
    };
    return form;
  }
  function texto(r) {
    const linhas = [nomes[r.tipo] + (r.codigo ? ' · ' + r.codigo + ' — ' + r.titulo : '')];
    for (const [k,nome] of Object.entries(campos[r.tipo])) linhas.push(nome + ': ' + r[k]);
    return linhas.join('\n');
  }
  function grupo(titulo) {
    const d = document.createElement('details');
    const s = document.createElement('summary');
    s.textContent = titulo;
    d.append(s);
    return d;
  }
  function montar(alvo, codigo = '', titulo = '') {
    alvo.replaceChildren();
    alvo.dataset.fonteEscrita = codigo;
    const tipos = codigo ? ['evidencia', 'ensaio'] : ['decisao','busca'];
    for (const tipo of tipos) {
      const d = grupo('Registrar ' + nomes[tipo].toLocaleLowerCase());
      d.append(formulario(tipo, codigo, titulo));
      alvo.append(d);
    }
    if (!codigo) {
      const filtros = document.createElement('div');
      filtros.className = 'pn-form';
      filtros.innerHTML = '<label>Entrega<select name="entrega"><option value="">Todas</option>' + opcoes(destinos) + '</select></label><label>Buscar manuscrito ou seção<input name="termo" type="search"></label>';
      const revisao = document.createElement('label');
      revisao.innerHTML = '<input type="checkbox" name="vencidas"> Ensaios a revisar até hoje';
      filtros.append(revisao);
      filtros.oninput = atualizar;
      alvo.append(filtros);
      const baixar = document.createElement('button');
      baixar.type = 'button';
      baixar.className = 'pn-btn';
      baixar.textContent = 'Baixar caderno completo (.md)';
      baixar.onclick = () => {
        const itens = registros();
        if (!itens.length) { alert('O caderno ainda está vazio.'); return; }
        const arquivo = new Blob([itens.map(texto).join('\n\n')], {type: 'text/markdown;charset=utf-8'});
        const link = document.createElement('a');
        link.href = URL.createObjectURL(arquivo);
        link.download = 'Caderno de escrita.md';
        link.click();
        setTimeout(() => URL.revokeObjectURL(link.href), 1000);
      };
      alvo.append(baixar);
    }
    const lista = document.createElement('div');
    lista.className = 'escrita-lista';
    alvo.append(lista);
    mostrar(alvo);
  }
  function mostrar(alvo) {
    const codigo = alvo.dataset.fonteEscrita;
    const destino = alvo.querySelector('[name=entrega]')?.value;
    const termo = alvo.querySelector('[name=termo]')?.value.trim().toLocaleLowerCase() || '';
    const lista = alvo.querySelector('.escrita-lista');
    const vencidas = alvo.querySelector('[name=vencidas]')?.checked;
    const itens = registros().filter(r => (!vencidas || (r.tipo === 'ensaio' && r.revisar <= dataLocal(new Date()))) && (!codigo || r.codigo === codigo) && (!destino || r.destino === destino) &&
      (!termo || [r.manuscrito,r.secao].some(v => v?.toLocaleLowerCase().includes(termo))));
    lista.replaceChildren();
    if (!itens.length) lista.textContent = 'Nenhum registro nesta seleção.';
    for (const r of itens) {
      const d = grupo([nomes[r.tipo],r.destino,r.manuscrito,r.secao,r.codigo,r.afirmacao || r.questao || r.base || r.pergunta,r.situacao,r.revisar].filter(Boolean).join(' · '));
      const p = document.createElement('p');
      p.style.whiteSpace = 'pre-wrap';
      p.textContent = texto(r);
      const editar = document.createElement('button');
      editar.type = 'button';
      editar.className = 'pn-btn';
      editar.textContent = 'Editar registro';
      editar.onclick = () => { if (!d.querySelector('form')) d.append(formulario(r.tipo,r.codigo,r.titulo,r)); };
      const excluir = editar.cloneNode(false);
      excluir.textContent = 'Excluir registro';
      excluir.onclick = () => {
        if (confirm('Excluir este registro do navegador?')) {
          localStorage.removeItem(prefixo + r.id);
          atualizar();
        }
      };
      d.append(p,editar,excluir);
      lista.append(d);
    }
  }
  function atualizar() {
    document.querySelectorAll('[data-fonte-escrita]').forEach(mostrar);
  }
  window.addEventListener('storage', e => { if (!e.key || e.key.startsWith(prefixo)) atualizar(); });
  window.pandoraEscrita = { montar, comEvidencias(md, codigo) {
    const itens = registros().filter(r => r.codigo === String(codigo) && r.tipo === 'evidencia');
    return itens.length ? md + '\n\n## Evidências para a escrita\n\n' + itens.map(texto).join('\n\n') + '\n' : md;
  }};
  montar(document.getElementById('cadernoEscrita'));
})();
