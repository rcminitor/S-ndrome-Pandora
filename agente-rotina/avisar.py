"""Lembretes de 6 horas de escrita e 3 de leitura, de segunda a sábado, por WhatsApp e e-mail.

Roda em dois lugares possíveis (coloque a chave em UM só, senão as mensagens chegam em dobro):
  - nuvem: GitHub Actions (.github/workflows/avisos.yml), mesmo com o PC desligado;
  - local: Agendador de Tarefas do Windows, a cada 5 minutos.

Configuração — variáveis de ambiente (nuvem) ou %USERPROFILE%\\.agente-rotina\\config.json (local):
    CALLMEBOT_APIKEY / "apikey"    WHATSAPP_PHONE / "telefone"            (WhatsApp)
    TELEGRAM_TOKEN / "telegram_token"   TELEGRAM_CHAT_ID / "telegram_chat"  (Telegram)
    Com os dois canais configurados, a mensagem vai para ambos.
    AGENTE_COFRE (opcional)        caminho do cofre; padrão = "cofre" em rotina.json
    AGENTE_ESTADO (opcional)       arquivo de estado; padrão = ~/.agente-rotina/enviados.json
    AGENTE_TOLERANCIA (opcional)   minutos de atraso aceitos para um aviso; padrão 15
    ROTINA_JSON (opcional)         conteúdo de rotina.json; os avisos só usam dele o "fuso" (padrão America/Fortaleza)
    AGENTE_PAUSA_ATE (opcional)    AAAA-MM-DD: pausa até essa data (variável do repositório no GitHub)

Uso:
    python avisar.py               verifica e envia o que estiver na hora
    python avisar.py --teste       envia uma mensagem de teste agora
    python avisar.py --hoje        lista os avisos de hoje (não envia)
    python avisar.py --previa      mostra o texto de todas as mensagens (não envia)
    python avisar.py --pausar 7    suspende os avisos por 7 dias (grava pausa.json)
    python avisar.py --retomar     encerra a pausa
    python avisar.py --telegram-chat-id   mostra o chat_id (com TELEGRAM_TOKEN definido)
"""
import json
import smtplib
import ssl
from email.message import EmailMessage
import os
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

AQUI = Path(__file__).resolve().parent
PASTA_CFG = Path.home() / ".agente-rotina"
CFG = PASTA_CFG / "config.json"
ESTADO = Path(os.environ.get("AGENTE_ESTADO") or PASTA_CFG / "enviados.json")
LOG = PASTA_CFG / "agente.log"
PAUSA = AQUI / "pausa.json"
DIAS = ["seg", "ter", "qua", "qui", "sex", "sab", "dom"]
TOLERANCIA = timedelta(minutes=int(os.environ.get("AGENTE_TOLERANCIA", "15")))
FALHAS_PARA_ALERTA = 3
INTERVALO_DIAS = 15  # um único aviso a cada 15 dias


def log(msg, uma_vez_por_dia=False):
    print(msg)
    try:
        PASTA_CFG.mkdir(exist_ok=True)
        if uma_vez_por_dia and LOG.exists():
            hoje = f"{datetime.now():%Y-%m-%d}"
            if any(l.startswith(hoje) and l.rstrip().endswith(msg)
                   for l in LOG.read_text(encoding="utf-8").splitlines()[-300:]):
                return
        with LOG.open("a", encoding="utf-8") as f:
            f.write(f"{datetime.now():%Y-%m-%d %H:%M:%S} {msg}\n")
    except OSError:
        pass


def carregar_cfg():
    cfg = json.loads(CFG.read_text(encoding="utf-8")) if CFG.exists() else {}
    cfg["apikey"] = os.environ.get("CALLMEBOT_APIKEY") or cfg.get("apikey", "")
    cfg["telefone"] = os.environ.get("WHATSAPP_PHONE") or cfg.get("telefone", "")
    cfg["telegram_token"] = (os.environ.get("TELEGRAM_TOKEN") or cfg.get("telegram_token", "")).strip()
    cfg["telegram_chat"] = os.environ.get("TELEGRAM_CHAT_ID") or cfg.get("telegram_chat", "")
    for key in ("smtp_host", "smtp_port", "smtp_user", "smtp_password", "email_from", "email_to"):
        cfg[key] = os.environ.get(key.upper()) or cfg.get(key, "")
    return cfg


def canais(cfg):
    """Canais configurados: WhatsApp (CallMeBot) e/ou Telegram."""
    c = []
    if cfg["apikey"] and cfg["telefone"]:
        c.append("whatsapp")
    if cfg["telegram_token"] and cfg["telegram_chat"]:
        c.append("telegram")
    if all(cfg.get(k) for k in ("smtp_host", "smtp_user", "smtp_password", "email_from", "email_to")):
        c.append("email")
    return [canal for canal in c if canal in ("whatsapp", "email")]


def enviar_canal(canal, cfg, texto):
    if canal == "whatsapp":
        return enviar_whatsapp(cfg, texto)
    mensagem = EmailMessage()
    mensagem["Subject"] = "Pandora — rotina de escrita e leitura"
    mensagem["From"] = cfg["email_from"]
    mensagem["To"] = cfg["email_to"]
    mensagem.set_content(texto)
    port = int(cfg.get("smtp_port") or 465)
    with smtplib.SMTP_SSL(cfg["smtp_host"], port, context=ssl.create_default_context(), timeout=30) as smtp:
        smtp.login(cfg["smtp_user"], cfg["smtp_password"])
        smtp.send_message(mensagem)


def enviar(cfg, texto):
    for canal in canais(cfg):
        enviar_canal(canal, cfg, texto)


# Os mesmos blocos e datas do painel (ROTINA_DIA, ROTINA_INICIO e ROTINA_FIM em painel.js);
# tests/test_avisos_rotina.py falha se um dos dois mudar sozinho.
ROTINA_INICIO, ROTINA_FIM = date(2026, 12, 21), date(2027, 5, 28)
BLOCOS = [
    ("08:00", "09:30", "escrita", 1), ("09:45", "11:15", "escrita", 2),
    ("11:30", "12:30", "leitura", 1), ("13:30", "15:00", "escrita", 3),
    ("15:15", "16:45", "escrita", 4), ("17:00", "18:00", "leitura", 2),
    ("20:45", "21:45", "leitura", 3),
]


def dia_de_rotina(dia):
    return dia.weekday() != 6 and ROTINA_INICIO <= dia <= ROTINA_FIM


def lembretes_diarios():
    for hora, fim, tipo, numero in BLOCOS:
        yield hora, f"{hora}–{fim}: {tipo}, bloco {numero}. Meta diária: 6 h de escrita e 3 h de leitura. Registre o tempo efetivamente cumprido, descontando as pausas."
    yield "21:55", "Fechamento do dia: você completou 6 h de escrita e 3 h de leitura? Registre as horas efetivamente cumpridas e o que ficou pendente. Este aviso não mede seu trabalho nem lê respostas."


def executar_diario(cfg, agora, estado, salvar):
    if not dia_de_rotina(agora.date()):
        return False
    enviados = estado.setdefault("diarios", {})
    hoje = agora.date().isoformat()
    # Retenção limitada; uma entrega por horário, data e canal.
    estado["diarios"] = enviados = {k: v for k, v in enviados.items() if k.startswith(hoje)}
    falhou = False
    for hora, texto in lembretes_diarios():
        h, m = map(int, hora.split(":"))
        previsto = agora.replace(hour=h, minute=m, second=0, microsecond=0)
        if not timedelta(0) <= agora - previsto <= TOLERANCIA:
            continue
        for canal in canais(cfg):
            chave = f"{hoje}:{hora}:{canal}"
            if chave in enviados:
                continue
            try:
                enviar_canal(canal, cfg, texto)
            except Exception as exc:
                log(f"Falha no canal {canal}: {type(exc).__name__}; nova tentativa dentro da janela de envio.")
                falhou = True
            else:
                enviados[chave] = True
                salvar(estado)
    return falhou


def enviar_telegram(cfg, texto):
    dados = urllib.parse.urlencode({"chat_id": cfg["telegram_chat"], "text": texto}).encode()
    url = f"https://api.telegram.org/bot{cfg['telegram_token']}/sendMessage"
    with urllib.request.urlopen(url, data=dados, timeout=30) as r:
        resposta = json.loads(r.read().decode("utf-8"))
    if not resposta.get("ok"):
        raise RuntimeError(f"Telegram respondeu: {str(resposta)[:200]}")


def descobrir_chat_telegram(cfg):
    """Mostra o chat_id de quem mandou mensagem ao bot (rode depois de mandar /start a ele)."""
    token = cfg["telegram_token"].strip().strip('"').strip("'")
    if not token or ":" not in token:
        return print("Token ausente ou incompleto. Ele tem o formato 123456789:AAH... (número, dois-pontos, letras).")
    url = f"https://api.telegram.org/bot{token}/getUpdates"
    try:
        with urllib.request.urlopen(url, timeout=30) as r:
            upd = json.loads(r.read().decode("utf-8")).get("result", [])
    except urllib.error.HTTPError as e:
        motivo = {401: "token inválido", 404: "token não reconhecido"}.get(e.code, f"erro {e.code}")
        return print(f"O Telegram recusou: {motivo}. Copie de novo o token que o @BotFather mandou, "
                     "inteiro, sem espaços, e cole entre as aspas.")
    chats = {u["message"]["chat"]["id"]: u["message"]["chat"].get("first_name", "") for u in upd if "message" in u}
    print("\n".join(f"chat_id: {i}  ({n})" for i, n in chats.items()) or "nenhuma mensagem: mande /start ao bot e rode de novo")


def enviar_whatsapp(cfg, texto):
    url = "https://api.callmebot.com/whatsapp.php?" + urllib.parse.urlencode(
        {"phone": cfg["telefone"], "text": texto, "apikey": cfg["apikey"]})
    with urllib.request.urlopen(url, timeout=30) as r:
        corpo = r.read().decode("utf-8", "replace")
    if r.status != 200 or "error" in corpo.lower():
        raise RuntimeError(f"CallMeBot respondeu {r.status}: {corpo[:200]}")


# --- pausa -------------------------------------------------------------------------------------

def pausado_ate(hoje):
    valor = os.environ.get("AGENTE_PAUSA_ATE", "").strip()
    if not valor and PAUSA.exists():
        valor = json.loads(PAUSA.read_text(encoding="utf-8"))["ate"]
    if not valor:
        return None
    ate = date.fromisoformat(valor)
    return ate if hoje <= ate else None


def pausar(dias, hoje):
    ate = hoje + timedelta(days=dias - 1)
    PAUSA.write_text(json.dumps({"ate": ate.isoformat()}, indent=2), encoding="utf-8")
    print(f"avisos pausados até {ate:%d/%m/%Y} (inclusive). Na nuvem, faça commit/push de pausa.json.")


# --- contexto tirado do cofre (só leitura) -----------------------------------------------------

def proxima_atividade(cofre):
    """Primeira linha não vazia sob '## Próxima atividade recomendada' no Índice do cofre."""
    indice = cofre / "00 Índice do cofre.md"
    if not indice.exists():
        return None
    linhas = indice.read_text(encoding="utf-8").splitlines()
    for i, l in enumerate(linhas):
        if l.strip().lower().startswith("## próxima atividade"):
            return next((p.strip()[:300] for p in linhas[i + 1:] if p.strip()), None)
    return None


def palavras_capitulos(cofre):
    """{nome do capítulo: (palavras, status)} de Notas/Tese."""
    caps = {}
    for p in sorted((cofre / "Notas" / "Tese").glob("*.md")):
        t = p.read_text(encoding="utf-8")
        status = next((l.split(":", 1)[1].strip() for l in t.splitlines()[:15] if l.startswith("status:")), "")
        caps[p.stem] = (len(t.split()), status)
    return caps


def fichamentos_da_semana(cofre):
    """(novos, revisados) em Fichamentos/ nos commits dos últimos 7 dias (git do cofre)."""
    def contar(filtro):
        r = subprocess.run(["git", "-C", str(cofre), "log", "--since=7 days ago", f"--diff-filter={filtro}",
                            "--name-only", "--pretty=format:", "--", "Fichamentos"],
                           capture_output=True, text=True, encoding="utf-8", timeout=30,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return {l for l in r.stdout.splitlines() if l.strip()}
    novos = contar("A")
    return len(novos), len(contar("M") - novos)


def contexto(tipo, rotina, agora, semana):
    cofre = Path(os.environ.get("AGENTE_COFRE") or rotina.get("cofre", ""))
    if not cofre.is_dir():
        return ""
    try:
        if tipo == "leitura":
            prox = proxima_atividade(cofre)
            return f"\n📌 Próxima atividade (Índice do cofre): {prox}" if prox else ""
        if tipo == "escrita":
            caps = palavras_capitulos(cofre)
            if not caps:
                return ""
            alvo = next((c for c, (_, s) in caps.items() if s != "redigido"), min(caps, key=lambda c: caps[c][0]))
            return f"\n✍️ Sugestão: {alvo} ({caps[alvo][0]} palavras)."
        if tipo == "balanco":
            caps = palavras_capitulos(cofre)
            total = sum(w for w, _ in caps.values())
            antes = semana.get("palavras_tese")
            delta = f" ({total - antes:+d} na semana)" if antes is not None else ""
            semana["palavras_tese"] = total
            novos, revisados = fichamentos_da_semana(cofre)
            return (f"\n📊 Últimos 7 dias: {novos} fichamento(s) novo(s), {revisados} revisado(s); "
                    f"tese com {total} palavras{delta} em {len(caps)} capítulos.")
    except Exception as e:  # o aviso sai mesmo sem o contexto (OneDrive offline etc.)
        log(f"contexto {tipo} indisponível: {e}")
    return ""


# --- montagem dos avisos -----------------------------------------------------------------------

def blocos_do_dia(rotina, dia_semana):
    return sorted((b for b in rotina["blocos"] if dia_semana in b["dias"]), key=lambda b: b["inicio"])


def resumo_do_dia(rotina, agora, semana):
    blocos = blocos_do_dia(rotina, DIAS[agora.weekday()])
    nome = ["Segunda", "Terça", "Quarta", "Quinta", "Sexta", "Sábado", "Domingo"][agora.weekday()]
    if not blocos:
        return f"☀️ Bom dia! {nome}, {agora:%d/%m}: dia livre, sem tese. Aproveite."
    linhas = "\n".join(f"• {b['inicio']}–{b['fim']} {b['titulo']}" for b in blocos)
    extra = contexto("leitura", rotina, agora, semana) if any(b.get("contexto") == "leitura" for b in blocos) else ""
    return f"☀️ Bom dia! {nome}, {agora:%d/%m}:\n{linhas}{extra}"


def montar(b, rotina, agora, semana):
    if b.get("pausa"):
        seguinte = f" Próximo: {b['proximo']}." if b.get("proximo") else ""
        return f"⏸️ Fim de {b['titulo']}. Pausa: levante, alongue e beba água.{seguinte}"
    if b["id"] == "resumo":
        return resumo_do_dia(rotina, agora, semana)
    texto = f"⏰ {b['inicio']}–{b['fim']} · {b['titulo']}\n{b['msg']}"
    if b.get("contexto"):
        texto += contexto(b["contexto"], rotina, agora, semana)
    return texto


def avisos(rotina, dia_semana):
    """(bloco, horário local do aviso 'HH:MM') do dia; inclui o resumo da manhã."""
    if rotina.get("resumo_manha"):
        yield {"id": "resumo", "titulo": "Resumo do dia", "inicio": rotina["resumo_manha"], "fim": ""}, rotina["resumo_manha"]
    blocos = blocos_do_dia(rotina, dia_semana)
    for i, b in enumerate(blocos):
        if b.get("so_no_resumo"):
            continue
        h, m = map(int, b["inicio"].split(":"))
        t = h * 60 + m - b.get("antecedencia_min", rotina["antecedencia_min"])
        yield b, f"{t // 60:02d}:{t % 60:02d}"
        if b["id"].startswith("tese"):  # aviso de pausa ao fim de cada bloco de tese
            prox = next((p["titulo"] for p in blocos[i + 1:] if not p.get("so_no_resumo")), "")
            yield {"id": f"{b['id']}_pausa", "titulo": b["titulo"], "pausa": True, "proximo": prox,
                   "inicio": b["fim"], "fim": ""}, b["fim"]


def aviso_quinzenal(rotina, agora, semana):
    """Única mensagem enviada a cada INTERVALO_DIAS: balanço da tese e próxima atividade."""
    texto = f"📚 Síndrome de Pandora, {agora:%d/%m}: aviso quinzenal."
    return texto + contexto("balanco", rotina, agora, semana) + contexto("leitura", rotina, agora, semana)


def carregar_rotina():
    """Rotina do secret ROTINA_JSON (nuvem) ou de rotina.json (local); vazia se não houver ou não abrir."""
    bruto = os.environ.get("ROTINA_JSON", "").strip()
    if not bruto and (AQUI / "rotina.json").exists():
        bruto = (AQUI / "rotina.json").read_text(encoding="utf-8")
    if not bruto:
        return {}
    try:
        rotina = json.loads(bruto)
    except json.JSONDecodeError as e:
        # Só o fuso vem daqui: um JSON cortado não pode calar os avisos do dia.
        log(f"ROTINA_JSON não é um JSON válido (linha {e.lineno}); usando o fuso padrão", True)
        return {}
    return rotina if isinstance(rotina, dict) else {}


def main():
    rotina = carregar_rotina()
    agora = datetime.now(ZoneInfo(rotina.get("fuso", "America/Fortaleza")))
    hoje = agora.date()

    if "--pausar" in sys.argv:
        return pausar(int(sys.argv[sys.argv.index("--pausar") + 1]), hoje)
    if "--retomar" in sys.argv:
        PAUSA.unlink(missing_ok=True)
        return print("pausa encerrada")
    if "--hoje" in sys.argv:
        if not dia_de_rotina(hoje):
            return print("Hoje não há avisos: domingo ou fora do período da rotina.")
        for hora, texto in lembretes_diarios():
            print(f"{hora}  {texto}")
        return
    if "--previa" in sys.argv:
        for hora, texto in lembretes_diarios():
            print(f"{hora}  {texto}")
        return

    cfg = carregar_cfg()
    if "--telegram-chat-id" in sys.argv:
        return descobrir_chat_telegram(cfg)
    if not canais(cfg):
        log("nenhum canal configurado (WhatsApp ou e-mail); nada enviado", True)
        return
    if "--teste" in sys.argv:
        enviar(cfg, "✅ Agente de rotina conectado. Você vai receber aqui os avisos de estudo, escrita, leitura e descanso.")
        return print("mensagem de teste enviada")

    ate = pausado_ate(hoje)
    if ate:
        log(f"em pausa até {ate:%d/%m/%Y}; nada enviado", True)
        return

    estado = json.loads(ESTADO.read_text(encoding="utf-8")) if ESTADO.exists() else {}
    def salvar(dados):
        ESTADO.parent.mkdir(parents=True, exist_ok=True)
        temporario = ESTADO.with_suffix(".tmp")
        temporario.write_text(json.dumps(dados, ensure_ascii=False, indent=2), encoding="utf-8")
        temporario.replace(ESTADO)
    if executar_diario(cfg, agora, estado, salvar):
        sys.exit(1)


if __name__ == "__main__":
    main()
