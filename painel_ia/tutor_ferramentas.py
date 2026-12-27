# -*- coding: utf-8 -*-
"""Catálogo prático de ferramentas de apoio à tese para o Tutor (0 GPU).

Baseado nos infográficos do projeto:
- Imagens/Ferramentas-e-Metodo/Ferramentas.jpeg
- Imagens/Ferramentas-e-Metodo/Ferramentas de Apoio.jpeg
- Imagens/Ferramentas-e-Metodo/Mendeley.jpeg

Cada ficha descreve o que a ferramenta faz, quando usar na tese de Síndrome de Pandora
(Qualificação 31/05/2027, Artigo 3 US bexiga/adrenais, Artigo 1 prontuários/classe latente,
Artigo 2 ECG/VFC e Revisão Sistemática PRISMA 2020), como usar passo a passo, como integra
ao cofre Obsidian e ao Painel, e os cuidados de integridade (Portaria CAPES nº 494/2026 e LGPD).
"""
from __future__ import annotations

import re
import unicodedata

ETAPAS_FLUXO: tuple[dict, ...] = (
    {
        "id": "busca",
        "ordem": 1,
        "titulo": "1. Busca científica",
        "resumo": "Encontrar artigos de qualidade nas bases biomédicas e de engenharia.",
        "ferramentas_chave": ["pubmed", "scopus", "web_of_science", "sciencedirect", "ieee_xplore", "google_academico", "perplexity"],
    },
    {
        "id": "triagem",
        "ordem": 2,
        "titulo": "2. Triagem, exploração e avaliação",
        "resumo": "Selecionar estudos com rigor PRISMA, explorar redes de citação e avaliar evidências.",
        "ferramentas_chave": ["rayyan", "scite", "researchrabbit", "connected_papers", "litmaps", "elicit", "consensus"],
    },
    {
        "id": "referencias",
        "ordem": 3,
        "titulo": "3. Organização de referências e PDFs",
        "resumo": "Manter biblioteca organizada, anotar PDFs e exportar BibTeX/citações sem digitar à mão.",
        "ferramentas_chave": ["mendeley", "zotero"],
    },
    {
        "id": "escrita",
        "ordem": 4,
        "titulo": "4. Escrita acadêmica e normas",
        "resumo": "Redigir qualificação, tese (ABNT/UFC) e manuscritos (Elsevier) com citações automáticas.",
        "ferramentas_chave": ["overleaf", "paperpal"],
    },
    {
        "id": "ia_apoio",
        "ordem": 5,
        "titulo": "5. IA para apoio à pesquisa",
        "resumo": "Estudar PDFs, estruturar ideias e conferir evidências — sem escrever texto da tese.",
        "ferramentas_chave": ["notebooklm", "chatgpt", "claude"],
    },
    {
        "id": "dados_codigo",
        "ordem": 6,
        "titulo": "6. Análise de dados, IA e código",
        "resumo": "Auditar dados do HV-UECE, treinar modelos (US, classe latente, VFC) e versionar código.",
        "ferramentas_chave": ["python_stack", "google_colab", "github_copilot"],
    },
    {
        "id": "figuras",
        "ordem": 7,
        "titulo": "7. Figuras, diagramas e visuais",
        "resumo": "Criar ilustrações fisiológicas, arquiteturas de IA, fluxogramas PRISMA e slides.",
        "ferramentas_chave": ["biorender", "diagrams_net", "mermaid", "canva", "figma"],
    },
    {
        "id": "controle",
        "ordem": 8,
        "titulo": "8. Controle do projeto e produtividade",
        "resumo": "Planejar entregas, acompanhar metas e manter backup seguro do acervo.",
        "ferramentas_chave": ["produtividade_nuvem"],
    },
    {
        "id": "publicacao",
        "ordem": 9,
        "titulo": "9. Publicação e divulgação",
        "resumo": "Conferir periódicos A1, manter ORCID ativo e divulgar artigos publicados.",
        "ferramentas_chave": ["journals_orcid", "divulgacao_cientifica"],
    },
)

# Divisão por parte da tese, pedida pelo Romulo em 27/12/2026 (imagem de referência dele).
PARTES_TESE: tuple[dict, ...] = (
    {
        "parte": "Resumo",
        "ferramentas": ["paperpal"],
        "rotulo": "Paperpal",
        "termos": ["resumo", "abstract"],
        "funcao": "Revisar a linguagem depois que o texto estiver estável. Só correção, sem as funções que escrevem. A página oficial só confirma inglês (serve ao Abstract); para o resumo em português, use a skill revisao-portugues-abnt no Claude.",
    },
    {
        "parte": "Introdução",
        "ferramentas": ["perplexity"],
        "rotulo": "Perplexity",
        "termos": ["introducao"],
        "funcao": "Contextualizar o tema com fontes atuais. Nada entra sem abrir o PDF.",
    },
    {
        "parte": "Fundamentação teórica",
        "ferramentas": ["litmaps", "notebooklm"],
        "rotulo": "Litmaps + NotebookLM",
        "termos": ["fundamentacao", "referencial"],
        "funcao": "Mapear a literatura pela rede de citações (Litmaps) e estudar os PDFs escolhidos (NotebookLM).",
    },
    {
        "parte": "Metodologia",
        "ferramentas": ["elicit"],
        "rotulo": "Elicit",
        "termos": ["metodologia"],
        "funcao": "Achar métodos de estudos parecidos e montar tabela. Conferir cada célula no PDF.",
    },
    {
        "parte": "Resultados e análise",
        "ferramentas": ["scite"],
        "rotulo": "scite (pago)",
        "termos": ["resultados"],
        "funcao": "Ver se outros estudos apoiam ou contestam o artigo citado. Ele não confere a sua frase: para isso, use a skill auditoria-de-citacoes no Claude.",
    },
    {
        "parte": "Discussão",
        "ferramentas": ["claude"],
        "rotulo": "Claude",
        "termos": ["discussao"],
        "funcao": "Levantar objeções e perguntas para você responder. A interpretação dos resultados e o texto são seus.",
    },
    {
        "parte": "Referências",
        "ferramentas": ["zotero"],
        "rotulo": "Zotero",
        "termos": ["referencias"],
        "funcao": "Organizar e formatar as referências.",
    },
)

FERRAMENTAS: tuple[dict, ...] = (
    {
        "id": "mendeley",
        "nome": "Mendeley",
        "etapa": "referencias",
        "etapa_nome": "Organização e referências",
        "momentos": ["revisao_sistematica", "referencias_pdfs", "escrita_abnt"],
        "resumo": "Gerenciador gratuito de referências e PDFs com Web Importer, leitura/anotação, Mendeley Cite no Word e exportação BibTeX/RIS.",
        "quando_usar": (
            "Desde o início das buscas até a escrita da qualificação e dos artigos, para capturar artigos no navegador, "
            "organizar por tema, inserir citações automáticas no Word (ABNT/Elsevier/Vancouver) e exportar .bib para o Overleaf."
        ),
        "quando_nao_usar": (
            "Não substitui o cofre Obsidian como fonte oficial de fichamentos e notas da tese; use-o como biblioteca de captura/citação e exporte o .bib."
        ),
        "como_usar": [
            "Crie conta gratuita em mendeley.com e instale o Mendeley Reference Manager, o Web Importer (navegador) e o Mendeley Cite (Word).",
            "Crie pastas (Collections) espelhando os eixos do doutorado (ex.: 01_Fisiopatologia, 02_Estresse_e_Eixo_HPA, 06_Machine_Learning, 10_IoT_e_Sensores, 11_Artigos_Fundamentais).",
            "Importe artigos pelo Web Importer (PubMed/Scopus/ScienceDirect) ou arrastando PDFs / arquivos .ris e .bib.",
            "Rode verificação de duplicatas (Tools > Check for Duplicates) e aplique tags curtas (estresse, dor, cortisol, FIC, ultrassom, IA).",
            "No Word, use Referências > Mendeley Cite para citar enquanto escreve e Insert Bibliography para gerar a lista; no Overleaf, exporte em BibTeX (.bib).",
        ],
        "no_projeto_pandora": (
            "O cofre já mantém export_limpo.bib e txt/referencias_us_segmentacao_2026.bib. "
            "Você pode importar esses .bib no Mendeley para citar no Word ou exportar novos artigos do Mendeley para atualizar o cofre."
        ),
        "cuidados_integridade": (
            "Confira sempre metadados importados (autores, ano, DOI, volume, páginas) no PDF original antes de gerar a bibliografia final (Portaria CAPES 494/2026, art. 30, IV)."
        ),
        "palavras_chave": [
            "mendeley", "referencia", "referencias", "citacao", "citacoes", "bibliografia",
            "abnt", "word", "bibtex", "bib", "ris", "web importer", "collections", "pdf", "duplicatas",
        ],
        "infografico": "Imagens/Ferramentas-e-Metodo/Mendeley.jpeg",
    },
    {
        "id": "zotero",
        "plano_gratis": "Você já tem.",
        "nome": "Zotero",
        "etapa": "referencias",
        "etapa_nome": "Organização e referências",
        "momentos": ["revisao_sistematica", "referencias_pdfs", "escrita_abnt"],
        "resumo": "Gerenciador aberto de referências, PDFs e notas (Zotero Notes), com integração ao Word/LibreOffice e exportação BibTeX para Overleaf.",
        "quando_usar": (
            "Quando quiser uma biblioteca aberta com forte integração ao LaTeX/Overleaf, LibreOffice e notas vinculadas diretamente às referências."
        ),
        "quando_nao_usar": (
            "Evite manter Mendeley e Zotero em paralelo sem escolher um principal: escolha um gerenciador primário para não duplicar bibliotecas."
        ),
        "como_usar": [
            "Instale o Zotero Desktop e o Zotero Connector no navegador.",
            "Organize coleções por artigo (Artigo 1 Prontuários, Artigo 2 ECG/VFC, Artigo 3 Ultrassom, Revisão Sistemática).",
            "Use Zotero Notes para registrar notas curtas vinculadas a cada fonte e exporte a coleção em BibTeX para o Overleaf.",
            "Antes de citar, valide autor, ano, revista e DOI diretamente no PDF salvo.",
        ],
        "no_projeto_pandora": (
            "Integra muito bem com o fluxo de BibTeX do cofre (export_limpo.bib) e com a escrita em Overleaf para as revistas Elsevier dos Artigos 1, 2 e 3."
        ),
        "cuidados_integridade": (
            "Conferir sempre se a entrada importada não tem DOI truncado ou título errado; nunca confiar em metadado automático sem checar o PDF."
        ),
        "palavras_chave": [
            "zotero", "zotero notes", "referencia", "referencias", "bibtex", "overleaf", "libreoffice", "word", "pdf", "citacao",
        ],
        "infografico": "Imagens/Ferramentas-e-Metodo/Ferramentas de Apoio.jpeg",
    },
    {
        "id": "rayyan",
        "nome": "Rayyan",
        "etapa": "triagem",
        "etapa_nome": "Triagem e exploração",
        "momentos": ["revisao_sistematica"],
        "resumo": "Ferramenta colaborativa para triagem de títulos e resumos em revisões sistemáticas, com inclusão/exclusão, modo cego e relatórios.",
        "quando_usar": (
            "Na etapa de triagem da Revisão Sistemática (PRISMA 2020), logo após exportar os resultados de PubMed, Scopus, Web of Science e SciELO."
        ),
        "quando_nao_usar": (
            "Não serve para leitura de texto completo ou escrita de fichamentos detalhados; após incluir na triagem, o PDF vai para o cofre."
        ),
        "como_usar": [
            "Exporte os resultados de cada base (PubMed, Scopus, Web of Science, SciELO) em formato RIS, NBIB ou BibTeX.",
            "Crie uma revisão no Rayyan e importe todos os arquivos exportados.",
            "Use a detecção de duplicatas do Rayyan (e confira com o script de deduplicação do projeto) registrando os números exatos para o fluxograma PRISMA.",
            "Aplique os critérios de inclusão/exclusão (título e resumo), com motivos padronizados de exclusão e modo cego se houver segundo revisor.",
            "Exporte o relatório de triagem para documentar a seleção no Protocolo PRISMA 2020 no cofre.",
        ],
        "no_projeto_pandora": (
            "Conecta diretamente à Frente 3 (Revisão Sistemática PRISMA 2020): a busca PubMed de 14/12 já está salva em Leitura/Buscas/PubMed/; "
            "ao exportar Scopus, Web of Science e SciELO, o Rayyan faz a triagem auditável."
        ),
        "cuidados_integridade": (
            "Guarde a data exata da busca, a string usada em cada base e o relatório exportado do Rayyan para garantir rastreabilidade PRISMA 2020."
        ),
        "palavras_chave": [
            "rayyan", "triagem", "prisma", "revisao sistematica", "inclusao", "exclusao", "duplicatas", "revisores", "titulo e resumo",
        ],
        "infografico": "Imagens/Ferramentas-e-Metodo/Ferramentas de Apoio.jpeg",
    },
    {
        "id": "scite",
        "plano_gratis": "NÃO tem plano grátis (consulta em 27/12/2026): só teste de 7 dias, que vira assinatura cobrada se não for cancelado. Basic: US$ 20 por mês ou US$ 144 por ano.",
        "nome": "Scite.ai",
        "etapa": "triagem",
        "etapa_nome": "Triagem e exploração",
        "momentos": ["revisao_sistematica", "leitura_ia", "escrita_abnt"],
        "resumo": "Mostra como um artigo foi citado por outros estudos: apoio (supporting), contraste (contrasting) ou menção (mentioning).",
        "quando_usar": (
            "Antes de usar um artigo como pilar na discussão ou na qualificação, para checar se achados posteriores confirmaram ou contestaram aquele resultado."
        ),
        "quando_nao_usar": (
            "Não use o resumo automático da citação do Scite como se fosse leitura do artigo citante; abra o artigo original para citar."
        ),
        "como_usar": [
            "Pesquise o DOI ou título de um artigo-chave do seu acervo (ex.: Buffington, Westropp, estudos de ultrassom ou VFC).",
            "Observe a contagem de citações de apoio, contraste e menção.",
            "Leia especialmente as citações de contraste para antecipar objeções da banca de qualificação.",
            "Se encontrar um estudo recente importante que contesta ou amplia o achado, baixe o PDF e traga para o cofre.",
        ],
        "no_projeto_pandora": (
            "Excelente aliado do modo Arguição de Banca do Tutor: ajuda a descobrir críticas reais da literatura antes de escrever a discussão dos Artigos 1, 2 e 3."
        ),
        "cuidados_integridade": (
            "Citações encontradas no Scite são ponto de partida: toda afirmação na tese precisa ser conferida no PDF do estudo original (sem apud desnecessário)."
        ),
        "palavras_chave": [
            "scite", "scite.ai", "citacoes", "apoio", "contraste", "mencao", "forca da evidencia", "discussao", "banca",
        ],
        "infografico": "Imagens/Ferramentas-e-Metodo/Ferramentas de Apoio.jpeg",
    },
    {
        "id": "elicit",
        "plano_gratis": "Tem plano grátis (consulta em 27/12/2026): busca, resumos e conversa com artigos sem limite e importação do Zotero; agente de pesquisa e relatórios com uso limitado por mês; não inclui revisão sistemática.",
        "nome": "Elicit",
        "etapa": "triagem",
        "etapa_nome": "Triagem e exploração",
        "momentos": ["revisao_sistematica", "leitura_ia"],
        "resumo": "IA para busca e extração estruturada de dados de artigos (método, amostra, resultados, limitações) em formato de tabela.",
        "quando_usar": (
            "Para montar uma primeira tabela comparativa de artigos (por exemplo, comparar arquiteturas de segmentação de ultrassom no Artigo 3 ou estudos de VFC no Artigo 2)."
        ),
        "quando_nao_usar": (
            "Nunca copie números, tamanhos de amostra ou p-valores extraídos pelo Elicit direto para a tese sem conferir página a página no PDF original."
        ),
        "como_usar": [
            "Faça uma pergunta objetiva de pesquisa ou suba os PDFs selecionados.",
            "Adicione colunas estruturadas (desenho do estudo, espécie/amostra, órgão avaliado, métrica de desempenho, limitações).",
            "Exporte a tabela como rascunho de trabalho e confira cada célula no PDF original.",
            "Anote o uso no Registro de uso de IA do cofre.",
        ],
        "no_projeto_pandora": (
            "Acelera a triagem exploratória e matrizes comparativas, complementando as matrizes do cofre (como a Matriz — Acervo US Artigo 3)."
        ),
        "cuidados_integridade": (
            "Portaria CAPES 494/2026 (arts. 14 e 31): IA pode omitir limitações ou trocar números; declare o uso e confirme cada dado no PDF original."
        ),
        "palavras_chave": [
            "elicit", "extracao", "tabela", "sintese", "amostra", "metodo", "evidencias", "comparacao", "ia",
        ],
        "infografico": "Imagens/Ferramentas-e-Metodo/Ferramentas de Apoio.jpeg",
    },
    {
        "id": "researchrabbit",
        "nome": "ResearchRabbit",
        "etapa": "triagem",
        "etapa_nome": "Triagem e exploração",
        "momentos": ["revisao_sistematica", "leitura_ia"],
        "resumo": "Descoberta visual de artigos relacionados e redes de autores, citações anteriores e posteriores a partir de artigos-semente.",
        "quando_usar": (
            "Para fazer busca em bola de neve (snowballing) a partir dos seus artigos fundamentais e verificar se ficou algum autor-chave de fora."
        ),
        "quando_nao_usar": (
            "Não substitui a busca sistemática reprodutível em PubMed/Scopus/Web of Science no protocolo PRISMA; entra como busca complementar."
        ),
        "como_usar": [
            "Crie uma coleção por frente (ex.: Síndrome de Pandora, US Bexiga/Adrenais, VFC Felina).",
            "Adicione de 3 a 8 artigos-semente já confirmados no seu acervo (ou importe um .bib do Mendeley/Zotero).",
            "Explore os grafos 'Similar Work', 'Earlier Work' e 'Later Work' para encontrar artigos recentes e autores centrais.",
            "Exporte os novos candidatos em BibTeX/RIS e baixe os PDFs elegíveis para o cofre.",
        ],
        "no_projeto_pandora": (
            "Ajuda a manter atualizado o estado da arte da Qualificação e dos Artigos 1, 2 e 3, encontrando trabalhos novos ligados às 195 fontes do cofre."
        ),
        "cuidados_integridade": (
            "Se incluir estudos vindos de busca em rede na revisão sistemática, registre-os separadamente no fluxograma PRISMA ('outras fontes / busca em citações')."
        ),
        "palavras_chave": [
            "researchrabbit", "research rabbit", "rede", "redes", "autores", "artigos relacionados", "bola de neve", "snowballing", "lacunas",
        ],
        "infografico": "Imagens/Ferramentas-e-Metodo/Ferramentas de Apoio.jpeg",
    },
    {
        "id": "connected_papers",
        "nome": "Connected Papers",
        "etapa": "triagem",
        "etapa_nome": "Triagem e exploração",
        "momentos": ["revisao_sistematica", "leitura_ia"],
        "resumo": "Gera um mapa visual de artigos semelhantes a um artigo-semente, destacando trabalhos seminais (Prior) e derivados (Derivative).",
        "quando_usar": (
            "Quando você começa a estudar um subtema específico (ex.: classe latente em medicina veterinária ou segmentação de adrenal felina) e quer ver rapidamente o mapa da área."
        ),
        "quando_nao_usar": (
            "Não substitui revisão sistemática formal; serve para mapeamento rápido e identificação de artigos seminais."
        ),
        "como_usar": [
            "Cole o DOI ou título de um artigo central do seu acervo.",
            "Analise o grafo por cor (ano) e tamanho (citações) e abra as abas 'Prior works' e 'Derivative works'.",
            "Selecione os títulos relevantes para baixar e incluir no seu gerenciador de referências.",
        ],
        "no_projeto_pandora": (
            "Útil para mapear referências seminais de métodos novos (análise de classe latente do Artigo 1 ou RQA/CNN do Artigo 2)."
        ),
        "cuidados_integridade": (
            "Confirme a existência, o DOI e o conteúdo integral do PDF antes de citar qualquer trabalho descoberto no mapa."
        ),
        "palavras_chave": ["connected papers", "grafo", "mapa", "seminais", "derivados", "artigos conectados"],
        "infografico": "Imagens/Ferramentas-e-Metodo/Ferramentas.jpeg",
    },
    {
        "id": "litmaps",
        "plano_gratis": "Tem plano grátis (consulta em 27/12/2026): busca básica com até 20 artigos de entrada e até 100 artigos por mapa, com 1 ou 2 mapas (a página de preços mostra os dois números). O pago é US$ 10 por mês.",
        "nome": "Litmaps",
        "etapa": "triagem",
        "etapa_nome": "Triagem e exploração",
        "momentos": ["revisao_sistematica", "leitura_ia"],
        "resumo": "Mapas de literatura por linha do tempo e alertas automáticos quando saem novos artigos ligados ao seu tema.",
        "quando_usar": (
            "Para acompanhar a evolução cronológica de um tema (como a transição de FUS/FLUTD para Síndrome de Pandora) e receber alertas de artigos novos até a defesa."
        ),
        "quando_nao_usar": (
            "Não use como única base de busca da revisão sistemática."
        ),
        "como_usar": [
            "Importe um conjunto pequeno de artigos-semente (.bib do Mendeley/Zotero).",
            "Visualize o eixo temporal (ano × citações) para enxergar marcos históricos.",
            "Ative o monitoramento para receber alertas de novos artigos publicados em 2026–2028.",
        ],
        "no_projeto_pandora": (
            "Ajuda a evitar surpresas na qualificação (maio/2027) e na defesa (2028) caso saia um artigo muito recente sobre Síndrome de Pandora ou US felino."
        ),
        "cuidados_integridade": (
            "Registre a data de consulta quando atualizar o referencial com artigos trazidos por alertas."
        ),
        "palavras_chave": ["litmaps", "linha do tempo", "tendencias", "alertas", "mapa de literatura"],
        "infografico": "Imagens/Ferramentas-e-Metodo/Ferramentas.jpeg",
    },
    {
        "id": "consensus",
        "nome": "Consensus",
        "etapa": "triagem",
        "etapa_nome": "Triagem e exploração",
        "momentos": ["leitura_ia", "revisao_sistematica"],
        "resumo": "Buscador com IA que resume o grau de consenso em artigos científicos revisados por pares para perguntas específicas.",
        "quando_usar": (
            "Para testar rapidamente uma dúvida pontual de literatura (ex.: relação entre enriquecimento ambiental e recorrência de CIF) e localizar os estudos que a discutem."
        ),
        "quando_nao_usar": (
            "Não copie sínteses do Consensus para a tese nem aceite o medidor de consenso sem abrir os artigos originais."
        ),
        "como_usar": [
            "Formule uma pergunta fechada em inglês técnico.",
            "Filtre por tipo de estudo e ano recente.",
            "Clique nos estudos listados, confira o PDF original e importe os relevantes para o Mendeley/Zotero e para o cofre.",
        ],
        "no_projeto_pandora": (
            "Bom para checar rapidamente se há consenso ou divergência antes de montar um roteiro de parágrafo no Tutor."
        ),
        "cuidados_integridade": (
            "Anote no Registro de uso de IA quando usar para triagem e valide cada afirmação diretamente no PDF."
        ),
        "palavras_chave": ["consensus", "consenso", "pergunta", "evidencias", "ia"],
        "infografico": "Imagens/Ferramentas-e-Metodo/Ferramentas.jpeg",
    },
    {
        "id": "pubmed",
        "nome": "PubMed",
        "etapa": "busca",
        "etapa_nome": "Busca científica",
        "momentos": ["revisao_sistematica"],
        "resumo": "Principal base biomédica e veterinária (NCBI/MEDLINE), com descritores MeSH e exportação padronizada.",
        "quando_usar": (
            "Sempre como base primária para medicina felina, fisiopatologia, eixo HHA, CIF/Síndrome de Pandora e ultrassonografia veterinária."
        ),
        "quando_nao_usar": (
            "Não cobre bem artigos puros de engenharia elétrica, sensores IoT e conferências de computação (use IEEE Xplore/Scopus em complemento)."
        ),
        "como_usar": [
            "Monte a estratégia booleana combinando termos MeSH e palavras livres (ex.: 'feline idiopathic cystitis' OR 'Pandora syndrome' AND ...).",
            "Salve exatamente a string final, os filtros aplicados e a data da busca.",
            "Exporte os resultados (PubMed/NBIB ou CSV) para importar no Rayyan e guardar a cópia bruta em Leitura/Buscas/PubMed/.",
        ],
        "no_projeto_pandora": (
            "Já usada no Protocolo PRISMA 2020 (busca inicial de 14/12 salva em Leitura/Buscas/PubMed/2026-12-14_recuperado/). "
            "Falta consolidar a string/data exata e complementar com Scopus, Web of Science e SciELO."
        ),
        "cuidados_integridade": (
            "Preserve o arquivo bruto exportado e o histórico da string para reprodutibilidade PRISMA 2020."
        ),
        "palavras_chave": ["pubmed", "medline", "mesh", "pmid", "busca", "biomedica", "veterinaria", "prisma"],
        "infografico": "Imagens/Ferramentas-e-Metodo/Ferramentas.jpeg",
    },
    {
        "id": "scopus",
        "nome": "Scopus",
        "etapa": "busca",
        "etapa_nome": "Busca científica",
        "momentos": ["revisao_sistematica"],
        "resumo": "Base multidisciplinar (Elsevier) com ampla cobertura em saúde, medicina veterinária, computação e análise de citações.",
        "quando_usar": (
            "Na Revisão Sistemática PRISMA 2020 (pendente de execução) e para cruzar medicina felina com aprendizado profundo, classe latente e análise de sinais."
        ),
        "quando_nao_usar": (
            "Não misture resultados sem exportar em RIS/BibTeX e deduplicar antes da triagem."
        ),
        "como_usar": [
            "Acesse via Portal de Periódicos CAPES (CAFe/UFC).",
            "Adapte a string do PubMed para a sintaxe TITLE-ABS-KEY(...) do Scopus.",
            "Exporte todos os registros com resumo e DOI em RIS ou BibTeX, salve em Leitura/Buscas/Scopus/ e importe no Rayyan.",
        ],
        "no_projeto_pandora": (
            "Está prevista no Protocolo PRISMA 2020 do cofre e aguarda execução/exportação para fechar a cobertura multidisciplinar."
        ),
        "cuidados_integridade": (
            "Registre a data exata da consulta e o número total bruto retornado antes da remoção de duplicatas."
        ),
        "palavras_chave": ["scopus", "elsevier", "busca", "citacoes", "prisma", "capes", "title-abs-key"],
        "infografico": "Imagens/Ferramentas-e-Metodo/Ferramentas.jpeg",
    },
    {
        "id": "web_of_science",
        "nome": "Web of Science",
        "etapa": "busca",
        "etapa_nome": "Busca científica",
        "momentos": ["revisao_sistematica"],
        "resumo": "Base de alta seletividade com busca avançada, análise de impacto (JCR) e rastreamento de citações.",
        "quando_usar": (
            "Na Revisão Sistemática PRISMA 2020 (pendente de execução) e para verificar fator de impacto e periódicos de referência."
        ),
        "quando_nao_usar": (
            "Não use sozinha: combine com PubMed, Scopus e SciELO conforme seu protocolo."
        ),
        "como_usar": [
            "Acesse via Portal de Periódicos CAPES (CAFe/UFC).",
            "Use a busca avançada (TS=...) espelhando os blocos da estratégia PRISMA.",
            "Exporte em BibTeX/RIS (Full Record), guarde em Leitura/Buscas/WebOfScience/ e envie ao Rayyan.",
        ],
        "no_projeto_pandora": (
            "Prevista no Protocolo PRISMA 2020 do cofre; sua execução fecha o tripé internacional (PubMed + Scopus + Web of Science)."
        ),
        "cuidados_integridade": (
            "Salve a string exata e a coleção consultada (ex.: Core Collection) para relatar nos métodos."
        ),
        "palavras_chave": ["web of science", "wos", "clarivate", "jcr", "busca", "prisma", "impacto"],
        "infografico": "Imagens/Ferramentas-e-Metodo/Ferramentas.jpeg",
    },
    {
        "id": "sciencedirect",
        "nome": "ScienceDirect",
        "etapa": "busca",
        "etapa_nome": "Busca científica",
        "momentos": ["revisao_sistematica", "referencias_pdfs"],
        "resumo": "Plataforma de texto completo da Elsevier (onde estão suas três revistas-alvo A1: CBM, CMPB e BSPC).",
        "quando_usar": (
            "Para baixar textos completos de artigos da Elsevier, ler artigos recentes das suas revistas-alvo e entender o padrão de figuras/métodos aceitos."
        ),
        "quando_nao_usar": (
            "Tem limite de operadores booleanos por busca; para busca sistemática completa prefira Scopus e use o ScienceDirect para obter os PDFs."
        ),
        "como_usar": [
            "Acesse via Portal de Periódicos CAPES (CAFe/UFC).",
            "Pesquise artigos recentes nas revistas-alvo (Computers in Biology and Medicine, CMPB, BSPC) para estudar estrutura e diretrizes.",
            "Baixe o PDF e capture a referência pelo Web Importer do Mendeley ou Zotero.",
        ],
        "no_projeto_pandora": (
            "As 3 revistas-alvo A1 definidas em 17/12/2026 são da Elsevier; ler artigos recentes delas no ScienceDirect alinha o formato dos seus manuscritos."
        ),
        "cuidados_integridade": (
            "Os PDFs baixados ficam somente no cofre local (nunca no repositório público do GitHub)."
        ),
        "palavras_chave": ["sciencedirect", "elsevier", "texto completo", "cbm", "cmpb", "bspc", "revista"],
        "infografico": "Imagens/Ferramentas-e-Metodo/Ferramentas.jpeg",
    },
    {
        "id": "ieee_xplore",
        "nome": "IEEE Xplore",
        "etapa": "busca",
        "etapa_nome": "Busca científica",
        "momentos": ["revisao_sistematica", "dados_codigo"],
        "resumo": "Base essencial para engenharia, IA, visão computacional, processamento de sinais (ECG/VFC), IoT e sensores.",
        "quando_usar": (
            "Para buscar métodos de deep learning em ultrassom (Artigo 3), processamento de sinais/1D-CNN (Artigo 2) e arquitetura de sensores IoT (fase pós-qualificação)."
        ),
        "quando_nao_usar": (
            "Não espere encontrar literatura clínica veterinária aqui; use PubMed para a parte clínica."
        ),
        "como_usar": [
            "Acesse via Portal de Periódicos CAPES (CAFe/UFC).",
            "Busque por combinações técnicas (ex.: ultrasound segmentation bladder CNN, 1D-CNN HRV attention, IoT pet monitoring).",
            "Exporte citações em BibTeX e salve os PDFs selecionados no cofre.",
        ],
        "no_projeto_pandora": (
            "Fortalece o Núcleo 2 (tecnologia, IA, sensores) e a aderência dos artigos à área de Engenharias IV (PPGEE/UFC)."
        ),
        "cuidados_integridade": (
            "Ao adaptar métricas ou arquiteturas de artigos IEEE, cite a fonte original com página e valide se o domínio (humano vs. felino) exige cautela."
        ),
        "palavras_chave": ["ieee", "ieee xplore", "iot", "sensores", "engenharia", "visao computacional", "cnn", "ecg", "sinais"],
        "infografico": "Imagens/Ferramentas-e-Metodo/Ferramentas.jpeg",
    },
    {
        "id": "perplexity",
        "plano_gratis": "Você já tem.",
        "nome": "Perplexity",
        "etapa": "busca",
        "etapa_nome": "Busca científica",
        "momentos": ["leitura_ia"],
        "resumo": "Buscador com IA que responde citando as páginas de onde tirou a resposta.",
        "quando_usar": "Para contextualizar o tema da Introdução e descobrir fontes atuais ou artigos difíceis de achar.",
        "quando_nao_usar": "Não é busca sistemática (PRISMA). Não cite a resposta dele nem referência que você não abriu.",
        "como_usar": [
            "Faça uma pergunta curta e peça fontes revisadas por pares.",
            "Abra cada fonte e confira no PDF original antes de guardar no Zotero.",
            "Anote o uso no Registro de uso de IA do cofre.",
        ],
        "no_projeto_pandora": "Já registrado no cofre em 14/12/2026, para procurar artigos.",
        "cuidados_integridade": "Não envie dado de tutor, gato ou prontuário (LGPD). Declare o uso (Portaria CAPES 494/2026, art. 14).",
        "palavras_chave": ["perplexity", "fontes atuais", "contextualizar"],
        "infografico": "Imagens/Ferramentas-e-Metodo/FerramentasIA.jpeg",
    },
    {
        "id": "google_academico",
        "nome": "Google Acadêmico",
        "etapa": "busca",
        "etapa_nome": "Busca científica",
        "momentos": ["revisao_sistematica", "referencias_pdfs"],
        "resumo": "Busca ampla e gratuita para ponto de partida, localização de PDFs abertos, teses e rastreamento de quem citou um estudo.",
        "quando_usar": (
            "Para exploração inicial, localizar PDFs em acesso aberto, checar 'Citado por' de um artigo antigo e encontrar literatura cinzenta/teses."
        ),
        "quando_nao_usar": (
            "Não use como base principal isolada de revisão sistemática (os resultados não são totalmente reprodutíveis nem exportáveis em lote com rigor PRISMA)."
        ),
        "como_usar": [
            "Use aspas para termos exatos ('Pandora syndrome' 'feline') e filtre por período.",
            "Use o link 'Citado por' para ver estudos recentes que citam um artigo clássico do acervo.",
            "Confira sempre o DOI/revista na página da editora antes de confiar na citação pronta do Google Acadêmico (que costuma ter erros de formatação).",
        ],
        "no_projeto_pandora": (
            "Já funciona como fallback público do Painel Web quando o servidor local de PDFs está desligado."
        ),
        "cuidados_integridade": (
            "Nunca copie a referência automática do botão 'Citar' do Google Acadêmico sem conferir contra o PDF e a NBR 6023:2018."
        ),
        "palavras_chave": ["google academico", "google scholar", "scholar", "busca", "citado por", "pdf"],
        "infografico": "Imagens/Ferramentas-e-Metodo/Ferramentas.jpeg",
    },
    {
        "id": "paperpal",
        "plano_gratis": "Tem plano grátis (consulta em 27/12/2026): 200 sugestões de correção de linguagem por mês e uso limitado das outras funções; funções de IA até 5 vezes por dia.",
        "nome": "Paperpal",
        "etapa": "escrita",
        "etapa_nome": "Escrita acadêmica",
        "momentos": ["escrita_abnt"],
        "resumo": "Revisor de linguagem para texto acadêmico. A página oficial confirma inglês (EUA e Reino Unido); português NÃO CONFIRMADO.",
        "quando_usar": "No fim, com o texto estável: revisar o Abstract e os manuscritos em inglês que você escreveu.",
        "quando_nao_usar": "Não use as funções que escrevem, reescrevem ou parafraseiam: o texto é seu.",
        "como_usar": [
            "Crie a conta grátis no site oficial do Paperpal.",
            "Cole só o trecho que você escreveu e olhe apenas as sugestões de linguagem.",
            "Aceite ou recuse uma por uma e confira se o sentido não mudou.",
            "Anote o uso no Registro de uso de IA do cofre.",
        ],
        "no_projeto_pandora": "Parte Resumo (Abstract). Também serve aos Artigos 1, 2 e 3 em inglês.",
        "cuidados_integridade": "Não envie dado de tutor, gato ou prontuário (LGPD). Antes de colar texto ainda não publicado, leia a política de privacidade do serviço.",
        "palavras_chave": ["paperpal", "abstract", "linguagem", "ingles", "revisar o resumo"],
        "infografico": "",
    },
    {
        "id": "overleaf",
        "nome": "Overleaf (LaTeX + abntex2)",
        "etapa": "escrita",
        "etapa_nome": "Escrita acadêmica",
        "momentos": ["escrita_abnt"],
        "resumo": "Editor LaTeX online para escrever tese em normas ABNT/UFC (pacote abntex2) e artigos Elsevier (template elsarticle) com .bib automático.",
        "quando_usar": (
            "Na redação e formatação final da Qualificação (31/05/2027), da Tese (UFC) e dos manuscritos dos Artigos 1, 2 e 3 (Elsevier), especialmente com fórmulas, tabelas e muitas referências."
        ),
        "quando_nao_usar": (
            "Se o orientador pedir revisão em arquivo .docx com controle de alterações, use Word + Mendeley Cite nessa rodada e mantenha a fonte organizada."
        ),
        "como_usar": [
            "Crie um projeto no Overleaf usando o template oficial da BU/UFC (abntex2) para a qualificação/tese, ou o template elsarticle para os artigos Elsevier.",
            "Suba o arquivo .bib exportado do Mendeley, Zotero ou do cofre (export_limpo.bib / referencias_us_segmentacao_2026.bib).",
            "No preâmbulo ABNT, use \\usepackage[alf]{abntex2cite} e cite no texto com \\cite{chave} ou \\citeonline{chave}.",
            "Gere o PDF compilado e compartilhe o link de leitura/comentário com o orientador.",
        ],
        "no_projeto_pandora": (
            "O cofre já gera arquivos .bib prontos (ex.: txt/referencias_us_segmentacao_2026.bib para o Artigo 3). "
            "Você escreve o trecho com suas palavras, revisa no Tutor Socrático e leva o texto revisado ao Overleaf."
        ),
        "cuidados_integridade": (
            "Não cole texto gerado por IA no Overleaf; confira se todas as chaves \\cite{} existem no .bib e correspondem a PDFs lidos."
        ),
        "palavras_chave": [
            "overleaf", "latex", "abntex2", "abnt", "elsarticle", "escrever", "escrita", "qualificacao", "tese", "manuscrito", "bib",
        ],
        "infografico": "Imagens/Ferramentas-e-Metodo/Ferramentas.jpeg",
    },
    {
        "id": "notebooklm",
        "plano_gratis": "Você já tem.",
        "nome": "NotebookLM",
        "etapa": "ia_apoio",
        "etapa_nome": "IA para apoio à pesquisa",
        "momentos": ["leitura_ia"],
        "resumo": "Ambiente de estudo baseado exclusivamente nos PDFs que você envia, útil para comparar artigos, criar guias de estudo, perguntas e mapas mentais.",
        "quando_usar": (
            "Para estudar um conjunto de 5 a 15 PDFs do mesmo núcleo (ex.: ultrassom de adrenais ou fisiopatologia da CIF), comparar métodos e gerar roteiros de revisão oral."
        ),
        "quando_nao_usar": (
            "Não use para redigir parágrafos da tese ou dos artigos, e nunca suba planilhas com dados identificáveis de tutores/pacientes (LGPD)."
        ),
        "como_usar": [
            "Crie um caderno temático (ex.: 'Artigo 3 — Segmentação US' ou 'Qualificação — Núcleo 1').",
            "Suba apenas os PDFs já selecionados daquele tema.",
            "Peça comparações entre estudos, listas de conceitos-chave ou perguntas de estudo (para praticar recuperação ativa).",
            "Confira cada citação clicando nos números de fonte no NotebookLM e validando na página do PDF original.",
        ],
        "no_projeto_pandora": (
            "O Painel Local já possui integração (notebook_bridge.py / notebooklm.html) e o Tutor Socrático complementa o NotebookLM checando seu texto escrito contra o acervo local."
        ),
        "cuidados_integridade": (
            "Portaria CAPES 494/2026 (arts. 14, 30 e 31): use apenas para estudo/comparação, nunca como autor do texto, e registre o uso em Notas/Registro de uso de IA.md."
        ),
        "palavras_chave": ["notebooklm", "notebook lm", "estudar", "comparar pdfs", "mapa mental", "guia de estudo", "ia"],
        "infografico": "Imagens/Ferramentas-e-Metodo/Ferramentas.jpeg",
    },
    {
        "id": "chatgpt",
        "nome": "ChatGPT / IAs externas de apoio",
        "etapa": "ia_apoio",
        "etapa_nome": "IA para apoio à pesquisa",
        "momentos": ["leitura_ia", "dados_codigo"],
        "resumo": "Apoio para esclarecer conceitos, discutir estrutura lógica, depurar código Python/LaTeX e planejar etapas — nunca para escrever a tese.",
        "quando_usar": (
            "Para destravar um conceito estatístico/técnico (ex.: classe latente, RQA, PyTorch), depurar um erro de código ou revisar a clareza de um roteiro."
        ),
        "quando_nao_usar": (
            "Nunca peça para escrever/reescrever seções da qualificação, tese ou artigos; nunca envie dados clínicos/pessoais identificáveis do HV-UECE ou de tutores; nunca confie em referências geradas de memória."
        ),
        "como_usar": [
            "Use prompts de aprendizagem ('explique o conceito X', 'quais perguntas uma banca faria sobre o método Y?', 'por que este erro ocorre no PyTorch?').",
            "Para revisar parágrafos seus ou checar citações do acervo, prefira o Tutor Socrático local (GPU, porta 8000), que consulta seus PDFs sem enviar dados para fora.",
            "Registre a data, a ferramenta e a finalidade em Notas/Registro de uso de IA.md.",
        ],
        "no_projeto_pandora": (
            "O Painel IA Local (porta 8000) tem o botão 'Copiar Recorte / Dossiê para Nuvem' na Aba 2 e o fluxo "
            "'Preparar Dossiê para IA' + 'Validar correção da IA no PDF' na Aba 4 (Conferir Fichamento), permitindo "
            "resolver erros de fichamento com IA externa (Claude/ChatGPT/Gemini) e validar de volta contra o PDF original."
        ),
        "cuidados_integridade": (
            "Regra do Romulo + Portaria CAPES 494/2026 (arts. 14 e 30) + LGPD: autoria exclusiva do pesquisador, zero dado pessoal em nuvem e declaração obrigatória."
        ),
        "palavras_chave": ["chatgpt", "ia", "perplexity", "claude", "apoio", "conceito", "duvida", "prompt"],
        "infografico": "Imagens/Ferramentas-e-Metodo/Ferramentas.jpeg",
    },
    {
        "id": "claude",
        "plano_gratis": "Tem plano grátis (consulta em 27/12/2026), com limite de uso a cada 5 horas e por semana. Você já usa o Claude.",
        "nome": "Claude",
        "etapa": "ia_apoio",
        "etapa_nome": "IA para apoio à pesquisa",
        "momentos": ["leitura_ia", "escrita_abnt"],
        "resumo": "Assistente de IA para discutir ideias, levantar objeções e conferir texto contra as fontes.",
        "quando_usar": "Na Discussão: pedir objeções e perguntas de banca, e conferir citações com a skill auditoria-de-citacoes.",
        "quando_nao_usar": "Não peça para interpretar os resultados por você nem para escrever a discussão: regra do seu cofre (Portaria CAPES 494/2026).",
        "como_usar": [
            "Escreva primeiro a sua interpretação.",
            "Peça objeções, explicações concorrentes e o que falta na comparação com a literatura.",
            "Para conferir citações, use a skill auditoria-de-citacoes no seu texto.",
            "Anote o uso no Registro de uso de IA do cofre.",
        ],
        "no_projeto_pandora": "Parte Discussão. Você já usa o Claude e o Claude Code no projeto.",
        "cuidados_integridade": "Não envie dado de tutor, gato ou prontuário (LGPD). Declare o uso (Portaria CAPES 494/2026, art. 14).",
        "palavras_chave": ["claude", "objecoes", "arguicao"],
        "infografico": "",
    },
    {
        "id": "python_stack",
        "nome": "Python + Pandas + Scikit-learn + PyTorch / TensorFlow",
        "etapa": "dados_codigo",
        "etapa_nome": "Análise de dados e IA",
        "momentos": ["dados_codigo"],
        "resumo": "Pilha principal de ciência de dados e aprendizado profundo para auditoria da base HV-UECE, modelos estatísticos e CNNs.",
        "quando_usar": (
            "Na auditoria da base retrospectiva (Pandas), na análise de classe latente do Artigo 1, no processamento de R-R / RQA / 1D-CNN do Artigo 2 e na segmentação de ultrassom (PyTorch na RTX 5060 Ti) do Artigo 3."
        ),
        "quando_nao_usar": (
            "Não rode experimentos definitivos sem fixar sementes aleatórias, separar treino/validação/teste por animal (evitar vazamento de dados) e registrar versões."
        ),
        "como_usar": [
            "No Artigo 3 (C:\\Users\\rcmin\\Projetos\\artigo3-us-pandora), comece pela importação, auditoria e anonimização (src/importacao_auditoria.py).",
            "Use Pandas para auditar gatos únicos, visitas repetidas, classes e dados faltantes antes de qualquer modelagem.",
            "Use PyTorch com CUDA na sua RTX 5060 Ti 16 GB para segmentação de bexiga/adrenais e modelos multimodais, e Scikit-learn para métricas, validação cruzada e baselines.",
            "Salve métricas, hiperparâmetros e gráficos de explicabilidade (Grad-CAM, SHAP) seguindo o checklist TRIPOD+AI.",
        ],
        "no_projeto_pandora": (
            "Frente ativa prioritária: o código do Artigo 3 fica em C:\\Users\\rcmin\\Projetos\\artigo3-us-pandora (fora do cofre Obsidian, que guarda apenas teoria e documentos)."
        ),
        "cuidados_integridade": (
            "Anonimize exames/prontuários antes do processamento (LGPD); se usar aumento de dados ou dado sintético, declare e explique o método (Portaria CAPES 494/2026, art. 30, II)."
        ),
        "palavras_chave": [
            "python", "pandas", "scikit-learn", "sklearn", "pytorch", "tensorflow", "deep learning", "machine learning",
            "cnn", "segmentacao", "ultrassom", "artigo 3", "artigo 2", "artigo 1", "dados", "gpu", "rtx", "xai", "grad-cam",
        ],
        "infografico": "Imagens/Ferramentas-e-Metodo/Ferramentas.jpeg",
    },
    {
        "id": "google_colab",
        "nome": "Google Colab",
        "etapa": "dados_codigo",
        "etapa_nome": "Análise de dados e IA",
        "momentos": ["dados_codigo"],
        "resumo": "Notebooks Python na nuvem com GPU e compartilhamento rápido por link.",
        "quando_usar": (
            "Para testes exploratórios rápidos, tutoriais ou compartilhar um notebook reprodutível com o orientador usando apenas dados públicos ou totalmente anonimizados."
        ),
        "quando_nao_usar": (
            "Não suba dados brutos do HV-UECE sem anonimização/autorização; para treino pesado local, sua RTX 5060 Ti 16 GB é mais rápida e mantém tudo privado."
        ),
        "como_usar": [
            "Crie notebooks pequenos e autoexplicativos (um experimento por notebook).",
            "Fixe versões das bibliotecas no início e conecte ao GitHub para manter histórico.",
            "Exporte figuras em alta resolução (300 DPI) para usar nos artigos.",
        ],
        "no_projeto_pandora": (
            "Complemento portátil à sua estação local (RTX 5060 Ti), útil para demonstrações ao orientador."
        ),
        "cuidados_integridade": (
            "Nunca coloque dados identificáveis de tutores ou prontuários não anonimizados no Colab/Drive (LGPD)."
        ),
        "palavras_chave": ["colab", "google colab", "notebook", "jupyter", "gpu", "nuvem", "experimento"],
        "infografico": "Imagens/Ferramentas-e-Metodo/Ferramentas.jpeg",
    },
    {
        "id": "github_copilot",
        "nome": "GitHub + Copilot",
        "etapa": "dados_codigo",
        "etapa_nome": "Análise de dados e IA",
        "momentos": ["dados_codigo", "controle"],
        "resumo": "Versionamento Git, organização de repositórios, backup de código, reprodutibilidade e apoio de IA na programação.",
        "quando_usar": (
            "Em todo o código da pesquisa: artigo3-us-pandora, painel S-ndrome-Pandora e sistema-diagnostico-pandora_01 — e para disponibilizar código reprodutível na submissão dos artigos."
        ),
        "quando_nao_usar": (
            "Nunca suba PDFs com direitos autorais, chaves de API, nem dados brutos de pacientes/tutores para repositórios públicos no GitHub."
        ),
        "como_usar": [
            "Mantenha um repositório separado para cada frente de código (sem misturar com o cofre Obsidian).",
            "Faça commits pequenos e descritivos a cada etapa validada (ex.: 'auditoria de prontuários', 'pipeline U-Net bexiga').",
            "Use .gitignore rigoroso para dados brutos, pesos gigantes e credenciais, e mantenha testes automatizados.",
            "Use o Copilot como apoio de codificação/debug, sempre revisando a lógica estatística e científica do código.",
        ],
        "no_projeto_pandora": (
            "Já é a base do Painel Web (GitHub Pages) e do repositório do Artigo 3. Garante a transparência exigida por revistas A1 (Elsevier / TRIPOD+AI)."
        ),
        "cuidados_integridade": (
            "Separe código (público ou privado no GitHub) de PDFs protegidos e dados clínicos (sempre locais e fora do Git público)."
        ),
        "palavras_chave": ["github", "git", "copilot", "codigo", "versionamento", "reprodutibilidade", "repositorio", "commit"],
        "infografico": "Imagens/Ferramentas-e-Metodo/Ferramentas de Apoio.jpeg",
    },
    {
        "id": "biorender",
        "nome": "BioRender",
        "etapa": "figuras",
        "etapa_nome": "Figuras, diagramas e visuais",
        "momentos": ["figuras_slides", "escrita_abnt"],
        "resumo": "Criação de figuras científicas profissionais na área biomédica e veterinária.",
        "quando_usar": (
            "Para ilustrar a fisiopatologia da Síndrome de Pandora (eixo HHA, estresse crônico, bexiga, adrenais) na Qualificação e o Graphical Abstract exigido pelas revistas Elsevier."
        ),
        "quando_nao_usar": (
            "Não use para gráficos estatísticos gerados a partir de dados reais (esses devem sair do Python/matplotlib/seaborn para fidelidade numérica)."
        ),
        "como_usar": [
            "Desenhe primeiro o rascunho da mensagem principal da figura (o que o leitor precisa entender em 10 segundos).",
            "Use ícones padronizados de anatomia/biologia e paleta sóbria com boa legibilidade em impressão.",
            "Exporte em alta resolução (300 DPI / TIFF ou PNG) e verifique a licença de publicação exigida pela revista.",
        ],
        "no_projeto_pandora": (
            "Ideal para o Graphical Abstract dos Artigos 1, 2 e 3 (Elsevier) e para a seção de fundamentação biológica da Qualificação."
        ),
        "cuidados_integridade": (
            "Toda ilustração científica deve citar a fonte ou indicar 'Elaborado pelo autor com BioRender' conforme a licença do plano."
        ),
        "palavras_chave": ["biorender", "figura", "figuras", "ilustracao", "graphical abstract", "fisiopatologia", "anatomia", "bexiga", "adrenais"],
        "infografico": "Imagens/Ferramentas-e-Metodo/Ferramentas.jpeg",
    },
    {
        "id": "diagrams_net",
        "nome": "diagrams.net (draw.io)",
        "etapa": "figuras",
        "etapa_nome": "Figuras, diagramas e visuais",
        "momentos": ["figuras_slides", "revisao_sistematica", "dados_codigo"],
        "resumo": "Ferramenta gratuita para fluxogramas, arquiteturas de sistemas, pipelines de IA e protocolos experimentais.",
        "quando_usar": (
            "Para montar o fluxograma PRISMA 2020, a arquitetura multimodal do Artigo 3 (anamnese + US bexiga/adrenais → CNN), o pipeline de VFC/1D-CNN do Artigo 2 e a arquitetura IoT."
        ),
        "quando_nao_usar": (
            "Se quiser diagramas versionados em texto puro dentro de notas Markdown/Obsidian, o Mermaid pode ser mais rápido."
        ),
        "como_usar": [
            "Abra app.diagrams.net (ou extensão local) e salve o arquivo editável (.drawio) junto aos artefatos do projeto.",
            "Use alinhamento em grade, caixas consistentes e setas claras mostrando entrada → processamento → saída.",
            "Exporte em SVG (para LaTeX/Overleaf) ou PNG 300 DPI (para Word/slides).",
        ],
        "no_projeto_pandora": (
            "Excelente para gerar figuras editáveis das arquiteturas de Engenharia/IA exigidas pelas revistas Elsevier (CBM, CMPB, BSPC)."
        ),
        "cuidados_integridade": (
            "Os números no fluxograma PRISMA e nas camadas do modelo devem bater exatamente com os scripts e tabelas do manuscrito."
        ),
        "palavras_chave": ["diagrams.net", "draw.io", "drawio", "fluxograma", "arquitetura", "pipeline", "prisma", "diagrama"],
        "infografico": "Imagens/Ferramentas-e-Metodo/Ferramentas.jpeg",
    },
    {
        "id": "mermaid",
        "nome": "Mermaid",
        "etapa": "figuras",
        "etapa_nome": "Figuras, diagramas e visuais",
        "momentos": ["figuras_slides", "dados_codigo"],
        "resumo": "Diagramas e fluxogramas escritos em código dentro de Markdown, Obsidian, GitHub e documentação técnica.",
        "quando_usar": (
            "Para documentar fluxos rápidos dentro do cofre Obsidian, READMEs do GitHub e roteiros de estudo sem sair do editor de texto."
        ),
        "quando_nao_usar": (
            "Para figuras finais muito complexas de revistas Elsevier, o diagrams.net ou BioRender dão controle visual mais fino."
        ),
        "como_usar": [
            "Abra um bloco ```mermaid na nota do Obsidian ou no README do GitHub.",
            "Use 'flowchart TD' ou 'flowchart LR' para desenhar etapas do método ou do pipeline de dados.",
            "Exporte como SVG se quiser levar o diagrama para o Overleaf ou slides.",
        ],
        "no_projeto_pandora": (
            "Funciona nativamente no seu cofre Obsidian e nos repositórios GitHub do projeto."
        ),
        "cuidados_integridade": (
            "Mantenha o diagrama sincronizado com a versão real do protocolo ou código descrito."
        ),
        "palavras_chave": ["mermaid", "markdown", "obsidian", "diagrama", "fluxo", "codigo"],
        "infografico": "Imagens/Ferramentas-e-Metodo/Ferramentas.jpeg",
    },
    {
        "id": "canva",
        "nome": "Canva",
        "etapa": "figuras",
        "etapa_nome": "Figuras, diagramas e visuais",
        "momentos": ["figuras_slides"],
        "resumo": "Design ágil de apresentações, slides de qualificação, infográficos de estudo e materiais visuais.",
        "quando_usar": (
            "Para preparar os slides da apresentação da Qualificação (31/05/2027), reuniões com o orientador e infográficos de síntese visual."
        ),
        "quando_nao_usar": (
            "Evite usar Canva para gráficos científicos com dados estatísticos (use Python) ou diagramas técnicos de engenharia que exigem vetor preciso (use draw.io/SVG)."
        ),
        "como_usar": [
            "Defina uma paleta única e fontes legíveis (mínimo 18 pt em slides de banca).",
            "Coloque uma ideia central por slide, destacando resultados visuais e esquemas em vez de blocos longos de texto.",
            "Exporte em PDF para apresentar sem risco de desconfiguração.",
        ],
        "no_projeto_pandora": (
            "Ótimo para os slides da qualificação e para resumos visuais como os infográficos já guardados na galeria do Painel."
        ),
        "cuidados_integridade": (
            "Em apresentações para o orientador e banca, cite os artigos por autor, ano e título (nunca pelos códigos internos #51, N40 do inventário)."
        ),
        "palavras_chave": ["canva", "slides", "apresentacao", "infografico", "qualificacao", "defesa"],
        "infografico": "Imagens/Ferramentas-e-Metodo/Ferramentas.jpeg",
    },
    {
        "id": "figma",
        "nome": "Figma",
        "etapa": "figuras",
        "etapa_nome": "Figuras, diagramas e visuais",
        "momentos": ["figuras_slides", "dados_codigo"],
        "resumo": "Design de interfaces, protótipos de telas, layouts de dashboards e composição vetorial de alta precisão.",
        "quando_usar": (
            "Quando for desenhar o protótipo da interface do sistema de apoio ao diagnóstico clínico ou dashboards de monitoramento IoT."
        ),
        "quando_nao_usar": (
            "Não precisa abrir o Figma para fluxogramas simples (use draw.io) nem para slides rápidos (use Canva)."
        ),
        "como_usar": [
            "Crie frames representando as telas do sistema (entrada de anamnese, upload de ultrassom, visualização de explicabilidade).",
            "Exporte os mockups em SVG/PNG para ilustrar a arquitetura de software na tese ou no Artigo 3.",
        ],
        "no_projeto_pandora": (
            "Conecta com o sistema-diagnostico-pandora_01 e com a apresentação visual de dashboards do projeto."
        ),
        "cuidados_integridade": (
            "Em telas de exemplo/mockups para publicação, use somente dados fictícios e indique claramente que se trata de exemplo ilustrativo."
        ),
        "palavras_chave": ["figma", "interface", "prototipo", "dashboard", "ui", "mockup"],
        "infografico": "Imagens/Ferramentas-e-Metodo/Ferramentas.jpeg",
    },
    {
        "id": "produtividade_nuvem",
        "nome": "Controle do Projeto e Nuvem (OneDrive IFCE, Google Drive, Notion/Trello/Todoist)",
        "etapa": "controle",
        "etapa_nome": "Controle do projeto e produtividade",
        "momentos": ["controle"],
        "resumo": "Sincronização, backup seguro e organização de metas, tarefas, cronograma e arquivos da pesquisa.",
        "quando_usar": (
            "Continuamente ao longo do doutorado para garantir backup do cofre, acompanhar prazos (orientador 02/01/2027, CEUA maio/2027, qualificação 31/05/2027) e quebrar metas em ações semanais."
        ),
        "quando_nao_usar": (
            "Evite espalhar a mesma lista de tarefas em 4 aplicativos diferentes; escolha um núcleo central (no seu caso, Cofre Obsidian + Painel Pandora) e use os outros apenas para o que fazem melhor."
        ),
        "como_usar": [
            "Mantenha o cofre sincronizado no OneDrive - IFCE e o backup quinzenal ativo (Ligar backup do cofre.bat).",
            "Use o Google Drive privado para guardar as traduções em PDF vinculadas ao painel (sem publicar no GitHub).",
            "Use a aba Metas do Painel Pandora para acompanhar entregas e o Pomodoro na aba Estudo para blocos de foco; recorra a Todoist/Trello/Notion só se quiser lembretes móveis extras.",
        ],
        "no_projeto_pandora": (
            "Já opera de forma integrada: OneDrive IFCE sincroniza o cofre, Google Drive guarda traduções privadas e o Painel Pandora centraliza metas, fichamentos e progresso."
        ),
        "cuidados_integridade": (
            "Verifique permissões de compartilhamento na nuvem para que PDFs com direitos autorais e dados clínicos fiquem sempre privados."
        ),
        "palavras_chave": [
            "notion", "trello", "todoist", "onedrive", "google drive", "drive", "backup",
            "produtividade", "cronograma", "metas", "controle", "organizar",
        ],
        "infografico": "Imagens/Ferramentas-e-Metodo/Ferramentas.jpeg",
    },
    {
        "id": "journals_orcid",
        "nome": "Journals (Qualis/CAPES, JCR, Scimago) + ORCID",
        "etapa": "publicacao",
        "etapa_nome": "Publicação e divulgação",
        "momentos": ["publicacao", "escrita_abnt"],
        "resumo": "Seleção e verificação de periódicos (Qualis/CAPES, JCR, Scimago) e identificador único de pesquisador (ORCID).",
        "quando_usar": (
            "Antes de formatar cada manuscrito (para conferir Guide for Authors, limite de palavras, estilo de referências e checklist TRIPOD+AI/PRISMA) e no momento da submissão (ORCID obrigatório)."
        ),
        "quando_nao_usar": (
            "Não espere terminar o artigo inteiro para ler o Guide for Authors da revista-alvo; consulte antes de fechar estrutura e figuras."
        ),
        "como_usar": [
            "Mantenha seu perfil ORCID atualizado (afiliação UFC, formação e produções) e vinculado à conta Elsevier/Editorial Manager.",
            "Consulte o Guide for Authors das suas 3 revistas-alvo A1: Computers in Biology and Medicine (Artigo 3), Computer Methods and Programs in Biomedicine (Artigo 1) e Biomedical Signal Processing and Control (Artigo 2).",
            "Confirme os requisitos de declaração de uso de IA, disponibilidade de código/dados e aprovação ética (CEUA) de cada periódico.",
        ],
        "no_projeto_pandora": (
            "Suas 3 revistas-alvo A1 (Engenharias IV) já estão definidas em contexto_mestre.md; o ORCID e o Guide for Authors preparam a submissão sem retrabalho."
        ),
        "cuidados_integridade": (
            "Siga exatamente a política de declaração de IA da Elsevier e da Portaria CAPES 494/2026 (art. 14) na carta de submissão e no manuscrito."
        ),
        "palavras_chave": [
            "orcid", "qualis", "capes", "jcr", "scimago", "journals", "revista", "periodico", "submissao", "publicacao", "a1",
        ],
        "infografico": "Imagens/Ferramentas-e-Metodo/Ferramentas.jpeg",
    },
    {
        "id": "divulgacao_cientifica",
        "nome": "ResearchGate, Academia.edu e LinkedIn",
        "etapa": "publicacao",
        "etapa_nome": "Publicação e divulgação",
        "momentos": ["publicacao"],
        "resumo": "Divulgação científica e networking com pesquisadores após a publicação dos artigos ou da tese.",
        "quando_usar": (
            "Depois que um artigo for aceito/publicado (ou na defesa), para divulgar resultados, compartilhar links oficiais (DOI) e conectar com grupos de medicina felina e IA."
        ),
        "quando_nao_usar": (
            "Nunca suba PDF de artigo publicado em revista fechada sem conferir a política de direitos autorais da editora (use o link do DOI ou versão aceita permitida)."
        ),
        "como_usar": [
            "Cadastre a publicação via DOI no ResearchGate e no LinkedIn, mantendo vínculo com o ORCID.",
            "Escreva um resumo acessível em linguagem clara sobre o impacto clínico e tecnológico da pesquisa.",
        ],
        "no_projeto_pandora": (
            "Entra na etapa final de visibilidade dos Artigos 1, 2 e 3 e da tese defendida na UFC."
        ),
        "cuidados_integridade": (
            "Respeite embargo e direitos autorais da editora (Elsevier) antes de disponibilizar o PDF completo em redes acadêmicas."
        ),
        "palavras_chave": ["researchgate", "academia.edu", "linkedin", "divulgacao", "publicar", "networking"],
        "infografico": "Imagens/Ferramentas-e-Metodo/Ferramentas.jpeg",
    },
)

MOMENTOS_TESE: tuple[dict, ...] = (
    {"id": "revisao_sistematica", "rotulo": "Revisão Sistemática (PRISMA 2020)"},
    {"id": "referencias_pdfs", "rotulo": "Organizar PDFs e Referências"},
    {"id": "leitura_ia", "rotulo": "Ler e Extrair Evidências"},
    {"id": "escrita_abnt", "rotulo": "Escrever Qualificação / Artigos"},
    {"id": "dados_codigo", "rotulo": "Artigo 3 (US) / Dados / Código"},
    {"id": "figuras_slides", "rotulo": "Figuras, Fluxogramas e Slides"},
    {"id": "controle", "rotulo": "Controle do Projeto e Backup"},
    {"id": "publicacao", "rotulo": "Submissão e Divulgação"},
)


def _norm(texto: str) -> str:
    bruto = unicodedata.normalize("NFD", str(texto or "").lower())
    sem_acento = "".join(ch for ch in bruto if unicodedata.category(ch) != "Mn")
    return re.sub(r"\s+", " ", sem_acento).strip()


def listar_catalogo() -> dict:
    """Devolve o catálogo completo para a API e a interface."""
    return {
        "etapas": list(ETAPAS_FLUXO),
        "momentos": list(MOMENTOS_TESE),
        "partes": list(PARTES_TESE),
        "ferramentas": list(FERRAMENTAS),
    }


def buscar_ferramentas_relevantes(consulta: str, max_itens: int = 4) -> list[dict]:
    """Seleciona as ferramentas mais relevantes para a dúvida ou etapa informada (0 GPU)."""
    q = _norm(consulta)
    if not q:
        # Padrão focado nas frentes ativas: Mendeley, Rayyan, Overleaf e Python/PyTorch
        padrao = ("mendeley", "rayyan", "overleaf", "python_stack")
        mapa = {f["id"]: f for f in FERRAMENTAS}
        return [mapa[fid] for fid in padrao[:max_itens] if fid in mapa]

    tokens_q = set(re.findall(r"[a-z0-9]+", q))
    # Pergunta sobre a ferramenta de uma parte da tese ("qual ferramenta na metodologia?")
    pede_ferramenta = bool(tokens_q & {"ferramenta", "ferramentas", "ia", "parte", "secao", "capitulo"})
    da_parte = {
        fid
        for p in PARTES_TESE
        if pede_ferramenta and tokens_q & set(p["termos"])
        for fid in p["ferramentas"]
    }
    pontuadas: list[tuple[int, int, dict]] = []
    for idx, f in enumerate(FERRAMENTAS):
        score = 30 if f["id"] in da_parte else 0
        nome_n = _norm(f["nome"])
        if f["id"].replace("_", " ") in q or nome_n in q:
            score += 20
        for kw in f.get("palavras_chave", ()):
            kw_n = _norm(kw)
            if kw_n and kw_n in q:
                score += 8 if " " in kw_n else 5
            elif kw_n in tokens_q:
                score += 4
        texto_aux = _norm(f"{f['etapa_nome']} {f['resumo']} {f['quando_usar']}")
        for tok in tokens_q:
            if len(tok) >= 4 and tok in texto_aux:
                score += 1
        if score > 0:
            pontuadas.append((score, -idx, f))

    if not pontuadas:
        padrao = ("mendeley", "rayyan", "overleaf", "python_stack")
        mapa = {f["id"]: f for f in FERRAMENTAS}
        return [mapa[fid] for fid in padrao[:max_itens] if fid in mapa]

    pontuadas.sort(key=lambda item: (item[0], item[1]), reverse=True)
    return [item[2] for item in pontuadas[: max(1, int(max_itens))]]


def _linhas_parte(f: dict) -> str:
    """Linhas de custo e de parte da tese de uma ficha (vazio quando não há)."""
    linhas = ""
    if f.get("plano_gratis"):
        linhas += f"- Custo: {f['plano_gratis']}\n"
    for p in PARTES_TESE:
        if f["id"] in p["ferramentas"]:
            linhas += f"- Parte da tese: {p['parte']}. {p['funcao']}\n"
    return linhas


def formatar_contexto_ferramentas(ferramentas: list[dict], max_chars: int = 4500) -> str:
    """Formata fichas de ferramentas para o prompt do Tutor respeitando o teto de caracteres."""
    if not ferramentas:
        return ""
    mapa_partes = "Ferramenta por parte da tese: " + "; ".join(f"{p['parte']}: {p['rotulo']}" for p in PARTES_TESE) + "."
    blocos: list[str] = [mapa_partes]
    total = len(mapa_partes)
    for f in ferramentas:
        passos = "; ".join(f"{i + 1}) {p}" for i, p in enumerate(f.get("como_usar", ())))
        bloco = (
            f"### {f['nome']} ({f['etapa_nome']})\n"
            f"- O que faz: {f['resumo']}\n"
            f"{_linhas_parte(f)}"
            f"- Quando usar na tese: {f['quando_usar']}\n"
            f"- Quando NÃO usar: {f['quando_nao_usar']}\n"
            f"- Como usar (passos): {passos}\n"
            f"- No projeto Pandora: {f['no_projeto_pandora']}\n"
            f"- Integridade/LGPD: {f['cuidados_integridade']}"
        )
        custo = len(bloco) + (2 if blocos else 0)
        if total + custo > max_chars and len(blocos) > 1:
            break
        blocos.append(bloco)
        total += custo
    return "\n\n".join(blocos)
