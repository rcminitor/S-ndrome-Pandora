"""
Escolha do modelo com reserva paga
==================================

Todos os agentes pedem o modelo por aqui. A ordem é:
  1. o principal (ex.: OmniRoute, combo gratuito);
  2. se ele falhar (limite estourado, fora do ar, chave recusada...), a
     RESERVA paga (ex.: chave da Anthropic) — automaticamente, sem perguntar.

Depois que a reserva entra, ela vale por RESERVA_MINUTOS (padrão 30) — para
não ficar batendo no gratuito que já acabou — e então o gratuito é tentado de
novo. Cada troca é avisada no registro, para você saber quando está gastando.

Configuração no .env desta pasta:
  RESERVA_API_KEY=sk-ant-... (Anthropic) ou sk-... (OpenAI)   (vazio = sem reserva)
  RESERVA_MODELO_FORTE=anthropic/claude-sonnet-5
  RESERVA_MODELO_BARATO=anthropic/claude-haiku-4-5-20251001
  RESERVA_MINUTOS=30
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

# Modelo local (GPU). O contexto é o mesmo do Tutor (painel_ia/tutor_prompt.py) e do rascunho de
# fichamento: quando o num_ctx muda de uma chamada para outra, o Ollama recarrega o modelo inteiro.
NUM_CTX_LOCAL = 12288
FOLGA_CTX = 400                 # marcas do modelo de chat
CHARS_POR_TOKEN = 2.8           # o qwen3:14b mediu 2,89 na RTX 5060 Ti (26/12/2026); fica abaixo, com margem
SAIDA_CONVERSA_LOCAL = 1800     # o mesmo teto do Tutor; o parecer de banca não cabe em 700
PAINEL_IA = str(Path(__file__).resolve().parent.parent / "painel_ia")

ESTADO = {"reserva": False, "desde": 0.0, "minutos": 30.0}

# papel → (chave do modelo principal no .env, qual modelo da reserva usar)
PAPEIS = {
    "forte": ("MODELO_TUTOR", "RESERVA_MODELO_FORTE"),
    "orientador": ("MODELO_ORIENTADOR", "RESERVA_MODELO_FORTE"),
    "barato": ("MODELO_BARATO", "RESERVA_MODELO_BARATO"),
}
PADRAO_RESERVA = {
    "RESERVA_MODELO_FORTE": "anthropic/claude-sonnet-5",
    "RESERVA_MODELO_BARATO": "anthropic/claude-haiku-4-5-20251001",
}


def tem_reserva(cfg: dict) -> bool:
    return bool(cfg.get("RESERVA_API_KEY"))


def usando_reserva() -> bool:
    if ESTADO["reserva"] and time.time() - ESTADO["desde"] > ESTADO["minutos"] * 60:
        ESTADO["reserva"] = False                       # passou o prazo: volta a tentar o gratuito
        print("  ↺ voltando a tentar o modelo gratuito")
    return ESTADO["reserva"]


PADRAO_RESERVA_OPENAI = {
    "RESERVA_MODELO_FORTE": "openai/gpt-4.1-mini",
    "RESERVA_MODELO_BARATO": "openai/gpt-4.1-nano",
}


def _limites(modelo: str, max_tokens: int, temperature: float) -> dict:
    """GPT-5 em diante e a série o (OpenAI) raciocinam: exigem max_completion_tokens e não aceitam
    temperatura. Os demais usam max_tokens + temperatura."""
    import re
    nome = modelo.rsplit("/", 1)[-1].lower()
    g = re.match(r"^gpt-(\d+)", nome)
    if re.match(r"^o\d", nome) or (g and int(g.group(1)) >= 5):
        return {"max_completion_tokens": max_tokens, "reasoning_effort": "low"}
    return {"max_tokens": max_tokens, "temperature": temperature}


def _modelo_principal(cfg: dict, papel: str) -> str:
    return cfg.get(PAPEIS[papel][0]) or cfg.get("MODELO_TUTOR" if papel == "orientador" else "MODELO_BARATO") or ""


def modelo_local(cfg: dict, papel: str) -> str:
    """Nome no Ollama (ex.: qwen3:14b) se este papel roda na GPU agora; vazio se vai para a nuvem."""
    modelo = "" if usando_reserva() else _modelo_principal(cfg, papel)
    if not modelo.startswith("ollama"):
        return ""
    return modelo.split("/", 1)[1] if "/" in modelo else modelo      # ollama_chat/qwen3:14b -> qwen3:14b


def limite_de_entrada(cfg: dict, papel: str, max_tokens: int) -> int:
    """Quantos caracteres cabem num pedido ao modelo local; 0 = nuvem, sem limite prático."""
    if not modelo_local(cfg, papel):
        return 0
    return int((NUM_CTX_LOCAL - max_tokens - FOLGA_CTX) * CHARS_POR_TOKEN)


def _porteiro():
    if PAINEL_IA not in sys.path:
        sys.path.insert(0, PAINEL_IA)
    import porteiro_gpu
    return porteiro_gpu


def criar_llm(cfg: dict, papel: str, max_tokens: int, temperature: float = 0.2):
    from crewai import LLM
    chave_reserva = PAPEIS[papel][1]
    if usando_reserva():
        chave = cfg["RESERVA_API_KEY"]
        anthropic = chave.startswith("sk-ant-")          # sk-ant-… = Anthropic; outro sk-… = OpenAI
        padroes = PADRAO_RESERVA if anthropic else PADRAO_RESERVA_OPENAI
        modelo = cfg.get(chave_reserva) or ""
        if modelo.startswith("anthropic/") != anthropic:  # modelo do .env é de outra empresa
            modelo = padroes[chave_reserva]
        if not anthropic:
            max_tokens += int(cfg.get("FOLGA_RACIOCINIO") or 6000)
        return LLM(model=modelo, api_key=chave, **_limites(modelo, max_tokens, temperature))
    modelo = _modelo_principal(cfg, papel)
    if modelo.startswith("ollama"):
        # o CrewAI fala com o Ollama por /v1/chat/completions, que não leva num_ctx nem think e não passa
        # pelo porteiro: valeriam 4096 tokens de contexto e duas tarefas pesadas poderiam se cruzar na placa
        raise ValueError("modelo local não passa pelo CrewAI: use conversar() ou pedir_json()")
    if not modelo.startswith("anthropic/"):
        # modelos que "pensam" antes de responder (Gemini, GPT-5…) gastam parte do limite
        # raciocinando; sem essa folga a resposta sai cortada (LengthFinishReasonError)
        max_tokens += int(cfg.get("FOLGA_RACIOCINIO") or 6000)
    extra = {}
    if cfg.get("LLM_BASE_URL"):
        extra["base_url"] = cfg["LLM_BASE_URL"]
    if cfg.get("LLM_API_KEY"):
        extra["api_key"] = cfg["LLM_API_KEY"]
    return LLM(model=modelo, **_limites(modelo, max_tokens, temperature), **extra)


def com_reserva(cfg: dict, tarefa, descricao: str = "tarefa"):
    """Roda tarefa(); se o modelo principal falhar e houver reserva, repete com a paga."""
    try:
        return tarefa()
    except Exception as erro:
        if usando_reserva() or not tem_reserva(cfg):
            raise
        motivo = str(erro).splitlines()[0][:160] if str(erro) else type(erro).__name__
        print(f"  ⚠ modelo gratuito falhou em '{descricao}' ({type(erro).__name__}: {motivo})")
        ESTADO["minutos"] = float(cfg.get("RESERVA_MINUTOS") or 30)
        print(f"  → usando a RESERVA PAGA pelos próximos {ESTADO['minutos']:.0f} minutos")
        ESTADO.update(reserva=True, desde=time.time())
        return tarefa()


def pedir_json(cfg: dict, papel: str, max_tokens: int, sistema: str, pedido: str, Modelo):
    """Pedido simples (sem 'resposta estruturada' do provedor): o modelo devolve texto com
    um JSON dentro e nós validamos. Funciona igual no OmniRoute e na Anthropic.
    Devolve (objeto validado, tokens)."""
    mensagens = [{"role": "system", "content": sistema},
                 {"role": "user", "content": pedido + "\n\nResponda SOMENTE com o JSON, sem comentários."}]
    local = modelo_local(cfg, papel)
    if local:
        return _json_local(cfg, local, mensagens, max_tokens, Modelo)
    llm = criar_llm(cfg, papel, max_tokens, temperature=0)
    texto = str(llm.call(mensagens))
    obj = _validar(texto, Modelo)
    try:
        tokens = int(llm.get_token_usage_summary().total_tokens)
    except Exception:
        tokens = (len(sistema) + len(pedido) + len(texto)) // 4
    return obj, tokens


def _validar(texto: str, Modelo):
    import json
    import re
    bloco = re.search(r"\{.*\}", re.sub(r"```(?:json)?", "", texto), re.S)
    if not bloco:
        raise ValueError(f"o modelo não devolveu JSON (resposta: {texto[:150]!r})")
    try:
        return Modelo.model_validate(json.loads(bloco.group(0)))
    except Exception as e:
        raise ValueError(f"JSON incompleto ou inválido — resposta cortada? ({type(e).__name__})") from e


def _json_local(cfg: dict, modelo: str, mensagens: list[dict], max_tokens: int, Modelo):
    """O esquema vai no campo `format`: o Ollama só deixa o modelo escrever JSON com esses campos.
    Se ainda assim falhar, tenta mais uma vez na GPU (com mais espaço) antes de a reserva paga entrar."""
    esquema, gastos = Modelo.model_json_schema(), 0
    for tentativa in (1, 2):
        texto, tokens, cortada = _ollama_chat(cfg, modelo, mensagens, max_tokens * tentativa,
                                              0 if tentativa == 1 else 0.3, "leitura do agente (triagem/cartões)", esquema)
        gastos += tokens
        try:
            return _validar(texto, Modelo), gastos
        except ValueError as erro:
            if tentativa == 2:
                raise
            print(f"  ↻ {'resposta cortada' if cortada else erro}: tentando de novo no modelo local")


def conversar(cfg: dict, papel: str, max_tokens: int, mensagens: list[dict], temperature: float) -> tuple[str, int]:
    """Resposta em texto corrido. Na GPU vai direto ao Ollama, pelo porteiro; na nuvem, pelo CrewAI."""
    local = modelo_local(cfg, papel)
    if local:
        texto, tokens, cortada = _ollama_chat(cfg, local, mensagens, max(max_tokens, SAIDA_CONVERSA_LOCAL),
                                              temperature, papel)
        return texto + ("\n\n[resposta cortada no limite de tamanho]" if cortada else ""), tokens
    llm = criar_llm(cfg, papel, max_tokens, temperature=temperature)
    texto = str(llm.call(mensagens))
    try:
        return texto, int(llm.get_token_usage_summary().total_tokens)
    except Exception:
        return texto, (sum(len(m["content"]) for m in mensagens) + len(texto)) // 4


def _caber(mensagens: list[dict], max_tokens: int) -> list[dict]:
    """O Ollama corta em silêncio o começo do pedido que não cabe, e as regras ficam no começo.
    Aqui saem primeiro as trocas mais antigas; as regras e a última mensagem ficam sempre."""
    teto = (NUM_CTX_LOCAL - max_tokens - FOLGA_CTX) * CHARS_POR_TOKEN
    mensagens = list(mensagens)
    while sum(len(m["content"]) for m in mensagens) > teto and len(mensagens) > 2:
        del mensagens[1]
    total = sum(len(m["content"]) for m in mensagens)
    if total > teto:
        raise ValueError(f"o pedido (~{total / CHARS_POR_TOKEN:.0f} tokens) não cabe no contexto do modelo "
                         f"local ({NUM_CTX_LOCAL}): divida o texto")
    return mensagens


def _ollama_chat(cfg: dict, modelo: str, mensagens: list[dict], max_tokens: int, temperature: float,
                 tarefa: str, esquema: dict | None = None) -> tuple[str, int, bool]:
    """Pedido ao modelo local (GPU) pelo porteiro da GPU, como o Tutor do Painel IA: espera a vez
    (nunca junto com a tradução/Marker) e, enquanto roda, o Windows não suspende nem apaga a tela.
    Sem "pensar" (think=False): o qwen3 responde direto. Devolve (texto, tokens, resposta cortada?)."""
    import requests
    pg = _porteiro()
    corpo = {
        "model": modelo, "messages": _caber(mensagens, max_tokens), "stream": False, "think": False,
        "keep_alive": "2m", "truncate": False,       # não coube? erro claro, em vez de corte em silêncio
        "options": {"temperature": temperature, "num_ctx": NUM_CTX_LOCAL, "num_predict": max_tokens},
    }
    if esquema:
        corpo["format"] = esquema
    url = (cfg.get("OLLAMA_URL") or "http://127.0.0.1:11434").rstrip("/") + "/api/chat"
    with pg.reservar(tarefa, pg.classe_do_modelo(modelo), modelo=modelo):
        r = requests.post(url, json=corpo, timeout=600)
    if r.status_code >= 400:
        raise RuntimeError(f"Ollama respondeu {r.status_code}: {r.text[:200]}")
    d = r.json()
    lidos = int(d.get("prompt_eval_count", 0))
    if abs(lidos - NUM_CTX_LOCAL // 2) <= 8:         # marca do corte (ver foi_cortado em fichar_rascunho.py)
        raise ValueError("o Ollama cortou o começo do pedido: divida o texto")
    return d.get("message", {}).get("content", ""), lidos + int(d.get("eval_count", 0)), d.get("done_reason") == "length"
