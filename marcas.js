/* Marcações de leitura ("li inteiro", "li uma parte"). Ficam no cofre, pelo Painel de Estudo do PC;
   sem ele, valem as últimas publicadas em dados_leituras.js. */
(function () {
  'use strict';

  const ROTULO_MARCA = { nao_lido: 'Não li', parte: 'Li uma parte', inteiro: 'Li inteiro' };
  let painelLigado = false;
  let painelVerificado = false;
  let marcasCofre = null; // nome do PDF (minúsculo, sem .pdf) -> {estado, paginas_lidas, data}; vem do painel do PC

  // Sem o painel: a última marcação publicada pelo próprio painel (dados_leituras.js, sem notas).
  const marcasPublicas = {};
  (Array.isArray(window.DADOS_LEITURAS) ? window.DADOS_LEITURAS : [])
    .filter((l) => l.eu_li)
    .sort((a, b) => String(a.eu_li).localeCompare(String(b.eu_li)))      // a mais recente prevalece
    .forEach((l) => {
      const m = { estado: l.eu_li_estado === 'parte' ? 'parte' : 'inteiro', paginas_lidas: l.eu_li_paginas || '', data: l.eu_li };
      if (l.pdf) marcasPublicas[String(l.pdf).toLowerCase()] = m;
      if (l.codigo) marcasPublicas[`#${l.codigo}`] = m;
    });

  const nomePdf = (item) => String(item.arquivo || '').split(/[\\/]/).pop().replace(/\.pdf$/i, '').toLowerCase();
  const basePainelLocal = () => window.PAINEL_LOCAL_URL || 'http://127.0.0.1:8765';
  const avisar = (msg, ms) => { if (typeof window.pandoraToast === 'function') window.pandoraToast(msg, ms); };
  const avisarMarcas = () => document.dispatchEvent(new CustomEvent('pandora:marcas'));

  function marcaDe(item) {
    const fonte = painelLigado && marcasCofre ? marcasCofre : marcasPublicas;
    // pelo nome do arquivo ou pelo código da fonte (uma cópia com outro nome é o mesmo artigo)
    const m = fonte[nomePdf(item)] || (item.codigo ? fonte[`#${item.codigo}`] : null);
    return m && ROTULO_MARCA[m.estado] ? m : { estado: 'nao_lido', paginas_lidas: '' };
  }

  async function marcar(item, estado, paginas) {
    if (!painelLigado) {
      avisar('Ligue o painel do PC para marcar: a marcação fica no cofre.');
      avisarMarcas();
      return false;
    }
    try {
      const r = await fetch(`${basePainelLocal()}/api/leitura/marcar`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ arquivo: item.arquivo, estado, paginas: paginas || '' }),
        targetAddressSpace: 'loopback',
      });
      const json = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(json.erro || `O painel respondeu ${r.status}.`);
      if (!marcasCofre) marcasCofre = {};
      // a marcação pode estar guardada pelo nome do arquivo e pelo código: as duas mudam juntas
      [nomePdf(item), item.codigo ? `#${item.codigo}` : ''].filter(Boolean).forEach((k) => {
        if (json.marca) marcasCofre[k] = json.marca;
        else delete marcasCofre[k];
      });
      return true;
    } catch (e) {
      avisar(`Não consegui gravar a marcação: ${e.message}`);
      return false;
    } finally {
      avisarMarcas();
    }
  }

  async function carregarMarcas() {
    try {
      const r = await fetch(`${basePainelLocal()}/api/leitura/marcas`, { signal: AbortSignal.timeout(3000), targetAddressSpace: 'loopback' });
      const json = r.ok ? await r.json() : null;
      marcasCofre = json && json.ok && json.marcas && typeof json.marcas === 'object' ? json.marcas : null;
    } catch (e) {
      marcasCofre = null;
    }
    if (!marcasCofre) avisar('Não consegui ler as suas marcações no cofre. A lista mostra as últimas publicadas no site.', 9000);
  }

  async function conectar(forcar) {
    if (painelVerificado && !forcar) return;
    painelVerificado = true;
    painelLigado = typeof window.painelLocalLigado === 'function' ? await window.painelLocalLigado() : false;
    if (painelLigado) await carregarMarcas(); else marcasCofre = null;
    avisarMarcas();
  }

  // Marcou no painel do PC, em outra aba? Ao voltar para cá a lista acompanha.
  document.addEventListener('visibilitychange', () => {
    if (!document.hidden && painelLigado) carregarMarcas().then(avisarMarcas);
  });

  window.pandoraLeitura = { marcaDe, marcar, ligado: () => painelLigado, conectar };
})();
