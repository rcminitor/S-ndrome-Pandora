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
  const pendentes = new Map();
  // Fonte que o Tutor indicou e ele ainda não conferiu no PDF: não vai para o cofre nem para o fichamento.
  const MARCA = 'NÃO CONFIRMADO';
  const aConferir = r => r.tipo === 'evidencia' && r.afirmacao.startsWith(MARCA);
  function estadoCofre(r) {
    if (aConferir(r)) return 'A conferir: veja a página no PDF e troque a afirmação pelas suas palavras. Só depois ela vai para o cofre.';
    if (r.cofreSalvo) return 'Salvo no cofre · ' + r.notaCofre;
    return r.erroCofre || 'Salvo no navegador · aguardando o cofre';
  }
  function mostrarEstado(r) {
    document.querySelectorAll('[data-estado-cofre]').forEach(el => {
      if (el.dataset.estadoCofre === r.id) el.textContent = estadoCofre(r);
    });
  }
  async function enviar(id) {
    const chave = prefixo + id;
    for (;;) {
      const bruto = localStorage.getItem(chave);
      if (!bruto) return;
      const r = JSON.parse(bruto);
      if (r.cofreSalvo || r.tipo !== 'evidencia' || aConferir(r)) return;
      let resultado;
      let erro = '';
      try {
        const url = (window.PAINEL_LOCAL_URL || 'http://127.0.0.1:8765') + '/api/escrita/evidencia';
        const resposta = await fetch(url, { method: 'POST', headers: {'Content-Type':'application/json'},
          body: JSON.stringify({...r, versao:r.versaoCofre || ''}), signal: AbortSignal.timeout(15000) });
        resultado = await resposta.json();
        if (!resposta.ok || !resultado.ok || !resultado.versao) throw new Error(resultado.erro || 'Gravação não confirmada.');
      } catch (e) {
        erro = 'Pendente no cofre · ' + (e instanceof TypeError || e.name === 'TimeoutError' || e instanceof SyntaxError
          ? 'Conecte o Painel de Estudo e tente novamente.' : e.message);
        resultado = null;
      }
      const depois = localStorage.getItem(chave);
      if (!depois) return;
      const atual = JSON.parse(depois);
      if (depois !== bruto && atual.cofreSalvo) return;
      if (resultado) {
        atual.versaoCofre = resultado.versao;
        atual.notaCofre = resultado.nota;
      }
      atual.cofreSalvo = Boolean(resultado) && bruto === depois;
      atual.erroCofre = erro;
      localStorage.setItem(chave, JSON.stringify(atual));
      mostrarEstado(atual);
      if (erro || atual.cofreSalvo) return;
    }
  }
  function sincronizar(id) {
    if (!pendentes.has(id)) pendentes.set(id, enviar(id).finally(() => pendentes.delete(id)));
    return pendentes.get(id);
  }
  async function sincronizarPendentes() {
    for (const r of registros().filter(r => r.tipo === 'evidencia' && !r.cofreSalvo)) await sincronizar(r.id);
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
      if (tipo === 'evidencia' && campo === 'destino') input.querySelectorAll('option').forEach(op => { op.defaultSelected = op.value === 'Artigo 3'; });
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
      const atual = existente && JSON.parse(localStorage.getItem(prefixo + id));
      if (existente && (!atual || Object.keys(campos[tipo]).some(k => atual[k] !== existente[k]))) {
        alert('Este registro mudou durante a edição. Reabra o registro para conferir.');
        return;
      }
      try {
        localStorage.setItem(prefixo + id, JSON.stringify({ ...atual, id, tipo, codigo, titulo, ...valores, ...(tipo === 'evidencia' ? {cofreSalvo:false, erroCofre:''} : {}) }));
      } catch { alert('O navegador recusou a gravação. Os campos continuam disponíveis para cópia.'); return; }
      if (existente) form.remove();
      else form.reset();
      atualizar();
      if (tipo === 'evidencia') sincronizar(id);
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
  // soEvidencias: na aba Estudo, só o registro (em Ler) e a lista (em Escrever) das evidências.
  function montar(alvo, codigo = '', titulo = '', soEvidencias = false) {
    alvo.replaceChildren();
    alvo.dataset.fonteEscrita = codigo;
    alvo.toggleAttribute('data-so-evidencias', soEvidencias);
    const tipos = soEvidencias ? (codigo ? ['evidencia'] : []) : codigo ? ['evidencia', 'ensaio'] : ['decisao','busca'];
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
      if (!soEvidencias) filtros.append(revisao);
      filtros.oninput = atualizar;
      alvo.append(filtros);
    }
    if (!codigo && !soEvidencias) {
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
  // Os registros que passam pelos filtros da tela.
  function filtrados(alvo) {
    const codigo = alvo.dataset.fonteEscrita;
    const doBloco = alvo.dataset.codigos ? alvo.dataset.codigos.split(',') : null;
    const destino = alvo.querySelector('[name=entrega]')?.value;
    const termo = alvo.querySelector('[name=termo]')?.value.trim().toLocaleLowerCase() || '';
    const vencidas = alvo.querySelector('[name=vencidas]')?.checked;
    const soEvidencias = alvo.hasAttribute('data-so-evidencias');
    return registros().filter(r => (!soEvidencias || r.tipo === 'evidencia') && (!vencidas || (r.tipo === 'ensaio' && r.revisar <= dataLocal(new Date()))) && (!codigo || r.codigo === codigo) && (!doBloco || doBloco.includes(r.codigo) || r.tema === alvo.dataset.tema) && (!destino || r.destino === destino) &&
      (!termo || [r.manuscrito,r.secao].some(v => v?.toLocaleLowerCase().includes(termo))));
  }
  function mostrar(alvo) {
    const codigo = alvo.dataset.fonteEscrita;
    const soEvidencias = alvo.hasAttribute('data-so-evidencias');
    const lista = alvo.querySelector('.escrita-lista');
    const itens = filtrados(alvo);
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
      if (r.tipo === 'evidencia') {
        const estado = document.createElement('p');
        estado.dataset.estadoCofre = r.id;
        estado.setAttribute('role','status');
        estado.textContent = estadoCofre(r);
        const enviarAgora = document.createElement('button');
        enviarAgora.type = 'button';
        enviarAgora.className = 'pn-btn';
        enviarAgora.textContent = 'Sincronizar com o cofre';
        enviarAgora.onclick = () => sincronizar(r.id);
        d.append(estado);
        if (!aConferir(r)) d.append(enviarAgora);
        const fonte = soEvidencias && !codigo && window.pandoraFoco?.achar(r.codigo);
        if (fonte) {
          const pdf = enviarAgora.cloneNode(false);
          const pagina = /^p\. (\d+) do PDF$/.exec(r.local);
          pdf.textContent = 'Abrir o PDF ↗';
          pdf.onclick = async () => window.open(await window.painelLocalLigado() ? window.cofreUrl(fonte.arquivo) + (pagina ? '#page=' + pagina[1] : '') : window.linkPublicoDoPdf(fonte.arquivo).url, '_blank', 'noopener');
          d.append(pdf);
        }
      }
      lista.append(d);
    }
  }
  function atualizar() {
    document.querySelectorAll('[data-fonte-escrita]').forEach(mostrar);
  }
  window.addEventListener('storage', e => { if (!e.key || e.key.startsWith(prefixo)) atualizar(); });
  window.pandoraEscrita = { montar, visiveis: alvo => filtrados(alvo).map(texto),
    // Só as fontes do bloco de estudo escolhido; lista vazia mostra todas.
    limitar(alvo, codigos, tema = '') { Object.assign(alvo.dataset, { codigos: codigos.join(','), tema }); mostrar(alvo); },
    // Fontes escolhidas pelo filtro do Tutor ({ codigo, titulo, pagina, motivo }), uma vez cada. Devolve quantas entraram.
    acrescentar(fontes, tema, secao) {
      const ja = new Set(registros().filter(r => r.tema === tema).map(r => r.codigo + r.local));
      const novas = fontes.map(f => ({ ...f, local: `p. ${f.pagina} do PDF` })).filter(f => !ja.has(f.codigo + f.local));
      try {
        for (const { codigo, titulo, local, motivo } of novas) {
          const id = crypto.randomUUID();
          localStorage.setItem(prefixo + id, JSON.stringify({ id, tipo: 'evidencia', codigo, titulo, tema, secao, local,
            afirmacao: `${MARCA}. O Tutor indicou esta página: ${motivo}`, limite: MARCA, destino: 'Artigo 3', manuscrito: '', cofreSalvo: false, erroCofre: '' }));
        }
      } catch { alert('O navegador recusou a gravação. Confira a lista de evidências.'); }
      atualizar();
      return novas.length;
    },
    comEvidencias(md, codigo) {
    const itens = registros().filter(r => r.codigo === String(codigo) && r.tipo === 'evidencia' && !aConferir(r));
    return itens.length ? md + '\n\n## Evidências para a escrita\n\n' + itens.map(texto).join('\n\n') + '\n' : md;
  }};
  montar(document.getElementById('cadernoEscrita'));
  window.addEventListener('online', sincronizarPendentes);
  sincronizarPendentes();
})();
