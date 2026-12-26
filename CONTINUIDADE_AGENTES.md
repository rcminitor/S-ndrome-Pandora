# Continuidade entre Codex e Claude Code

## Entrada obrigatória

Antes de retomar o trabalho do acervo, ambos os agentes devem ler este documento e
`_local/continuidade/estado.json`, depois `_local/continuidade/PASSAGEM.md`.
Use sempre a pasta compartilhada da raiz deste projeto, inclusive a partir de um
worktree: `C:/Users/rcmin/Projetos/S-ndrome-Pandora/_local/continuidade/`.
Se os registros não existirem, não presuma progresso nem autorização.

O usuário autorizou investigar a ponte, preparar a continuidade e implementar/testar
um supervisor exclusivamente em simulação (`scripts/SUPERVISOR.md`).
Também autorizou preparar os adaptadores reais e testar cancelamento com processos
fictícios (`scripts/ADAPTADORES.md`), sem ativar agentes nem leitura.
Execução automática do Claude Code e leitura do acervo só com pedido explícito.
O que está liberado hoje é o que dizem a última instrução do Romulo e `estado.json`, nessa
ordem; não repetir aqui o estado atual. Uma autorização antiga não supera pausa mais recente.
Não iniciar agente, requisição de inferência, extração, OCR ou leitura de PDF com
base apenas neste protocolo. Não há execução automática ao abrir estes arquivos.

## Pedido de parada tem prioridade

Se o Romulo mandar parar, o agente que receber a mensagem deve executar somente
o comando local `python scripts/supervisor_simulado.py parar` para registrar o
bloqueio compartilhado e interromper o trabalho. Não iniciar o outro agente.
O marcador `_local/continuidade/PARAR_TODOS` bloqueia ambos; deve ser consultado antes
de assumir qualquer trabalho. Não apagar esse marcador sem novo pedido explícito.
Os adaptadores preparados observam o mesmo marcador e encerram somente suas árvores
de processos; cancelamento testado com processos fictícios. Não controlam processos
ou chats externos. Sua execução real continua desautorizada.

## Registro e retomada

- `estado.json`: autorização vigente, responsável, versão e ponto de retomada.
- `PASSAGEM.md`: resumo verificável, pendências e próxima ação exata.
- `artigo.modelo.json`: modelo para um registro por documento, somente após autorização.
- `eventos.jsonl`: histórico de ações concluídas, com agente, modelo e data UTC.
- `PONTE.md`: diagnóstico estático e limites da verificação.

Somente um agente pode escrever o estado, o cofre ou os dados do painel por vez.
Antes de gravar, usar `scripts/trava_sessao.py`, que cria `responsavel.lock` de modo
exclusivo na pasta principal, mesmo quando o comando roda num worktree:

```powershell
python scripts/trava_sessao.py verificar
python scripts/trava_sessao.py assumir --agente "Claude Code" --tarefa "o que vai fazer"
python scripts/trava_sessao.py liberar
```

- `verificar` mostra parada global, trava, outras sessões do Claude Code e, em cada
  worktree, o que está sem commit e o que já está na main.
- `assumir` recusa com parada global ou trava de outra sessão. Com outra sessão ativa,
  só aceita depois de conferir o que ela faz: `--outra-sessao-conferida "o que ela faz"`.
- `liberar` só apaga a trava da própria sessão. Usar ao terminar e antes de parar.
- Codex e Antigravity devem informar `--sessao "nome-unico"` e só são vistos se
  tiverem criado a trava.
- Tempo decorrido não autoriza remover a trava. Se a sessão dona não existir mais,
  pedir autorização ao Romulo.

A trava reserva a pasta principal do painel e o cofre. O worktree é da sessão que o usa:
ali dá para editar e fazer commit mesmo com a trava em nome de outra sessão. A parada
global vale em todos esses lugares. Quem a faz cumprir:

- **Edições do Claude Code** (Edit, Write, NotebookEdit): `trava_sessao.py gancho`, chamado
  por `~/.claude/settings.json`, recusa a edição. Defeito no gancho avisa e não bloqueia.
- **Commits do painel e do cofre**: recusados para sessão identificada que não seja a dona.
  Sem sessão (Romulo no terminal, Painel de Estudo, vigia), só aparece um aviso.
- **Vigia de fichamentos**: espera a liberação e então fecha o ciclo pendente.

Não cobre comandos de terminal que gravam arquivos, os serviços do painel, o Codex nem o
Antigravity: esses precisam consultar a trava por conta própria.

Após obter o lock, reler a versão do estado. Salvar arquivos de evidências e o
registro do artigo antes de avançar a cobertura global. Gravar JSON em arquivo
temporário no mesmo diretório, validar e substituir atomicamente o destino.
Incrementar a revisão; atualizar PASSAGEM e acrescentar evento com a mesma revisão.
Liberar apenas o próprio lock após completar a passagem. Em divergência de revisão,
validar os artefatos e adotar o último ponto comprovado, sem presumir conclusão.

Salvar ao concluir cada bloco de páginas e antes de parar por limite, erro ou troca
de agente. O próximo agente verifica artefatos e retoma o primeiro bloco pendente.
Uma interrupção inesperada pode exigir repetir o bloco ainda não confirmado.

## Evidência de leitura

Inventário, extração e fichamento preexistente não comprovam leitura integral.
Registrar páginas físicas do PDF, separadamente da numeração impressa, com intervalos
efetivamente examinados, figuras/tabelas conferidas e páginas ilegíveis pendentes.
Registrar hash do documento quando a leitura for autorizada; alteração do PDF exige
revalidar a cobertura. Não marcar leitura integral enquanto houver página não
examinada ou pendência de legibilidade. A leitura da IA não muda o status de leitura
pessoal do Romulo.

Análise final: impressão crítica identificada como avaliação da IA, pontos principais
com páginas, método, resultados, limitações e exemplos de onde e como usar o artigo.
Exemplos são roteiros de uso, nunca parágrafos prontos da tese ou dos artigos.
Separar achados do autor de interpretações da IA e manter NÃO CONFIRMADO onde couber.

## Privacidade e publicação

Os registros operacionais ficam em `_local/`, já ignorado pelo Git. Não publicar PDFs,
extrações, credenciais nem transcrições das conversas. Compartilhar resultados,
evidências e decisões, não raciocínio interno. O cofre continua fonte dos dados
acadêmicos; esta pasta é apenas controle de execução. O painel anterior deve ser
preservado. Publicação de análises em Estudos é etapa futura, não autorizada agora.
Registrar uso de IA no cofre quando houver acesso de escrita autorizado; enquanto
isso, manter evento local explicitamente pendente de transcrição, sem alegar sincronização.

## Histórico comum de uso

Histórico comum: ao começar, `python scripts/historico_agentes.py ler`; ao terminar cada tarefa, `registrar ... --cofre` (protocolo em `scripts/HISTORICO.md`). Só acrescenta, sem lock. Não escreve em `estado.json`.
