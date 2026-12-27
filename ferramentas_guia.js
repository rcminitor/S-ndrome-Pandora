/* ==========================================================================
   Guia Prático de Ferramentas de Apoio (aba Estudo com agentes)
   Transforma os infográficos de Ferramentas, Ferramentas de Apoio e Mendeley
   em um guia acionável ligado às etapas reais da tese e ao Tutor (porta 8000).
   ========================================================================== */
(function () {
  'use strict';

  const box = document.getElementById('ferramentasConteudo');
  if (!box) return;

  const URL_IA = 'http://127.0.0.1:8000';

  const esc = (t) => String(t ?? '').replace(/[&<>"']/g, (c) => ({
    '&': '&amp;',
    '<': '&lt;',
    '>': '&gt;',
    '"': '&quot;',
    "'": '&#39;',
  }[c]));

  const norm = (s) => String(s || '')
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .toLowerCase();

  function avisar(msg) {
    if (typeof window.pandoraToast === 'function') window.pandoraToast(msg);
  }

  const FLUXO = [
    { num: 1, id: 'busca', titulo: 'Buscar artigos', sub: 'PubMed, Scopus, WoS, IEEE' },
    { num: 2, id: 'triagem', titulo: 'Triar e explorar', sub: 'Rayyan, Scite, ResearchRabbit' },
    { num: 3, id: 'referencias', titulo: 'Organizar e ler', sub: 'Mendeley, Zotero, Cofre' },
    { num: 4, id: 'escrita', titulo: 'Escrever (ABNT/Elsevier)', sub: 'Overleaf + abntex2 / Word' },
    { num: 5, id: 'ia_apoio', titulo: 'Estudar com IA', sub: 'NotebookLM, Elicit, Tutor GPU' },
    { num: 6, id: 'dados_codigo', titulo: 'Analisar dados e IA', sub: 'Python, PyTorch, GitHub' },
    { num: 7, id: 'figuras', titulo: 'Figuras e diagramas', sub: 'BioRender, draw.io, Canva' },
    { num: 8, id: 'publicacao', titulo: 'Revisar e publicar', sub: 'Tutor, ORCID, Journals A1' },
  ];

  // Divisão por parte da tese (pedida em 27/12/2026). Mesmo texto de PARTES_TESE em tutor_ferramentas.py.
  const PARTES = [
    { parte: 'Resumo', rotulo: 'Paperpal', funcao: 'Revisar a linguagem depois que o texto estiver estável. Só correção, sem as funções que escrevem. A página oficial só confirma inglês (serve ao Abstract); para o resumo em português, use a skill revisao-portugues-abnt no Claude.' },
    { parte: 'Introdução', rotulo: 'Perplexity', funcao: 'Contextualizar o tema com fontes atuais. Nada entra sem abrir o PDF.' },
    { parte: 'Fundamentação teórica', rotulo: 'Litmaps + NotebookLM', funcao: 'Mapear a literatura pela rede de citações (Litmaps) e estudar os PDFs escolhidos (NotebookLM).' },
    { parte: 'Metodologia', rotulo: 'Elicit', funcao: 'Achar métodos de estudos parecidos e montar tabela. Conferir cada célula no PDF.' },
    { parte: 'Resultados e análise', rotulo: 'scite (pago)', funcao: 'Ver se outros estudos apoiam ou contestam o artigo citado. Ele não confere a sua frase: para isso, use a skill auditoria-de-citacoes no Claude.' },
    { parte: 'Discussão', rotulo: 'Claude', funcao: 'Levantar objeções e perguntas para você responder. A interpretação dos resultados e o texto são seus.' },
    { parte: 'Referências', rotulo: 'Zotero', funcao: 'Organizar e formatar as referências.' },
  ];

  const MOMENTOS = [
    { id: 'todos', rotulo: 'Todas as etapas' },
    { id: 'revisao_sistematica', rotulo: 'Revisão Sistemática (PRISMA)' },
    { id: 'referencias_pdfs', rotulo: 'PDFs e Referências (Mendeley/Zotero)' },
    { id: 'leitura_ia', rotulo: 'Estudo e Evidências com IA' },
    { id: 'escrita_abnt', rotulo: 'Escrita (Qualificação / Artigos)' },
    { id: 'dados_codigo', rotulo: 'Artigo 3 (US) / Dados / Código' },
    { id: 'figuras_slides', rotulo: 'Figuras, Fluxogramas e Slides' },
    { id: 'controle', rotulo: 'Controle e Backup' },
    { id: 'publicacao', rotulo: 'Submissão e Divulgação' },
  ];

  const FERRAMENTAS = [
    {
      id: 'mendeley',
      nome: 'Mendeley',
      etapa: 'referencias',
      etapaNome: 'Organização e referências',
      momentos: ['revisao_sistematica', 'referencias_pdfs', 'escrita_abnt'],
      resumo: 'Gerenciador gratuito de referências e PDFs com Web Importer, leitura/anotação, Mendeley Cite (Word) e exportação BibTeX/RIS.',
      quandoUsar: 'Desde a captura de artigos até a escrita da qualificação e dos artigos, para citar automaticamente no Word (ABNT/Elsevier) ou exportar .bib para o Overleaf.',
      quandoNaoUsar: 'Não substitui o cofre Obsidian como base oficial dos seus 195 fichamentos; use-o como biblioteca de captura, citação e exportação .bib.',
      passos: [
        'Instale Mendeley Reference Manager, Web Importer (navegador) e Mendeley Cite (Word).',
        'Crie Collections por eixo da tese (01_Fisiopatologia, 02_Estresse_e_Eixo_HPA, 06_Machine_Learning, 10_IoT_e_Sensores, 11_Artigos_Fundamentais).',
        'Importe artigos pelo Web Importer ou arrastando PDFs / .ris / .bib e rode Tools > Check for Duplicates.',
        'No Word, cite por Referências > Mendeley Cite e gere a bibliografia com Insert Bibliography; no Overleaf, exporte em BibTeX (.bib).',
      ],
      noPandora: 'Dialoga com export_limpo.bib e txt/referencias_us_segmentacao_2026.bib do cofre.',
      integridade: 'Confira autores, ano, DOI e páginas no PDF original antes de fechar a bibliografia (CAPES 494/2026, art. 30, IV).',
      infografico: 'Imagens/Ferramentas-e-Metodo/Mendeley.jpeg',
      perguntaTutor: 'Como configurar e usar o Mendeley passo a passo junto com meu cofre Obsidian, Word e Overleaf?',
    },
    {
      id: 'zotero',
      gratis: 'Você já tem.',
      nome: 'Zotero (+ Zotero Notes)',
      etapa: 'referencias',
      etapaNome: 'Organização e referências',
      momentos: ['revisao_sistematica', 'referencias_pdfs', 'escrita_abnt'],
      resumo: 'Gerenciador aberto de referências, PDFs e notas vinculadas, com integração forte a Overleaf (BibTeX), Word e LibreOffice.',
      quandoUsar: 'Se preferir um gerenciador aberto focado em fluxo LaTeX/Overleaf e notas vinculadas às referências.',
      quandoNaoUsar: 'Evite duplicar biblioteca usando Mendeley e Zotero ao mesmo tempo: escolha um principal.',
      passos: [
        'Instale o Zotero Desktop e o Zotero Connector no navegador.',
        'Separe coleções por entrega (Qualificação, Artigo 1, Artigo 2, Artigo 3, PRISMA).',
        'Exporte a coleção em BibTeX para o Overleaf e valide os metadados no PDF original.',
      ],
      noPandora: 'Integra bem com os arquivos .bib do cofre e templates Elsevier no Overleaf.',
      integridade: 'Valide sempre DOI, volume e páginas no PDF original antes de citar.',
      infografico: 'Imagens/Ferramentas-e-Metodo/Ferramentas de Apoio.jpeg',
      perguntaTutor: 'Quando vale usar Zotero em vez de Mendeley na minha tese e como integrar com Overleaf?',
    },
    {
      id: 'rayyan',
      nome: 'Rayyan',
      etapa: 'triagem',
      etapaNome: 'Triagem e revisão sistemática',
      momentos: ['revisao_sistematica'],
      resumo: 'Plataforma colaborativa para triagem de títulos e resumos em revisões sistemáticas, com inclusão/exclusão e relatórios PRISMA.',
      quandoUsar: 'Logo após exportar as buscas de PubMed, Scopus, Web of Science e SciELO na Frente 3 (Revisão Sistemática PRISMA 2020).',
      quandoNaoUsar: 'Não é lugar de fichamento detalhado de texto completo; os artigos incluídos vão para o cofre.',
      passos: [
        'Exporte os resultados brutos (RIS/NBIB/BibTeX) de PubMed, Scopus, Web of Science e SciELO.',
        'Importe tudo em uma revisão no Rayyan e deduplicação (registrando os números exatos para o PRISMA).',
        'Aplique inclusão/exclusão por título e resumo com motivos padronizados e exporte o relatório final.',
      ],
      noPandora: 'Conecta à busca PubMed já recuperada em Leitura/Buscas/PubMed/ e prepara a triagem quando Scopus/WoS/SciELO forem rodadas.',
      integridade: 'Guarde a string, a data de cada busca e o relatório do Rayyan para auditabilidade PRISMA 2020.',
      infografico: 'Imagens/Ferramentas-e-Metodo/Ferramentas de Apoio.jpeg',
      perguntaTutor: 'Como conduzir a triagem da minha Revisão Sistemática PRISMA 2020 usando o Rayyan passo a passo?',
    },
    {
      id: 'scite',
      gratis: 'NÃO tem plano grátis (consulta em 27/12/2026): só teste de 7 dias, que vira assinatura cobrada se não for cancelado. Basic: US$ 20 por mês ou US$ 144 por ano.',
      nome: 'Scite.ai',
      etapa: 'triagem',
      etapaNome: 'Avaliação de citações',
      momentos: ['revisao_sistematica', 'leitura_ia', 'escrita_abnt'],
      resumo: 'Mostra o contexto em que um artigo foi citado: apoio (supporting), contraste (contrasting) ou menção (mentioning).',
      quandoUsar: 'Antes de fechar a discussão ou se preparar para a banca, para checar se estudos recentes confirmaram ou contestaram suas referências centrais.',
      quandoNaoUsar: 'Não cite um estudo apenas pelo snippet do Scite: abra o PDF original antes de usar.',
      passos: [
        'Busque o DOI ou título de artigos centrais do acervo (ex.: Buffington, estudos de US ou VFC).',
        'Priorize ler as citações de contraste para antecipar objeções da banca.',
        'Baixe os PDFs relevantes encontrados e incorpore ao cofre.',
      ],
      noPandora: 'Alimenta diretamente o modo Arguição de Banca do Tutor com objeções reais da literatura.',
      integridade: 'Trate como descoberta: toda afirmação na tese deve ser conferida no artigo original.',
      infografico: 'Imagens/Ferramentas-e-Metodo/Ferramentas de Apoio.jpeg',
      perguntaTutor: 'Como usar o Scite.ai para fortalecer a discussão e antecipar perguntas da banca de qualificação?',
    },
    {
      id: 'elicit',
      gratis: 'Tem plano grátis (consulta em 27/12/2026): busca, resumos e conversa com artigos sem limite e importação do Zotero; agente de pesquisa e relatórios com uso limitado por mês; não inclui revisão sistemática.',
      nome: 'Elicit',
      etapa: 'triagem',
      etapaNome: 'Extração estruturada com IA',
      momentos: ['revisao_sistematica', 'leitura_ia'],
      resumo: 'Extrai dados estruturados de artigos (método, amostra, métricas, resultados, limitações) em tabelas comparativas.',
      quandoUsar: 'Para acelerar uma primeira matriz comparativa de estudos (ex.: modelos de segmentação US do Artigo 3 ou estudos de VFC do Artigo 2).',
      quandoNaoUsar: 'Nunca copie números, p-valores ou amostras extraídos pela IA sem conferir no PDF original.',
      passos: [
        'Envie os PDFs já triados ou faça uma busca focada por pergunta de pesquisa.',
        'Configure colunas objetivas (espécie, N, método, métrica, limitação).',
        'Exporte a tabela como rascunho e confira célula por célula no PDF original.',
      ],
      noPandora: 'Complementa as matrizes do cofre (como a Matriz — Acervo US Artigo 3).',
      integridade: 'Declare o uso em Notas/Registro de uso de IA.md e confira cada dado no PDF (CAPES 494/2026, arts. 14 e 31).',
      infografico: 'Imagens/Ferramentas-e-Metodo/Ferramentas de Apoio.jpeg',
      perguntaTutor: 'Como usar o Elicit para montar tabelas comparativas de artigos sem correr risco de dado errado?',
    },
    {
      id: 'researchrabbit',
      gratis: 'Litmaps: Tem plano grátis (consulta em 27/12/2026): busca básica com até 20 artigos de entrada e até 100 artigos por mapa, com 1 ou 2 mapas (a página de preços mostra os dois números). O pago é US$ 10 por mês.',
      nome: 'ResearchRabbit / Connected Papers / Litmaps',
      etapa: 'triagem',
      etapaNome: 'Descoberta e redes de artigos',
      momentos: ['revisao_sistematica', 'leitura_ia'],
      resumo: 'Exploração visual de redes de citações, autores centrais, artigos seminais (Prior), derivados (Later) e alertas de novos estudos.',
      quandoUsar: 'Para busca em bola de neve (snowballing) a partir dos artigos-semente e monitoramento de publicações 2026–2028 até a defesa.',
      quandoNaoUsar: 'Não substitui a busca sistemática reprodutível em PubMed/Scopus/WoS.',
      passos: [
        'Importe de 3 a 8 artigos-semente (.bib do Mendeley/Zotero) por frente da tese.',
        'Inspecione conexões anteriores e posteriores para detectar lacunas ou estudos recentes.',
        'Ative alertas no Litmaps e registre qualquer inclusão extra como busca em citações no PRISMA.',
      ],
      noPandora: 'Mantém atualizadas as 195 fontes do cofre até a qualificação (31/05/2027) e a defesa.',
      integridade: 'Confirme DOI e texto integral de cada novo artigo antes de citar.',
      infografico: 'Imagens/Ferramentas-e-Metodo/Ferramentas de Apoio.jpeg',
      perguntaTutor: 'Quando usar ResearchRabbit, Connected Papers e Litmaps para ampliar o acervo da minha tese?',
    },
    {
      id: 'bases_busca',
      nome: 'PubMed, Scopus, Web of Science, ScienceDirect, IEEE Xplore e Google Acadêmico',
      etapa: 'busca',
      etapaNome: 'Busca científica',
      momentos: ['revisao_sistematica'],
      resumo: 'Conjunto de bases biomédicas, multidisciplinares e de engenharia para buscas reprodutíveis e obtenção de textos completos.',
      quandoUsar: 'PubMed/Scopus/WoS/SciELO na Revisão Sistemática PRISMA; IEEE Xplore para métodos de IA/sinais/IoT; ScienceDirect para artigos das suas revistas Elsevier (CBM, CMPB, BSPC); Google Acadêmico para ponto de partida e "Citado por".',
      quandoNaoUsar: 'Não use Google Acadêmico sozinho como base de revisão sistemática nem copie citações automáticas dele sem conferir.',
      passos: [
        'Acesse Scopus, Web of Science, ScienceDirect e IEEE Xplore via Portal de Periódicos CAPES (CAFe/UFC).',
        'Adapte a string booleana para a sintaxe de cada base e salve data, string e total bruto retornado.',
        'Exporte RIS/BibTeX/NBIB para Leitura/Buscas/ no cofre e importe no Rayyan.',
      ],
      noPandora: 'Frente 3 ativa: PubMed já foi iniciado; Scopus, Web of Science e SciELO aguardam execução.',
      integridade: 'Preservar arquivos brutos de busca e nunca subir PDFs com direitos autorais para o GitHub.',
      infografico: 'Imagens/Ferramentas-e-Metodo/Ferramentas.jpeg',
      perguntaTutor: 'Qual base científica usar para cada frente da minha tese (clínica, ultrassom, VFC e IoT) e como exportar para o PRISMA?',
    },
    {
      id: 'paperpal',
      nome: 'Paperpal',
      etapa: 'escrita',
      etapaNome: 'Escrita acadêmica',
      momentos: ['escrita_abnt'],
      resumo: 'Revisor de linguagem para texto acadêmico. A página oficial confirma inglês (EUA e Reino Unido); português NÃO CONFIRMADO.',
      quandoUsar: 'No fim, com o texto estável: revisar o Abstract e os manuscritos em inglês que você escreveu.',
      quandoNaoUsar: 'Não use as funções que escrevem, reescrevem ou parafraseiam: o texto é seu.',
      gratis: 'Tem plano grátis (consulta em 27/12/2026): 200 sugestões de correção de linguagem por mês e uso limitado das outras funções; funções de IA até 5 vezes por dia.',
      passos: [
        'Crie a conta grátis no site oficial do Paperpal.',
        'Cole só o trecho que você escreveu e olhe apenas as sugestões de linguagem.',
        'Aceite ou recuse uma por uma e confira se o sentido não mudou.',
        'Anote o uso no Registro de uso de IA do cofre.',
      ],
      noPandora: 'Parte Resumo (Abstract). Também serve aos Artigos 1, 2 e 3 em inglês.',
      integridade: 'Não envie dado de tutor, gato ou prontuário (LGPD). Antes de colar texto ainda não publicado, leia a política de privacidade do serviço.',
      infografico: '',
      perguntaTutor: 'Como usar o Paperpal só para revisar a linguagem do meu Abstract sem perder a autoria?',
    },
    {
      id: 'overleaf',
      nome: 'Overleaf (LaTeX + abntex2)',
      etapa: 'escrita',
      etapaNome: 'Escrita acadêmica',
      momentos: ['escrita_abnt'],
      resumo: 'Editor LaTeX online para formatar a qualificação/tese (abntex2 / BU-UFC) e manuscritos Elsevier (elsarticle) com bibliografia .bib automática.',
      quandoUsar: 'Na escrita e formatação dos documentos da Qualificação (31/05/2027) e dos manuscritos dos Artigos 1, 2 e 3.',
      quandoNaoUsar: 'Se o orientador pedir comentários em Word (.docx), use Word + Mendeley Cite nessa revisão.',
      passos: [
        'Abra o template abntex2 (UFC) para a tese/qualificação ou elsarticle para os artigos Elsevier.',
        'Suba o .bib exportado do Mendeley/Zotero ou do cofre (export_limpo.bib / referencias_us_segmentacao_2026.bib).',
        'Escreva seu texto, revise parágrafos no Tutor Socrático e cite usando \\cite{} / \\citeonline{}.',
      ],
      noPandora: 'Conecta direto com os arquivos .bib do cofre e com a revisão em camadas do Tutor Socrático.',
      integridade: 'Autoria exclusiva do pesquisador; confira que todas as chaves citadas existem e foram lidas no PDF.',
      infografico: 'Imagens/Ferramentas-e-Metodo/Ferramentas.jpeg',
      perguntaTutor: 'Como organizar meu projeto no Overleaf com abntex2 e conectar o arquivo .bib do Mendeley ou do cofre?',
    },
    {
      id: 'perplexity',
      nome: 'Perplexity',
      etapa: 'busca',
      etapaNome: 'Busca científica',
      momentos: ['leitura_ia'],
      resumo: 'Buscador com IA que responde citando as páginas de onde tirou a resposta.',
      quandoUsar: 'Para contextualizar o tema da Introdução e descobrir fontes atuais ou artigos difíceis de achar.',
      quandoNaoUsar: 'Não é busca sistemática (PRISMA). Não cite a resposta dele nem referência que você não abriu.',
      gratis: 'Você já tem.',
      passos: [
        'Faça uma pergunta curta e peça fontes revisadas por pares.',
        'Abra cada fonte e confira no PDF original antes de guardar no Zotero.',
        'Anote o uso no Registro de uso de IA do cofre.',
      ],
      noPandora: 'Já registrado no cofre em 14/12/2026, para procurar artigos.',
      integridade: 'Não envie dado de tutor, gato ou prontuário (LGPD). Declare o uso (Portaria CAPES 494/2026, art. 14).',
      infografico: 'Imagens/Ferramentas-e-Metodo/FerramentasIA.jpeg',
      perguntaTutor: 'Como usar o Perplexity na Introdução e conferir cada fonte antes de citar?',
    },
    {
      id: 'claude',
      nome: 'Claude',
      etapa: 'ia_apoio',
      etapaNome: 'IA para apoio à pesquisa',
      momentos: ['leitura_ia', 'escrita_abnt'],
      resumo: 'Assistente de IA para discutir ideias, levantar objeções e conferir texto contra as fontes.',
      quandoUsar: 'Na Discussão: pedir objeções e perguntas de banca, e conferir citações com a skill auditoria-de-citacoes.',
      quandoNaoUsar: 'Não peça para interpretar os resultados por você nem para escrever a discussão: regra do seu cofre (Portaria CAPES 494/2026).',
      gratis: 'Tem plano grátis (consulta em 27/12/2026), com limite de uso a cada 5 horas e por semana. Você já usa o Claude.',
      passos: [
        'Escreva primeiro a sua interpretação.',
        'Peça objeções, explicações concorrentes e o que falta na comparação com a literatura.',
        'Para conferir citações, use a skill auditoria-de-citacoes no seu texto.',
        'Anote o uso no Registro de uso de IA do cofre.',
      ],
      noPandora: 'Parte Discussão. Você já usa o Claude e o Claude Code no projeto.',
      integridade: 'Não envie dado de tutor, gato ou prontuário (LGPD). Declare o uso (Portaria CAPES 494/2026, art. 14).',
      infografico: '',
      perguntaTutor: 'Como usar o Claude na Discussão sem deixar de ser o autor da interpretação e do texto?',
    },
    {
      id: 'ia_estudo',
      gratis: 'NotebookLM: você já tem.',
      nome: 'NotebookLM, Consensus e ChatGPT (com regras de integridade)',
      etapa: 'ia_apoio',
      etapaNome: 'IA para apoio à pesquisa',
      momentos: ['leitura_ia'],
      resumo: 'Apoio para estudar PDFs, comparar estudos, checar consenso científico e tirar dúvidas conceituais ou de código — sem escrever a tese.',
      quandoUsar: 'NotebookLM para comparar blocos de PDFs e criar guias de estudo; Consensus para testar perguntas rápidas; ChatGPT para conceitos/debug; Painel IA Local (GPU) para revisar seus parágrafos com privacidade.',
      quandoNaoUsar: 'Nunca para redigir seções da qualificação/tese/artigos e nunca com dados identificáveis de tutores ou prontuários.',
      passos: [
        'Para estudar um grupo de PDFs, suba-os no NotebookLM e peça perguntas de revisão ou comparações de método.',
        'Para revisar texto que você escreveu, use o Tutor Socrático local (porta 8000).',
        'Anote toda ferramenta de IA usada e a finalidade em Notas/Registro de uso de IA.md.',
      ],
      noPandora: 'NotebookLM já tem ponte no Painel Local (notebook_bridge.py), o Tutor GPU registra usos automaticamente e a Aba 4 (Conferir Fichamento) gera Dossiê de erros para corrigir com IA externa e validar de volta no PDF.',
      integridade: 'Portaria CAPES 494/2026 (arts. 14, 30 e 31) + LGPD: sem autoria de IA, sem dados sensíveis na nuvem e declaração obrigatória.',
      infografico: 'Imagens/Ferramentas-e-Metodo/Ferramentas.jpeg',
      perguntaTutor: 'Quando usar NotebookLM, Consensus, ChatGPT ou o Tutor Local sem infringir a Portaria CAPES 494/2026?',
    },
    {
      id: 'python_colab_github',
      nome: 'Python, Pandas, Scikit-learn, PyTorch, Colab e GitHub + Copilot',
      etapa: 'dados_codigo',
      etapaNome: 'Análise de dados, IA e código',
      momentos: ['dados_codigo'],
      resumo: 'Pilha de ciência de dados, deep learning (RTX 5060 Ti), notebooks e versionamento Git para auditoria e modelagem dos 3 artigos.',
      quandoUsar: 'Agora no Artigo 3 (segmentação US em C:\\Users\\rcmin\\Projetos\\artigo3-us-pandora), na auditoria da base HV-UECE (Pandas), na classe latente (Artigo 1) e na VFC/1D-CNN (Artigo 2).',
      quandoNaoUsar: 'Não suba dados brutos não anonimizados ao Colab nem ao GitHub; prefira a RTX 5060 Ti local para dados clínicos.',
      passos: [
        'No Artigo 3, rode primeiro src/importacao_auditoria.py para auditar e anonimizar exames.',
        'Versione código e testes no GitHub (repositório separado do cofre Obsidian) com .gitignore protegendo dados e PDFs.',
        'Documente divisão treino/teste por animal, sementes aleatórias e explicabilidade (Grad-CAM/SHAP) seguindo TRIPOD+AI.',
      ],
      noPandora: 'Coração técnico do Artigo 3 (prioridade da qualificação), Artigo 1 e Artigo 2.',
      integridade: 'LGPD na anonimização de exames e declaração obrigatória de dados sintéticos/augmentation (CAPES 494/2026, art. 30, II).',
      infografico: 'Imagens/Ferramentas-e-Metodo/Ferramentas de Apoio.jpeg',
      perguntaTutor: 'Como organizar Python, PyTorch, Google Colab e GitHub no Artigo 3 seguindo reprodutibilidade e TRIPOD+AI?',
    },
    {
      id: 'figuras_visuais',
      nome: 'BioRender, diagrams.net (draw.io), Mermaid, Canva e Figma',
      etapa: 'figuras',
      etapaNome: 'Figuras, diagramas e visuais',
      momentos: ['figuras_slides', 'escrita_abnt'],
      resumo: 'Ferramentas visuais para ilustrações biomédicas (BioRender), arquiteturas/PRISMA (draw.io e Mermaid), slides (Canva) e protótipos de tela (Figma).',
      quandoUsar: 'BioRender para fisiopatologia e Graphical Abstract (Elsevier); draw.io para fluxograma PRISMA e arquitetura CNN/IoT; Mermaid no Obsidian; Canva para slides da Qualificação; Figma para telas do sistema.',
      quandoNaoUsar: 'Gráficos com números experimentais devem ser gerados direto em Python (matplotlib/seaborn), não desenhados à mão.',
      passos: [
        'Escolha a ferramenta certa pelo tipo de figura (biológica, arquitetura, dado estatístico ou slide).',
        'Exporte figuras de artigo em SVG ou PNG/TIFF 300 DPI e guarde o arquivo editável.',
        'Em slides para orientador/banca, cite artigos por autor, ano e título (nunca por código #51, N40).',
      ],
      noPandora: 'Prepara as figuras dos manuscritos Elsevier e a apresentação da Qualificação (31/05/2027).',
      integridade: 'Indique autoria/fonte nas legendas e confira licença de publicação (ex.: BioRender) antes de submeter.',
      infografico: 'Imagens/Ferramentas-e-Metodo/Ferramentas.jpeg',
      perguntaTutor: 'Qual ferramenta visual (BioRender, draw.io, Mermaid, Canva ou Figma) devo usar para cada figura da qualificação e do Artigo 3?',
    },
    {
      id: 'controle_publicacao',
      nome: 'OneDrive IFCE, Drive, ORCID, Journals (Qualis/JCR/Scimago) e Divulgação',
      etapa: 'publicacao',
      etapaNome: 'Controle, submissão e divulgação',
      momentos: ['controle', 'publicacao'],
      resumo: 'Backup seguro (OneDrive IFCE / Drive), acompanhamento de metas, verificação das revistas A1 (Guide for Authors), ORCID e divulgação pós-aceite.',
      quandoUsar: 'Backup e metas toda semana; ORCID e Guide for Authors antes de formatar os manuscritos; ResearchGate/LinkedIn após aceite/publicação.',
      quandoNaoUsar: 'Não espalhe listas de tarefas em vários apps sem necessidade e nunca publique PDF de revista fechada sem permissão da editora.',
      passos: [
        'Mantenha o cofre no OneDrive IFCE com backup quinzenal e acompanhe as entregas na aba Metas.',
        'Atualize seu ORCID e confira o Guide for Authors de CBM, CMPB e BSPC (Elsevier).',
        'Após publicação, divulgue o DOI oficial no ResearchGate e LinkedIn.',
      ],
      noPandora: 'Fecha o ciclo completo das suas 3 revistas-alvo A1 (Engenharias IV) e da defesa na UFC.',
      integridade: 'Respeite direitos autorais das editoras e inclua declaração de uso de IA e protocolo CEUA nos manuscritos.',
      infografico: 'Imagens/Ferramentas-e-Metodo/Ferramentas.jpeg',
      perguntaTutor: 'Como usar ORCID, Qualis/Scimago e Guide for Authors para preparar a submissão dos Artigos 3 e 1 sem retrabalho?',
    },
  ];

  let momentoAtivo = 'todos';
  let etapaAtiva = '';
  let busca = '';

  function filtradas() {
    const q = norm(busca.trim());
    return FERRAMENTAS.filter((f) => {
      if (momentoAtivo !== 'todos' && !f.momentos.includes(momentoAtivo)) return false;
      if (etapaAtiva && f.etapa !== etapaAtiva) return false;
      if (q) {
        const alvo = norm(`${f.nome} ${f.etapaNome} ${f.resumo} ${f.quandoUsar} ${f.gratis || ''} ${f.noPandora} ${f.passos.join(' ')}`);
        if (!alvo.includes(q)) return false;
      }
      return true;
    });
  }

  function urlTutorComPergunta(pergunta) {
    return `${URL_IA}/?modo=ferramentas&pergunta=${encodeURIComponent(pergunta)}`;
  }

  function render() {
    const lista = filtradas();
    const badge = document.getElementById('ferramentasCount');
    if (badge) badge.textContent = String(FERRAMENTAS.length);

    box.innerHTML = `
      <div class="content-card pn-sec pn-sec-indigo">
        <div class="pn-card-head">
          <div>
            <h3 class="card-title pn-m0">Ferramentas de apoio à tese — como e quando usar</h3>
            <p class="pn-muted pn-m0">Guia prático baseado nos seus infográficos (Ferramentas, 6 Ferramentas de Apoio e Mendeley), adaptado à Qualificação (31/05/2027), aos Artigos 1, 2 e 3 e ao Tutor Socrático.</p>
          </div>
          <div class="pn-actions pn-wrap">
            <a class="pn-btn pn-btn-primary pn-btn-sm" href="${esc(urlTutorComPergunta('Estou trabalhando na minha tese agora. Quais ferramentas devo usar nesta etapa e em que ordem?'))}" target="_blank" rel="noopener">Abrir Tutor no modo Ferramentas ↗</a>
          </div>
        </div>

        <details class="fg-details" open>
          <summary><strong>Ferramenta em cada parte da tese</strong></summary>
          <ul class="fg-passos">${PARTES.map((p) => `<li><strong>${esc(p.parte)} (${esc(p.rotulo)}):</strong> ${esc(p.funcao)}</li>`).join('')}</ul>
        </details>

        <div class="fg-fluxo" role="group" aria-label="Fluxo recomendado em 8 etapas">
          ${FLUXO.map((et) => `
            <button type="button" class="fg-etapa-btn ${etapaAtiva === et.id ? 'active' : ''}" data-fg-etapa="${et.id}">
              <strong>${et.num}. ${esc(et.titulo)}</strong>
              <span>${esc(et.sub)}</span>
            </button>`).join('')}
        </div>

        <div class="aj-selector-bar pn-mt-12">
          <input type="text" class="search-input aj-search" id="fgBusca" value="${esc(busca)}" placeholder="Buscar ferramenta ou tarefa (ex.: Mendeley, Rayyan, Overleaf, PRISMA, Artigo 3, BioRender)..." aria-label="Buscar ferramenta de apoio">
          <div class="pill-filters aj-filtros" role="group" aria-label="Filtrar por momento da tese">
            ${MOMENTOS.map((m) => `<button type="button" class="filter-pill ${momentoAtivo === m.id ? 'active' : ''}" data-fg-momento="${m.id}">${esc(m.rotulo)}</button>`).join('')}
          </div>
        </div>
      </div>

      <div class="fg-grid">
        ${lista.length ? lista.map((f) => `
          <article class="content-card fg-card">
            <div class="pn-card-head">
              <div>
                <span class="aj-pill aj-pill-accent">${esc(f.etapaNome)}</span>
                <h4 class="card-title pn-m0 pn-mt-8">${esc(f.nome)}</h4>
              </div>
              ${f.infografico ? `<a class="pn-btn pn-btn-sm" href="${esc(f.infografico)}" target="_blank" rel="noopener" title="Abrir infográfico original">Ver infográfico ↗</a>` : ''}
            </div>
            <p class="pn-muted">${esc(f.resumo)}</p>
            <p class="aj-info-line"><strong>Quando usar na sua tese:</strong> ${esc(f.quandoUsar)}</p>
            <p class="aj-info-line"><strong>Quando NÃO usar:</strong> ${esc(f.quandoNaoUsar)}</p>
            ${f.gratis ? `<p class="aj-info-line"><strong>Custo:</strong> ${esc(f.gratis)}</p>` : ''}
            <details class="fg-details" open>
              <summary><strong>Como usar na prática (passo a passo)</strong></summary>
              <ol class="fg-passos">${f.passos.map((p) => `<li>${esc(p)}</li>`).join('')}</ol>
            </details>
            <p class="aj-info-line"><strong>No projeto Pandora:</strong> ${esc(f.noPandora)}</p>
            <p class="aj-info-line aj-warn-line"><strong>Integridade e LGPD:</strong> ${esc(f.integridade)}</p>
            <div class="pn-actions pn-wrap pn-mt-12">
              <a class="pn-btn pn-btn-primary pn-btn-sm" href="${esc(urlTutorComPergunta(f.perguntaTutor))}" target="_blank" rel="noopener">Ensinar com o Tutor (GPU) ↗</a>
              <button type="button" class="pn-btn pn-btn-sm" data-fg-copiar="${esc(f.id)}">Copiar pergunta para o Tutor</button>
            </div>
          </article>`).join('') : '<div class="content-card"><p class="pn-muted">Nenhuma ferramenta encontrada para este filtro. Limpe a busca ou escolha "Todas as etapas".</p></div>'}
      </div>`;

    const inp = document.getElementById('fgBusca');
    if (inp) {
      inp.oninput = (e) => {
        busca = e.target.value;
        const pos = e.target.selectionStart;
        render();
        const novo = document.getElementById('fgBusca');
        if (novo) { novo.focus(); try { novo.setSelectionRange(pos, pos); } catch (err) {} }
      };
    }

    box.querySelectorAll('[data-fg-momento]').forEach((b) => {
      b.onclick = () => {
        momentoAtivo = b.dataset.fgMomento;
        etapaAtiva = '';
        render();
      };
    });

    box.querySelectorAll('[data-fg-etapa]').forEach((b) => {
      b.onclick = () => {
        etapaAtiva = etapaAtiva === b.dataset.fgEtapa ? '' : b.dataset.fgEtapa;
        momentoAtivo = 'todos';
        render();
      };
    });

    box.querySelectorAll('[data-fg-copiar]').forEach((b) => {
      b.onclick = async () => {
        const item = FERRAMENTAS.find((x) => x.id === b.dataset.fgCopiar);
        if (!item) return;
        const texto = `[Modo: Como e quando usar ferramentas — ${item.nome}]\n${item.perguntaTutor}`;
        try {
          await navigator.clipboard.writeText(texto);
          avisar(`Pergunta sobre ${item.nome} copiada para o Tutor!`);
        } catch (err) {
          avisar('Não foi possível copiar automaticamente.');
        }
      };
    });
  }

  document.addEventListener('pandora:ferramentas-filtrar', (e) => {
    const filtro = String(e.detail || '').trim();
    if (MOMENTOS.some((m) => m.id === filtro)) {
      momentoAtivo = filtro;
      etapaAtiva = '';
      busca = '';
    } else if (filtro) {
      momentoAtivo = 'todos';
      etapaAtiva = '';
      busca = filtro;
    }
    render();
  });

  render();
})();
