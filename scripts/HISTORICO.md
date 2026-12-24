# Histórico comum dos agentes

Objetivo: nenhum agente (Claude Code, Codex, Antigravity) trabalha cego em relação aos outros.

## Duas camadas, sem conflito com o protocolo existente

| Camada | Arquivo | Quem escreve | Para quê |
|---|---|---|---|
| Estado do acervo (já existia) | `_local/continuidade/estado.json`, `PASSAGEM.md`, `eventos.jsonl` | só o agente com `responsavel.lock`, por revisão | autorização, responsável e ponto de retomada |
| **Histórico comum (novo)** | `_local/continuidade/historico.jsonl` | qualquer agente, só acrescentando | o que cada um fez, em qualquer tarefa |
| Registro de uso de IA (já existia) | `Notas/Registro de uso de IA.md` do cofre | qualquer agente | regra do cofre; fica visível ao Romulo |

O histórico novo não usa lock nem toca em `estado.json`. Por isso não bloqueia ninguém.
Rodado de um worktree, lê e grava na pasta principal do repositório.
Os dois registros são gravados de uma vez só pelo `--cofre`.

## Uso

Ao começar:

```powershell
python scripts/historico_agentes.py ler
```

Ao terminar cada tarefa:

```powershell
python scripts/historico_agentes.py registrar --agente "Codex" --modelo "GPT-6" --tarefa "o que foi feito" --alvo "arquivos ou pasta" --resultado "como terminou" --pendente "o que falta" --cofre
```

## Regras

- Só acrescentar. Nunca editar nem apagar linhas de outro agente.
- Informar a versão exata do modelo e o que foi realmente feito ou verificado, não o que se pretendia.
- Não gravar texto de artigo, de tradução, credenciais nem raciocínio interno. `_local/` não vai para o Git.
- Registrar antes de parar por limite, erro ou troca de agente.
- O histórico não autoriza nada. A autorização vigente continua em `estado.json` e na última instrução do Romulo.
- Se `_local/continuidade/PARAR_TODOS` existir, parar e não limpar.
