# Painel "Síndrome de Pandora" — instruções para o Claude

## Continuidade com Codex

Antes de retomar o acervo, leia `CONTINUIDADE_AGENTES.md` e os registros em
`C:/Users/rcmin/Projetos/S-ndrome-Pandora/_local/continuidade/`.
Respeite a autorização vigente em `estado.json` e a última instrução do Romulo.
Preparar o registro não autoriza executar Claude Code nem iniciar leitura.
Pedido do Romulo para parar: registrar imediatamente a parada global com
`python scripts/supervisor_simulado.py parar` e cessar o trabalho, sem delegar.
Respeitar `_local/continuidade/PARAR_TODOS`; nunca limpar automaticamente.
Histórico comum: ao começar, `python scripts/historico_agentes.py ler`; ao terminar cada tarefa, `registrar ... --cofre` (protocolo em `scripts/HISTORICO.md`). Só acrescenta, sem lock.

Este repositório é o **site de acompanhamento da tese** do Romulo (UFC). Responda sempre em **português**.

- **Este repo:** `C:\Users\rcmin\Projetos\S-ndrome-Pandora\` — HTML, CSS, JS, commit e deploy.
- **GitHub Pages:** `https://rcminitor.github.io/S-ndrome-Pandora/`
- **Cofre Obsidian (banco de dados):** `C:\Users\rcmin\OneDrive - IFCE\Síndrome de Pandora\` — repositório Git separado; nunca faça commit aqui pelo painel.

---

## Decisões do Romulo: um lugar só

Antes de agir ou perguntar, leia "Decisões registradas" em
`C:\Users\rcmin\OneDrive - IFCE\Síndrome de Pandora\00_Memoria_IA\estado_projetos.md`.
Vale a entrada mais recente, acima de memória, plano, painel e deste arquivo, menos a proteção dos
serviços, logo abaixo. Decisão nova entra lá no mesmo turno; não a copie para cá.
Para abrir o dia, ditar ou fechar o dia, siga `.claude/skills/dia-de-escrita/SKILL.md` do cofre.

## Regras permanentes de proteção dos serviços

1. Nunca desligue, interrompa ou reinicie servidores sem autorização prévia e explícita do Romulo.
2. Execute testes em ambiente isolado. Para testes que abram portas, use portas alternativas livres, sem interferir nos serviços em uso.
3. Nunca encerre processos em massa ou por nome genérico. Ao concluir um teste, encerre apenas os processos que criou para ele, após confirmar a identidade e o PID de cada um.
4. Preserve as configurações de inicialização automática dos serviços, incluindo tarefas agendadas, atalhos e scripts de inicialização.
5. Antes dos testes, registre o estado dos serviços envolvidos e das portas em uso. Após os testes, mesmo em caso de falha, confirme que os serviços continuam disponíveis e compare com o estado inicial. Informe qualquer divergência ao Romulo e solicite autorização antes de qualquer reinício.

## Agentes não escrevem a tese

Pedido do Romulo (15/12/2026): **nenhum agente escreve texto da qualificação, da tese ou dos artigos.** Quem escreve é ele. Até 15/12/2026 nada foi escrito; o projeto é de acompanhamento e produtividade da escrita.

- Não redija parágrafo, seção, resumo nem "sugestão de texto" para a qualificação, a tese ou os artigos, mesmo que pareça ajudar.
- No texto dele, faça como o Tutor: aponte o erro, explique a regra, faça perguntas. Ele decide e corrige.
- Roteiro, mapas mentais e cronograma são de preparação e não são texto da tese.
- Todo uso de IA é anotado em `Notas\Registro de uso de IA.md` do cofre, no dia, com a versão do modelo.
- **Propostas não são texto da tese (esclarecimento do Romulo, 17/12/2026).** Título, sugestões, imagens, figuras, pequenos ajustes e apresentações (por exemplo, slides para o orientador) podem ser feitos quando ele pede: a ideia e as informações são dele, e o agente executa. O texto dessas peças sai na voz dele, com o skill `humanizer-romulo`. A proibição continua valendo para o texto da qualificação, da tese e dos artigos. Em material para o orientador, cite os artigos pelo nome (autores, ano e título), nunca pelo código do inventário (#51, S1, N40), que ele não conhece.

## Revisão do texto dele: skill `humanizer`, na voz do Romulo

Só quando ele pedir uma revisão do texto que ele escreveu, o trecho passa pelo skill `humanizer`.

- O skill fica em `.claude/skills/humanizer`, que é um atalho (junction) para `.claude/skills/humanizer` do cofre. Existe uma única cópia, e `.claude/` não vai para o Git do painel.
- **A voz de destino é a do Romulo.** Antes de escrever, leia o perfil no cofre: `C:\Users\rcmin\OneDrive - IFCE\Síndrome de Pandora\Notas\Perfil de escrita do Romulo.md`. Quando ele corrigir um trecho seu, registre o antes e o depois na tabela "Correções feitas por ele" desse perfil.
- A regra do cofre continua acima do humanizer: nada de referência, página, número ou citação sem conferência no PDF, e **NÃO CONFIRMADO** nunca sai do texto. Depois do humanizer, revise com `revisao-portugues-abnt`.
- O texto da tese é salvo no cofre (`Notas\Tese\`) e o commit é feito lá, não neste repo.

---

## Regra fundamental de dois repos

O cofre é a **fonte de dados** (notas, fichamentos, inventário, PDFs).
O painel é o **local de publicação** (lê dados do cofre, exibe no browser, faz commit/push para GitHub Pages).

Nunca misture: commits do painel ficam em `C:\Users\rcmin\Projetos\S-ndrome-Pandora\`; commits do cofre ficam no outro diretório.

---

## Arquivos principais

| Arquivo | Função |
|---|---|
| `index.html` | Estrutura de abas e modais |
| `painel.js` | KPIs, gráficos, metas e cronograma (`METAS_PADRAO`, `CRONOGRAMA_PADRAO`), aba PDFs, Pomodoro, Gantt |
| `app.js` | Aba Acervo (inventário, drawer, filtros) |
| `perguntas.js` | Perguntas automáticas do Estudo: copiadas dos fichamentos, só o que cita página e sem interpretação; nada é gerado por IA; o "Sei / Não sei" fica só no navegador |
| `estudo_foco.js` | Leitura ativa da aba Estudo: escolha única, ordem sugerida e barra do topo. As telas leem `pandoraFoco.artigo()` e escutam `pandora:foco` |
| `estudo_travei.js` | "Travei": gaveta ao lado da leitura (folha por cima, no celular), sem outra janela (pedido do Romulo, 02/01/2027). Abre por qualquer botão `data-travei`: na janela do PDF ou da tradução e no passo "Ler o PDF". Reconhece o artigo aberto, mesmo que não seja a leitura atual, e pergunta o que travou, o trecho e o que ele já entendeu; o Tutor confere o que ele entendeu (`FORMATO_CONFERIR`, em `tutor_prompt.py`) e explica só aquilo. Não recriar as opções antigas (fontes demais, página em branco, ordem, falta ler mais). "Vale ler", o porquê e o resumo ficam na barra do topo (`estudo_foco.js`). Nenhum escreve texto dele |
| `painel.css` | Estilo global |
| `dados_inventario.js` | Registros do acervo, exportados do cofre (195 em 26/12/2026) |
| `dados_pdfs.js` | Lista de PDFs disponíveis (exportados do cofre) |
| `requirements-testes.txt` | Bibliotecas dos testes, usadas pelo GitHub; teste novo com biblioteca nova entra aqui no mesmo commit |
| `dados_estadoarte.js` | Fichamentos para a aba Estado da Arte |
| `dados_traducoes.js` | Traduções dos artigos (só nome + ID do PDF traduzido no Drive privado; nunca o texto) |
| `dados_releituras.js` | Releituras feitas pela IA a pedido: só o que há de novo, por código. Arquivo próprio do painel, não regravado pela sincronização do cofre; aparece na Leitura comentada e no Registro |
| `dados_blocos.js` | Blocos da lista "O que ler": os do Mapa de pesquisa e os que a IA criou. Cada artigo em um só bloco; artigo novo aparece em "Ainda sem bloco" até a IA separar. Arquivo próprio do painel |
| `dados_roteiros.js` | Roteiros prontos do modo Escrever. Um bloco pode ter vários: cada um é um parágrafo, na ordem do arquivo, com `id` que não muda. Traz o que ler antes e o que entra em cada frase, com fonte e página. É aqui que o agente põe o roteiro, não na conversa. Só artigo original, sem apud, e nunca frase pronta. O texto que o Romulo escreve vai sozinho para `Notas/Tese/Rascunho — <bloco> — parágrafo N.md` (`/api/secao`), e mudança feita no Obsidian volta para a tela. Arquivo próprio do painel |

---

## Caminhos de PDF — como funciona

Os campos `arquivo` em `dados_pdfs.js` e `dados_inventario.js` contêm caminhos **relativos à raiz do cofre**, por exemplo:

```
PDF/Primeiras Leituras/01_Stress in owned cats.pdf
```

Os PDFs existem **somente no cofre**, no computador local do Romulo. **Nunca** os copie
para este repositório: ele é público e os PDFs têm direitos autorais. A pasta `PDF/`
está no `.gitignore`; o Guardião (`acervo.py`), o teste `test_site_nao_publica_pdfs` e
a conferência pós-deploy (`verificar_site_publicado.py`) falham se algum PDF aparecer
no site. O histórico foi limpo em 07/10/2026 para retirar os PDFs publicados antes.

Para abrir um PDF:

- `cofreUrl(caminho)` em `painel.js` aponta para o Painel de Estudo local:
  `http://127.0.0.1:8765/pdf?id=acervo:<caminho sem o prefixo PDF/>`, que lê do cofre.
- Antes de abrir, o site testa `/api/ping`. Com o painel desligado, abre o PDF do Google Drive
  privado do Romulo (nunca DOI nem busca na internet): o ID vem de `original` em
  `dados_traducoes.js` ou de `dados_originais.js`; sem ID, busca o nome do arquivo no Drive dele.
- Artigo novo: atualizar `dados_originais.js` (ou `dados_traducoes.js`) com o ID do original.
  O inventário só publica fonte com PDF em `dados_pdfs.js`; senão o Guardião bloqueia a publicação.

---

## Convenção de abas

O site tem estas abas (em ordem):

| ID | Rótulo |
|---|---|
| `tab-painel` | Painel (padrão ao carregar) |
| `tab-metas` | Metas |
| `tab-agentes` | Estudo |
| `tab-estadoarte` | Estado da Arte |
| `tab-estudo` | Normas |
| `tab-inventory` | Acervo |

`#tab-overview` (Visão Geral) e `#tab-galeria` são seções do Painel; `#tab-fichamentos` abre o Acervo.

Abas removidas (não recriar): Guia, Roteiro, Núcleos, Leitura. Registro e PDFs continuam no HTML (o Registro alimenta o Painel). Os cartões "Revisão espaçada" e "Acesso rápido" da aba Estudo foram arquivados em 27/12/2026 (código em `estudo_agentes.js`, sem exibir; não recriar).

**Estudo é uma tela só (pedido do Romulo, 27/12/2026).** Sem telas paralelas nem menus: dois modos na mesma tela, Ler e Escrever, com quatro passos cada (aprovado em 01/01/2027), e a fila numerada "O que ler" com todos os artigos. O Tutor responde nessa tela (`estudo_escrever.js`). Em Ler, primeiro ele, depois a IA. Em Escrever (pedido dele, 01/01/2027), todo bloco de "O que ler" fecha com escrita: a IA dá o roteiro, ele escreve, o Tutor devolve orientações e perguntas práticas sobre o texto, nunca de prova. Sem os três, o bloco não fecha. O que não for usado é apagado, não escondido. A ordem vem de `dados_leitura.js` (`estudo_foco.js`).

---

## Deploy

O site é implantado automaticamente via GitHub Pages na branch `main`. Após commit e push, aguarde ~1 minuto para as mudanças aparecerem online.

Só na publicação, `painel_local/aliviar_site.py` troca os dois arquivos pesados (textos dos fichamentos e da leitura comentada) por `dados_leves.js`, com as listas sem os textos, e calcula o `?v=` de cada arquivo pelo conteúdo. No navegador, `pandoraBaixarTextos` (em `app.js`) busca o texto quando a pessoa abre um. Código novo que precise desses textos deve passar por ela: no site publicado, `DADOS_FICHAMENTOS` e `DADOS_LEITURA_COMENTADA` chegam sem eles.

```
cd C:\Users\rcmin\Projetos\S-ndrome-Pandora
git add <arquivos>
git commit -m "mensagem"
git push origin main
```
