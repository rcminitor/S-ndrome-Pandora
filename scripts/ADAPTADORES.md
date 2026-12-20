# Adaptadores Claude Code e Codex — preparados, desativados

`adaptadores_agentes.py` monta chamadas não interativas para executáveis nativos
absolutos: Claude Code com `-p` e saída JSON; Codex com `exec` e entrada padrão.
O modelo deve ser informado explicitamente. Nenhum executável é sondado com
`--help`, `--version`, login ou inferência ao preparar/importar o módulo.
Não há comando CLI para iniciar agentes reais nesta entrega.

## Autorização e resultados

`executar_real()` exige `confirmar_execucao=True` e, em `estado.json`, os campos
`ativar_adaptadores_reais` e a autorização específica (`executar_claude_code` ou
`executar_codex`) iguais a true. Para tarefas do acervo, exige também
`iniciar_leitura_acervo=true`. Todos permanecem false nesta entrega.
A autorização é relida durante execução; revogação cancela o processo.
O mesmo lock do supervisor limita a uma execução real por vez.

`executar_processo()` é uma primitiva interna usada nos testes com Python fictício,
não uma interface de autorização. Chamadores reais devem usar `executar_real()`.
Essas checagens não são uma barreira contra alguém com permissão de editar/executar
código local; são o contrato de funcionamento do supervisor.

O perfil inicial do Claude permite apenas Read, Glob e Grep, sem prompts de aprovação,
desliga hooks para essa chamada e restringe MCP à configuração vazia fornecida.
Não altera settings persistentes, autenticação nem o endereço do Caveman.
O Codex usa sandbox read-only e aprovação never. Continua sujeito à configuração
local do CLI; MCPs/hooks existentes precisam ser conferidos antes da ativação real.
Nenhum perfil libera bypass de permissões. Uma opção incompatível deve falhar;
não há tentativa automática de remover restrições para fazê-la funcionar.

O prompt é enviado por stdin e guardado, com stdout/stderr, em diretório exclusivo
sob `_local/continuidade/execucoes/`. Nada disso deve ser publicado. Exit code zero
produz `aguardando_validacao`, nunca confirmação automática de leitura. Saída de
erro, limite de tempo ou cancelamento não avançam checkpoint nem lançam outro agente.
O supervisor de blocos continua simulado; a integração futura com resultados reais
exige validação de evidências e classificação de erros, sem reaproveitar evidências
fictícias como se fossem científicas.

## Como a parada alcança ambos

O comando existente permanece:

```powershell
python scripts/supervisor_simulado.py parar
```

Ele grava o marcador compartilhado `PARAR_TODOS`. Todos os executores observam esse
marcador a cada ciclo (50 ms, além do tempo de agendamento do Windows) e antes de
liberar um processo para executar. O cancelamento encerra somente o job próprio,
aguarda sua contagem de processos chegar a zero e confirma o término do principal.
O prazo normal de confirmação é até 5 segundos, seguido de verificação do principal.
Não existe busca para matar processos por nome, nem encerramento por PID carregado
de um arquivo. Identidade e posse vêm dos handles retornados pela própria criação.

`processos_windows.py` cria o processo suspenso, associa-o a um Windows Job Object
exclusivo sem breakaway e só depois permite execução. Se a associação falhar,
encerra o processo ainda suspenso. KILL_ON_JOB_CLOSE encerra a árvore se o supervisor
cair. O handle do job não é herdado pelos filhos. O mesmo mecanismo limpa filhos
restantes mesmo quando o processo principal termina normalmente.

Se não for possível confirmar o encerramento, grava parada global e não autoriza
transferência. O marcador persiste após reinício e não é removido automaticamente.
Sessões abertas por fora e serviços compartilhados, como Caveman e Ollama, não são
alvos. A interrupção local fecha os clientes e suas conexões; não há garantia de
cancelar computação/cobrança que já tenha sido aceita por um provedor remoto.

Um pedido no chat ainda precisa ser recebido pelo agente e convertido nesse comando.
Não existe observador independente das mensagens do usuário nesta entrega.

## Verificação realizada

Testes Windows com processos Python fictícios, diretórios temporários, sem portas,
agentes ou PDFs: parada simultânea dos dois e dos filhos, persistência do bloqueio,
processo externo preservado, queda do supervisor, revogação de autorização, timeout,
parada na janela entre criação e início, falha na associação ao job, filhos após
saída do pai, saída volumosa, montagem de comandos e bloqueios de autorização.

```powershell
python -m unittest discover -s tests -p test_adaptadores_agentes.py -v
```

As opções foram conferidas na documentação oficial, mas não executadas nos CLIs
instalados. Compatibilidade de versão, autenticação e cancelamento de uma chamada
real permanecem não testados por instrução do usuário.

Fontes consultadas:
- [Claude Code: execução programática](https://code.claude.com/docs/en/headless)
- [Claude Code: opções CLI](https://code.claude.com/docs/en/cli-reference)
- [Codex: execução não interativa](https://developers.openai.com/codex/noninteractive/)
- [Codex: referência CLI](https://developers.openai.com/codex/cli/reference/)
