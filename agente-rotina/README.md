# Avisos diários de produtividade

Meta: 6 horas de escrita e 3 de leitura, de segunda a sábado, de 21/12/2026 a 28/05/2027 (a sexta-feira antes da qualificação, em 31/05/2027), no fuso America/Fortaleza. São os mesmos blocos do painel; o teste `tests/test_avisos_rotina.py` confere.

| Horário | Atividade |
|---|---|
| 08:00–09:30 | Escrita 1 |
| 09:45–11:15 | Escrita 2 |
| 11:30–12:30 | Leitura 1 |
| 13:30–15:00 | Escrita 3 |
| 15:15–16:45 | Escrita 4 |
| 17:00–18:00 | Leitura 2 |
| 20:45–21:45 | Leitura 3 |
| 21:55 | Cobrança e pedido de registro das horas |

Os oito avisos são enviados por WhatsApp e e-mail. A cobrança pede confirmação; ainda não há medição automática de horas ou leitura de respostas. Tempo sem registro não é tratado como zero.

## Configuração privada

GitHub Actions → Secrets:

- ROTINA_JSON (opcional): só o campo `fuso` é usado. Ausente ou cortado, vale America/Fortaleza.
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
