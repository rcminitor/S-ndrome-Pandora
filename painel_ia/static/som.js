// Som e voz do Tutor. Cada aparelho guarda a própria escolha.
(() => {
  const CHAVE = 'pandora_ia_som';
  const PADRAO = { som: true, voz: true };
  let escolhas = PADRAO;
  try { escolhas = { ...PADRAO, ...JSON.parse(localStorage.getItem(CHAVE) || '{}') }; } catch (e) { /* fica o padrão */ }

  // O navegador só deixa tocar e falar depois de um toque dele na página.
  let audio = null, vozLiberada = false;
  function destravar() {
    const Contexto = window.AudioContext || window.webkitAudioContext;
    if (!audio && Contexto) audio = new Contexto();
    if (audio && audio.state === 'suspended') audio.resume();
    if (!vozLiberada && window.speechSynthesis) {
      vozLiberada = true;
      speechSynthesis.speak(new SpeechSynthesisUtterance(''));      // o iPhone exige a primeira fala num toque
    }
  }
  document.addEventListener('pointerdown', destravar);
  document.addEventListener('keydown', destravar);

  // [frequência, instante em segundos]
  const TONS = { chamada: [[660, 0], [880, 0.18]], fim: [[880, 0], [660, 0.18], [523, 0.36]], ok: [[784, 0]] };

  function tocar(tipo) {
    if (!escolhas.som || !audio || audio.state !== 'running') return false;
    TONS[tipo].forEach(([hz, quando]) => {
      const nota = audio.createOscillator(), volume = audio.createGain(), t = audio.currentTime + quando;
      nota.frequency.value = hz;
      volume.gain.setValueAtTime(0, t);
      volume.gain.linearRampToValueAtTime(0.25, t + 0.02);
      volume.gain.exponentialRampToValueAtTime(0.001, t + 0.35);
      nota.connect(volume).connect(audio.destination);
      nota.start(t);
      nota.stop(t + 0.36);
    });
    return true;
  }

  // Só voz instalada no próprio aparelho: voz pela internet mandaria o texto dele para fora.
  function vozLocal() {
    const vozes = (window.speechSynthesis ? speechSynthesis.getVoices() : []).filter((v) => v.localService);
    return vozes.find((v) => /^pt[-_]br/i.test(v.lang)) || vozes.find((v) => /^pt/i.test(v.lang)) || null;
  }
  if (window.speechSynthesis) speechSynthesis.getVoices();      // começa a carregar a lista

  // `pedido` = ele apertou um botão de ouvir: fala mesmo com a voz dos avisos desligada.
  function falar(texto, { pedido = false, aoTerminar } = {}) {
    const voz = vozLocal();
    if (!(escolhas.voz || pedido) || !voz) return false;
    const frases = (String(texto).match(/[^.!?\n]+[.!?]*/g) || []).map((f) => f.trim()).filter(Boolean);
    speechSynthesis.cancel();
    frases.forEach((frase, i) => {
      const fala = new SpeechSynthesisUtterance(frase);
      fala.voice = voz;
      fala.lang = voz.lang;
      fala.rate = 0.95;
      if (i === frases.length - 1 && aoTerminar) fala.onend = aoTerminar;
      speechSynthesis.speak(fala);
    });
    return frases.length > 0;
  }

  window.Som = {
    tocar,
    falar,
    calar: () => window.speechSynthesis && speechSynthesis.cancel(),
    temVoz: () => !!vozLocal(),
    escolhas: () => ({ ...escolhas }),
    escolher(nova) {
      escolhas = { ...escolhas, ...nova };
      try { localStorage.setItem(CHAVE, JSON.stringify(escolhas)); } catch (e) { /* vale até fechar a página */ }
    },
  };
})();
