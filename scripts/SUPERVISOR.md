# Supervisor de continuidade — somente simulação

Os adaptadores de processos reais foram preparados separadamente em
`adaptadores_agentes.py` e `processos_windows.py`; veja `ADAPTADORES.md`.
Continuam desativados. A CLI deste documento segue usando somente agentes fictícios.

Implementado em `supervisor_simulado.py`, com biblioteca padrão Python.
Não contém adaptadores reais, SDKs, rede, leitura de PDFs ou lançamento de processos.
Os nomes Claude e Codex representam funções fictícias, nunca os programas instalados.
Nenhum monitor fica rodando depois que o comando termina.

## Funcionamento

Um agente simulado por vez confirma blocos numerados. O checkpoint é gravado
atomicamente depois da evidência, com hash para conferir sua integridade. Em falha
transitória, limite de contexto ou queda simulada, o outro assume o mesmo bloco
pendente. Blocos confirmados não são refeitos. Há limite de quatro transferências.
Fim de turno aguarda continuação; conclusão não dispara outro agente. Erros não
classificados bloqueiam o trabalho, em vez de autorizar uma troca por adivinhação.

O lock exclusivo compartilhado impede dois supervisores simultâneos. Lock deixado
por queda requer revisão manual da identidade do executor; não é removido por tempo.
Uma evidência sem checkpoint não conta como bloco concluído. Esta versão testa
controle de fluxo, não qualidade científica nem leitura integral.

## Parada dos dois

Quando o Romulo disser para parar, qualquer agente deste projeto deve registrar:

```powershell
python scripts/supervisor_simulado.py parar
```

Isso cria `_local/continuidade/PARAR_TODOS` de modo exclusivo e durável, mesmo
que outro executor possua o lock. O supervisor verifica o marcador antes de iniciar
cada bloco, oferece consulta de cancelamento ao executor e verifica novamente
antes de confirmar resultados e transferir trabalho. Um retorno tardio após parada
não confirma o bloco. Ambos ficam bloqueados, inclusive após reiniciar o supervisor.
Não há limpeza automática do marcador nem comando de retomada que o remova.
Retomar após parada requer novo pedido explícito e implementação/revisão dessa liberação.

O marcador tem prioridade sobre a situação exibida no checkpoint, que pode estar
desatualizado enquanto uma função ainda está retornando. A ação `status` mostra
também `parada_global` para distinguir essas situações.

O supervisor simulado cancela executores fictícios cooperativos. Os adaptadores
preparados observam o mesmo marcador e encerram seus próprios processos e filhos
por Windows Job Objects; esse mecanismo foi testado apenas com programas fictícios.
Não controlam chats ou processos Claude/Codex abertos por fora.
Um agente precisa receber o pedido no chat
e registrar o marcador; não existe observador automático desta conversa.

## Demonstração manual sem agentes reais

```powershell
python scripts/supervisor_simulado.py preparar
python scripts/supervisor_simulado.py continuar
python scripts/supervisor_simulado.py status
```

Usa quatro blocos fictícios em `_local/continuidade/simulacao`. Os testes usam
diretórios temporários próprios para não tocar na autorização nem na parada global.

```powershell
python -m unittest discover -s tests -p test_supervisor_simulado.py -v
```

## Antes de eventual execução real

Necessário pedido explícito para ativar agentes e ler o acervo. Validar futuramente
compatibilidade dos executáveis instalados, classificação de término e limites,
regras de orçamento e liberação explícita de
parada. Vincular evidências a documento e páginas reais e conferir compressão do
Caveman. Até lá, autorizações reais no registro compartilhado continuam falsas.
