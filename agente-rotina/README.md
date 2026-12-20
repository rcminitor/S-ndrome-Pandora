# Avisos diários de produtividade

Meta: 6 horas de escrita e 3 de leitura, todos os dias, no fuso configurado em ROTINA_JSON (padrão America/Fortaleza).

| Horário | Atividade |
|---|---|
| 08:00–09:30 | Escrita 1 |
| 09:45–11:15 | Escrita 2 |
| 11:30–12:30 | Leitura 1 |
| 14:00–15:30 | Escrita 3 |
| 15:45–17:15 | Escrita 4 |
| 17:30–18:30 | Leitura 2 |
| 20:30–21:30 | Leitura 3 |
| 21:40 | Cobrança e pedido de registro das horas |

Os oito avisos são enviados por WhatsApp e e-mail. A cobrança pede confirmação; ainda não há medição automática de horas ou leitura de respostas. Tempo sem registro não é tratado como zero.

## Configuração privada

GitHub Actions → Secrets:

- ROTINA_JSON: configuração existente, incluindo fuso.
- WHATSAPP_PHONE e CALLMEBOT_APIKEY: número autorizado e chave CallMeBot.
- SMTP_HOST, SMTP_PORT (padrão 465), SMTP_USER, SMTP_PASSWORD: servidor de e-mail com TLS implícito e credencial própria para envio.
- EMAIL_FROM: remetente autorizado pelo servidor.
- EMAIL_TO: destinatário.

Nunca coloque senhas ou números no repositório. A configuração local alternativa fica em ~/.agente-rotina/config.json, com chaves em minúsculas; WhatsApp usa telefone/apikey.

O workflow verifica a cada cinco minutos; GitHub Actions pode atrasar. Avisos atrasados mais de quinze minutos são descartados. O estado evita reenvio por data, horário e canal enquanto o cache estiver disponível; perda do cache pode causar duplicação. Falha em um canal não repete a entrega já concluída no outro. Configure apenas um executor (nuvem ou local).

Pausa: variável AGENTE_PAUSA_ATE no GitHub, data AAAA-MM-DD inclusiva. Não são alteradas tarefas de inicialização do computador.

## Verificação

`python agente-rotina/avisar.py --hoje` ou `--previa`: mostra os oito avisos sem enviar.

`--teste`: envia uma mensagem real pelos canais configurados. Credenciais incompletas deixam o canal indisponível. Telegram não é utilizado nesta rotina.

## Estado da preparação

Rotina preparada e testada em 19/12/2026. Destinatário salvo em EMAIL_TO. Ativação pendente das credenciais de WhatsApp e SMTP, publicação do workflow e teste real de entrega.
