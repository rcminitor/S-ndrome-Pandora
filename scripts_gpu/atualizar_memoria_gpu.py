#!/usr/bin/env python3
"""Curadoria local de memória: resume um log de conversa (Gemini, ChatGPT ou Perplexity)
com o Ollama na GPU local e anexa o resumo ao diário do cofre Obsidian.

Uso:
    python atualizar_memoria_gpu.py "C:\\caminho\\log.txt" --origem Gemini
    python atualizar_memoria_gpu.py "C:\\caminho\\log.txt" --dry-run   (só mostra, não grava)

Dependências: apenas a biblioteca padrão. Requer o Ollama rodando em localhost:11434
com o modelo qwen3:14b já baixado.
"""
import argparse
import datetime
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path
import sys as _sys
from pathlib import Path as _P
_sys.path.insert(0, str(_P(__file__).resolve().parent.parent / "painel_ia"))
from porteiro_gpu import GRANDE, reservar  # noqa: E402

VAULT = Path(r"C:\Users\rcmin\OneDrive\Documents\Pos-Graduacao\Doutorado UFC\Síndrome de Pandora")
DIARIO = VAULT / "00_Memoria_IA" / "diario_sessoes"
OLLAMA_URL = "http://localhost:11434/api/chat"
LIMITE_CARACTERES = 60000  # acima disso o texto é cortado e um aviso é mostrado

PROMPT = """Você é um curador de memória de pesquisa. Do texto abaixo, extraia APENAS o que se refere
à Síndrome de Pandora em felinos (cistite, classe latente, dados de intervalos R-R, pipeline de IA,
CEUA, auditoria da base, revisão sistemática, publicação).

Responda em português, em markdown, exatamente com estas três seções:
**Decisões:** ...
**Resultados/Métricas:** ...
**Próximos passos:** ...

Regras:
- Não invente números, referências ou resultados. Se algo não estiver no texto, escreva "nenhum".
- Copie números exatamente como aparecem no texto.
- No máximo 15 linhas no total.

TEXTO:
"""


def chamar_ollama(texto, modelo):
    corpo = json.dumps({
        "model": modelo,
        "stream": False,
        "think": False,
        "options": {"temperature": 0},
        "messages": [{"role": "user", "content": PROMPT + texto}],
    }).encode("utf-8")
    req = urllib.request.Request(OLLAMA_URL, data=corpo, headers={"Content-Type": "application/json"})
    with reservar("resumo de memória", GRANDE), urllib.request.urlopen(req, timeout=900) as resposta:
        return json.loads(resposta.read().decode("utf-8"))["message"]["content"].strip()


def main():
    ap = argparse.ArgumentParser(description="Resume um log de conversa para o diário do Obsidian.")
    ap.add_argument("log", help="arquivo de texto exportado da conversa")
    ap.add_argument("--origem", default="Gemini/ChatGPT/Perplexity", help="de onde veio o log")
    ap.add_argument("--modelo", default="qwen3:14b")
    ap.add_argument("--dry-run", action="store_true", help="mostra o resumo sem gravar")
    args = ap.parse_args()

    caminho = Path(args.log)
    if not caminho.is_file():
        sys.exit(f"Arquivo não encontrado: {caminho}")

    texto = caminho.read_text(encoding="utf-8", errors="replace")
    if len(texto) > LIMITE_CARACTERES:
        print(f"AVISO: log com {len(texto)} caracteres; usando só os primeiros {LIMITE_CARACTERES}.", file=sys.stderr)
        texto = texto[:LIMITE_CARACTERES]

    try:
        resumo = chamar_ollama(texto, args.modelo)
    except urllib.error.URLError as erro:
        sys.exit(f"Ollama indisponível em {OLLAMA_URL}: {erro}. Confirme que o serviço está rodando.")

    agora = datetime.datetime.now()
    bloco = f"\n## [{agora:%H:%M}] — Curadoria GPU | {args.origem} ({caminho.name})\n{resumo}\n"

    if args.dry_run:
        print(bloco)
        return

    DIARIO.mkdir(parents=True, exist_ok=True)
    destino = DIARIO / f"{agora:%Y-%m-%d}.md"
    with destino.open("a", encoding="utf-8") as f:
        f.write(bloco)
    print(f"Resumo anexado em: {destino}")


if __name__ == "__main__":
    main()
