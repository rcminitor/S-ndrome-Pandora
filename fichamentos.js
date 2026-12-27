/* Aba "Fichamentos" e Editor Completo de Fichamentos:
   - Lê dados_fichamentos.js do cofre
   - Permite criar, editar e corrigir fichamentos diretamente no navegador
   - Persiste edições no localStorage (pandora_fich_*)
   - Suporta cópia de Markdown, download de arquivo .md e integração com o servidor local
*/
(function () {
  'use strict';

  const box = document.getElementById('fiConteudo');
  let baseLista = (window.DADOS_FICHAMENTOS || {}).fichamentos || [];
  const inventarioAtivo = () => window.PANDORA_ACERVO
    ? window.PANDORA_ACERVO.inventario()
    : (Array.isArray(window.DADOS_INVENTARIO) ? window.DADOS_INVENTARIO : []);
  const codigosNoAcervo = () => new Set(inventarioAtivo().map((a) => String(a.codigo)));

  const esc = (t) => String(t ?? '').replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
  const rot = (c) => (/^\d/.test(c) ? '#' + c : c);

  // Markdown do cofre → HTML com callouts do Obsidian
  function preparar(md) {
    if (!md) return '';
    md = md.replace(/\[\[([^\]|]+)\|([^\]]+)\]\]/g, '$2').replace(/\[\[([^\]]+)\]\]/g, (_, a) => a.split('/').pop());
    return md.replace(/^> \[!(\w+)\][ \t]*(.*)$/gm, (_, tipo, tit) => `> <span class="fi-callout-tit fi-${tipo.toLowerCase()}">${esc(tit || tipo)}</span>\n>`);
  }

  function renderHtml(md) {
    if (window.marked) return window.marked.parse(preparar(md));
    return '<pre style="white-space:pre-wrap">' + esc(md) + '</pre>';
  }

  window.pandoraMdHtml = renderHtml;   // as perguntas automáticas mostram a resposta do mesmo jeito

  // Obter lista consolidada (cofre + localStorage)
  function getConsolidatedFichamentos() {
    const ativos = codigosNoAcervo();
    const list = baseLista.filter((f) => ativos.has(String(f.codigo))).map((f) => {
      const localMd = localStorage.getItem('pandora_fich_' + f.codigo);
      if (localMd) {
        return { ...f, md: localMd, isEdited: true };
      }
      return { ...f, isEdited: false };
    });

    // Fichamentos criados inteiramente pelo usuário no localStorage
    for (let i = 0; i < localStorage.length; i++) {
      const k = localStorage.key(i);
      if (k && k.startsWith('pandora_fich_')) {
        const cod = k.replace('pandora_fich_', '');
        if (!ativos.has(String(cod))) continue;
        if (!list.some((x) => String(x.codigo) === String(cod))) {
          const rawMd = localStorage.getItem(k) || '';
          // Tentar extrair título da primeira linha ou frontmatter
          let tit = `Fichamento #${cod}`;
          const matchTit = rawMd.match(/^#\s*Fichamento\s*—\s*(.*)$/m);
          if (matchTit) tit = matchTit[1].trim();
          list.push({
            codigo: cod,
            titulo: tit,
            arquivo: `${cod} — Fichamento — ${tit.replace(/[\\/:*?"<>|]/g, '')}.md`,
            data: diaLocal(),
            paginas: '',
            nucleo: rawMd.includes('nucleo/1') ? '1' : (rawMd.includes('nucleo/2') ? '2' : ''),
            md: rawMd,
            isEdited: true,
            isUserCreated: true,
          });
        }
      }
    }

    return list;
  }

  // No site publicado a lista vem sem os textos, que são baixados na primeira vez que um é aberto.
  // Devolve null, com aviso, quando não deu para baixar: nunca abre um fichamento como se estivesse vazio.
  async function comTexto(f) {
    if (!f || f.md != null) return f;
    if (window.pandoraToast) window.pandoraToast('Baixando o texto do fichamento…');
    try {
      baseLista = (await window.pandoraBaixarTextos('DADOS_FICHAMENTOS')).fichamentos;
      return getConsolidatedFichamentos().find((x) => String(x.codigo) === String(f.codigo)) || null;
    } catch (erro) {
      alert(erro.message);
      return null;
    }
  }

  // Renderiza índice de cards
  function renderIndice() {
    if (!box) return;
    const lista = getConsolidatedFichamentos();
    const badge = document.getElementById('fiCount');
    if (badge) {
      badge.textContent = lista.length;
      badge.title = `${lista.length} fichamentos vinculados ao acervo`;
    }

    if (!lista.length) {
      box.innerHTML = `
        <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:18px; flex-wrap:wrap; gap:10px;">
          <p class="pn-muted" style="margin:0">Nenhum fichamento disponível ainda.</p>
          <button class="pn-btn pn-btn-primary" id="btnNovoFichamentoTop" type="button">➕ Fazer Novo Fichamento</button>
        </div>`;
      return;
    }

    const card = (f) => {
      return `
      <div class="pn-tile fi-card" style="display:flex; flex-direction:column; justify-content:space-between; text-align:left; cursor:pointer;" data-fi="${esc(f.arquivo)}">
        <div>
          <div style="display:flex; justify-content:space-between; align-items:flex-start; margin-bottom:6px;">
            <strong style="font-size:0.95rem; color:var(--text-main);">${esc(rot(f.codigo))} — ${esc(f.titulo)}</strong>
            ${f.isEdited ? '<span style="font-size:0.7rem; color:var(--accent); font-weight:700; background:rgba(236,72,153,0.1); padding:2px 6px; border-radius:4px; margin-left:6px; flex-shrink:0;">● Editado</span>' : ''}
          </div>
          <small class="pn-muted" style="display:block; margin-bottom:12px;">
            ${f.nucleo ? 'Núcleo ' + esc(f.nucleo) + ' · ' : ''}${f.paginas ? esc(f.paginas) + ' págs. · ' : ''}${f.data ? 'fichado em ' + esc(f.data.split('-').reverse().join('/')) : ''}
          </small>
        </div>
        <div style="display:flex; gap:6px; margin-top:8px;">
          <button class="pn-btn pn-btn-sm" type="button" data-fi-ler="${esc(f.arquivo)}">Ler</button>
          <button class="pn-btn pn-btn-sm" type="button" data-fi-edit="${esc(f.codigo)}" style="background:var(--blue-surface); color:var(--blue-soft);">Editar</button>
        </div>
      </div>`;
    };

    box.innerHTML = `
      <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:18px; flex-wrap:wrap; gap:12px;">
        <div>
          <p style="margin:0; font-size:0.95rem;">
            <strong>${lista.length} fichamentos disponíveis.</strong> Todos vinculados a fontes com PDF válido no acervo.
            <small class="pn-muted" style="display:block">Edições feitas no navegador são salvas automaticamente no localStorage e podem ser baixadas em .md para o cofre.</small>
          </p>
        </div>
        <button class="pn-btn pn-btn-primary" id="btnNovoFichamentoTop" type="button">➕ Fazer Novo Fichamento</button>
      </div>
      <div class="pn-grid-3">${lista.map(card).join('')}</div>`;
  }

  // Renderiza leitura do fichamento
  async function abrir(arquivo) {
    if (!box) return;
    const lista = getConsolidatedFichamentos();
    const f = await comTexto(lista.find((x) => x.arquivo === arquivo));
    if (!f) return renderIndice();

    box.innerHTML = `
      <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:16px; flex-wrap:wrap; gap:10px;">
        <button class="pn-btn" type="button" id="fiVoltar">← Todos os fichamentos</button>
        <div style="display:flex; gap:8px; align-items:center;">
          ${f.isEdited ? '<span style="font-size:0.75rem; color:var(--accent); font-weight:700;">● Editado localmente</span>' : ''}
          <button class="pn-btn pn-btn-primary" type="button" id="fiEditarAtual" data-codigo="${esc(f.codigo)}">✏️ Editar Fichamento</button>
          <button class="pn-btn" type="button" id="fiCopiarAtual" data-codigo="${esc(f.codigo)}">📋 Copiar</button>
          <button class="pn-btn" type="button" id="fiBaixarAtual" data-codigo="${esc(f.codigo)}" data-arquivo="${esc(f.arquivo)}">⬇️ Baixar .md</button>
        </div>
      </div>
      <details class="content-card escrita-bloco"><summary>Evidências e ensaio de banca desta fonte</summary><div id="escritaLeitura"></div></details>
      <article class="content-card fi-texto">${renderHtml(f.md)}</article>`;

    window.pandoraEscrita.montar(document.getElementById('escritaLeitura'), String(f.codigo), f.titulo);
    box.scrollIntoView({ behavior: 'smooth', block: 'start' });

    // Botões da barra de leitura
    document.getElementById('fiEditarAtual').onclick = () => window.abrirEditorFichamento(f.codigo, f.titulo);
    document.getElementById('fiCopiarAtual').onclick = (e) => {
      navigator.clipboard.writeText(window.pandoraEscrita.comEvidencias(f.md, f.codigo)).then(() => {
        const btn = e.target;
        const old = btn.textContent;
        btn.textContent = 'Copiado!';
        setTimeout(() => { btn.textContent = old; }, 2000);
      });
    };
    document.getElementById('fiBaixarAtual').onclick = () => baixarArquivoMd(f.arquivo, window.pandoraEscrita.comEvidencias(f.md, f.codigo));
  }

  // Função utilitária para download de .md
  function baixarArquivoMd(nomeArquivo, conteudo) {
    const blob = new Blob([conteudo], { type: 'text/markdown;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = nomeArquivo.endsWith('.md') ? nomeArquivo : nomeArquivo + '.md';
    document.body.appendChild(a);
    a.click();
    setTimeout(() => {
      document.body.removeChild(a);
      URL.revokeObjectURL(url);
    }, 150);
  }

  // Data daqui, e não a de Greenwich: depois das 21h em Fortaleza lá já é o dia seguinte.
  function diaLocal(d = new Date()) {
    return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
  }

  // Gera template padrão para um artigo
  function gerarTemplateFichamento(artigo) {
    const hoje = new Date();
    const hojeISO = diaLocal(hoje);
    const hojeBR = hoje.toLocaleDateString('pt-BR');
    const cod = artigo.codigo || '00';
    const tit = artigo.titulo || 'Título do Artigo';
    // Fonte da metodologia ou ainda sem núcleo não recebe a etiqueta de nenhum dos dois.
    const nucleo = /^n[uú]cleo ([12])\b/i.exec(artigo.nucleo || '');
    const nucleoTag = nucleo ? `\n  - nucleo/${nucleo[1]}` : '';
    const ref = artigo.referencia && artigo.referencia !== 'NAO CONFIRMADO' ? artigo.referencia : '[Inserir referência ABNT conferida]';

    return `---
tipo: fichamento
codigo: "${cod}"
fonte: "${tit}"
data_do_fichamento: ${hojeISO}
paginas_lidas: ""
tags:
  - fichamento${nucleoTag}
---

# Fichamento — ${tit}

**Fonte:** [[Fontes/${cod} ${tit.slice(0, 35)}]] · **Código na triagem:** ${cod} · **Lido em:** ${hojeBR}

> [!warning] Regra do acervo
> Nenhum número, página, resultado ou referência entra aqui sem estar aberto no PDF. O que for leitura minha vai marcado como tal.

## 1. Referência (ABNT) — conferida no artigo

> ${ref}

*Procedência:* ✔️ **confirmada na fonte** · 🟡 **parcialmente confirmada** · ⚠️ **A CONFERIR no artigo**

## 2. Problema e objetivo declarados pelo autor

${artigo.porQueLer && artigo.porQueLer !== 'NÃO CONFIRMADO' ? artigo.porQueLer : ''}

## 3. Método

- Delineamento: ${artigo.tipoEstudo && artigo.tipoEstudo !== 'NÃO CONFIRMADO' ? artigo.tipoEstudo : ''}
- Amostra (n, espécie, procedência):
- Desfechos medidos:
- Análise:

## 4. Resultados — com página

| Achado | Valor | Página |
|---|---|---|
|  |  |  |

## 5. Conclusão dos autores

> 

## 6. Citações diretas que quero usar

> [!quote] p. 
> 

## 7. Limitações apontadas pelos próprios autores

${artigo.cautelas && artigo.cautelas !== 'NÃO CONFIRMADO' ? artigo.cautelas : ''}

## 8. Minha leitura

> [!note] Interpretação minha — não está no artigo
> 

## 9. Onde entra na tese

- Núcleo: ${artigo.nucleo || 'Núcleo 1 / Núcleo 2'}
- Seção: 
- Argumento que sustenta: ${artigo.comoUsar && artigo.comoUsar !== 'NÃO CONFIRMADO' ? artigo.comoUsar : ''}

## 10. A conferir / pendências

- [ ] 

## 11. Fontes citadas por este artigo que preciso buscar

- 
`;
  }

  // --------------------------------------------------------------------------
  // Editor Modal de Fichamentos
  // --------------------------------------------------------------------------
  let editorCodigoAtual = null;
  let editorArquivoAtual = null;
  let modoEditor = 'editor'; // 'editor' ou 'preview'

  window.abrirEditorFichamento = async function (codigo, tituloOpt, artigoOpt) {
    if (!codigosNoAcervo().has(String(codigo))) {
      alert('Este código não pertence ao acervo publicado. Sem PDF válido, não é possível criar ou editar um fichamento.');
      return;
    }
    const lista = getConsolidatedFichamentos();
    const naLista = lista.find((x) => String(x.codigo) === String(codigo));
    const f = await comTexto(naLista);
    if (naLista && !f) return;
    let artigo = artigoOpt;

    if (!artigo) {
      artigo = inventarioAtivo().find((x) => String(x.codigo) === String(codigo));
    }

    editorCodigoAtual = String(codigo);
    const titulo = tituloOpt || (artigo && artigo.titulo) || (f && f.titulo) || `Artigo #${codigo}`;
    editorArquivoAtual = (f && f.arquivo) || `${codigo} — Fichamento — ${titulo.replace(/[\\/:*?"<>|]/g, '').slice(0, 45)}.md`;

    // Carregar conteúdo
    let conteudoMd = '';
    const localMd = localStorage.getItem('pandora_fich_' + codigo);
    if (localMd) {
      conteudoMd = localMd;
    } else if (f && f.md) {
      conteudoMd = f.md;
    } else if (artigo) {
      conteudoMd = gerarTemplateFichamento(artigo);
    } else {
      conteudoMd = gerarTemplateFichamento({ codigo, titulo });
    }

    // Configurar modal
    const modal = document.getElementById('modalFichamento');
    const badge = document.getElementById('fichModalBadge');
    const tituloEl = document.getElementById('fichModalTitulo');
    const textarea = document.getElementById('fichEditorTextarea');
    const statusEl = document.getElementById('fichEditorStatus');
    const btnRestaurar = document.getElementById('btnFichRestaurar');

    document.getElementById('escritaModal').open = false;
    window.pandoraEscrita.montar(document.getElementById('escritaFonte'), String(codigo), titulo);
    if (badge) badge.textContent = `#${codigo}`;
    if (tituloEl) tituloEl.textContent = `Fichamento — ${titulo}`;
    if (textarea) textarea.value = conteudoMd;

    // Verificar se tem original no cofre para permitir restaurar
    const temOriginalNoCofre = baseLista.some((x) => String(x.codigo) === String(codigo));
    if (btnRestaurar) {
      btnRestaurar.style.display = localMd && temOriginalNoCofre ? 'inline-flex' : 'none';
    }

    if (statusEl) {
      statusEl.textContent = localMd ? '● Editado localmente' : (f ? '✔️ Original do acervo' : '➕ Novo fichamento');
      statusEl.style.color = localMd ? 'var(--accent)' : 'var(--text-muted)';
    }

    // Resetar para modo editor
    setModoEditor('editor');

    // Abrir modal
    if (window.abrirModal) {
      window.abrirModal('modalFichamento');
    } else {
      modal.hidden = false;
      modal.classList.add('open');
    }
  };

  function setModoEditor(modo) {
    modoEditor = modo;
    const paneEdit = document.getElementById('paneFichEditor');
    const panePrev = document.getElementById('paneFichPreview');
    const btnToggle = document.getElementById('btnFichToggleModo');
    const textarea = document.getElementById('fichEditorTextarea');
    const prevHtml = document.getElementById('fichEditorPreviewHtml');

    if (modo === 'preview') {
      if (prevHtml && textarea) prevHtml.innerHTML = renderHtml(textarea.value);
      if (paneEdit) paneEdit.style.display = 'none';
      if (panePrev) panePrev.style.display = 'block';
      if (btnToggle) btnToggle.textContent = '✏️ Voltar ao Editor';
    } else {
      if (paneEdit) paneEdit.style.display = 'block';
      if (panePrev) panePrev.style.display = 'none';
      if (btnToggle) btnToggle.textContent = '👁️ Alternar Prévia / Editor';
    }
  }

  // Inicializar eventos do modal editor
  function initEditorEvents() {
    const btnSalvar = document.getElementById('btnFichSalvar');
    const btnToggle = document.getElementById('btnFichToggleModo');
    const btnCopiar = document.getElementById('btnFichCopiar');
    const btnBaixar = document.getElementById('btnFichBaixar');
    const btnRestaurar = document.getElementById('btnFichRestaurar');
    const textarea = document.getElementById('fichEditorTextarea');
    const statusEl = document.getElementById('fichEditorStatus');

    if (btnToggle) {
      btnToggle.onclick = () => {
        setModoEditor(modoEditor === 'editor' ? 'preview' : 'editor');
      };
    }

    if (btnCopiar && textarea) {
      btnCopiar.onclick = () => {
        navigator.clipboard.writeText(window.pandoraEscrita.comEvidencias(textarea.value, editorCodigoAtual)).then(() => {
          const old = btnCopiar.textContent;
          btnCopiar.textContent = 'Copiado!';
          setTimeout(() => { btnCopiar.textContent = old; }, 2000);
        });
      };
    }

    if (btnBaixar && textarea) {
      btnBaixar.onclick = () => {
        baixarArquivoMd(editorArquivoAtual || `${editorCodigoAtual} — Fichamento.md`, window.pandoraEscrita.comEvidencias(textarea.value, editorCodigoAtual));
      };
    }

    if (btnSalvar && textarea) {
      btnSalvar.onclick = () => {
        if (!editorCodigoAtual) return;
        try {
          localStorage.setItem('pandora_fich_' + editorCodigoAtual, textarea.value);
        } catch (e) {
          if (statusEl) {
            statusEl.textContent = '⚠ NÃO salvo: o navegador recusou (sem espaço ou em modo privado). Use "Baixar .md" para não perder o texto.';
            statusEl.style.color = '#b91c1c';
          }
          return;
        }
        // O fichamento oficial é a nota do cofre, que se edita no Obsidian; aqui fica só um rascunho.
        if (statusEl) {
          statusEl.textContent = '● Salvo só neste navegador. O cofre não mudou: para valer lá, use "Baixar .md" ou edite no Obsidian.';
          statusEl.style.color = 'var(--accent)';
        }

        // Atualizar lista e drawer
        renderIndice();
        if (window.renderArticles) window.renderArticles();
        // drawerArticle é um "let" do app.js: existe na página, mas não em window.
        const aberta = typeof drawerArticle !== 'undefined' ? drawerArticle : null;
        if (aberta && String(aberta.codigo) === String(editorCodigoAtual) && window.renderDrawerView) window.renderDrawerView(aberta);

        const oldBtn = btnSalvar.textContent;
        btnSalvar.textContent = '✓ Salvo no navegador';
        setTimeout(() => { btnSalvar.textContent = oldBtn; }, 2000);
      };
    }

    if (btnRestaurar) {
      btnRestaurar.onclick = async () => {
        if (!editorCodigoAtual) return;
        if (confirm('Deseja descartar as alterações locais e restaurar a versão original do cofre?')) {
          // O rascunho só é apagado depois que o original do cofre está na mão.
          const doCofre = () => baseLista.find((x) => String(x.codigo) === String(editorCodigoAtual));
          if (!(await comTexto(doCofre()))) return;
          localStorage.removeItem('pandora_fich_' + editorCodigoAtual);
          if (textarea) textarea.value = doCofre().md;
          btnRestaurar.style.display = 'none';
          if (statusEl) {
            statusEl.textContent = '✔️ Original do acervo restaurado';
            statusEl.style.color = 'var(--text-muted)';
          }
          renderIndice();
        }
      };
    }
  }

  // Abrir diretamente por código (vindo do drawer)
  window.abrirFichamentoPorCodigo = function (codigo) {
    const lista = getConsolidatedFichamentos();
    const f = lista.find((x) => String(x.codigo) === String(codigo));
    if (f) {
      abrir(f.arquivo);
    } else {
      window.abrirEditorFichamento(codigo);
    }
  };

  // Delegar cliques no box de fichamentos
  if (box) {
    box.addEventListener('click', (e) => {
      const card = e.target.closest('[data-fi]');
      const btnLer = e.target.closest('[data-fi-ler]');
      const btnEdit = e.target.closest('[data-fi-edit]');
      const btnNovo = e.target.closest('#btnNovoFichamentoTop');

      if (btnEdit) {
        e.stopPropagation();
        window.abrirEditorFichamento(btnEdit.dataset.fiEdit);
        return;
      }

      if (btnLer) {
        e.stopPropagation();
        abrir(btnLer.dataset.fiLer);
        return;
      }

      if (card) {
        abrir(card.dataset.fi);
        return;
      }

      if (btnNovo) {
        // Modal de seleção de artigo ou criar avulso
        const cod = prompt('Digite o código da fonte para fichar (ex: 26, 32, N01):');
        if (cod) {
          const codigo = cod.trim().replace(/^#/, '');
          if (!codigosNoAcervo().has(codigo)) {
            alert('Código fora do acervo publicado. Adicione primeiro um PDF válido à fonte.');
          } else {
            window.abrirEditorFichamento(codigo);
          }
        }
        return;
      }

      if (e.target.id === 'fiVoltar') renderIndice();
    });
  }

  initEditorEvents();
  renderIndice();
})();
