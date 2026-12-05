"""
Perguntar ao acervo (RAG com o BGE-M3)
======================================

  python rag.py indexar                 atualiza o índice (só o que mudou)
  python rag.py indexar --tudo          refaz o índice inteiro
  python rag.py buscar "pergunta"       só mostra os trechos achados (não gasta token)
  python rag.py perguntar "pergunta"    acha os trechos e o modelo de chat responde
  python rag.py perguntar               sem pergunta: pede uma por vez (Enter vazio sai)
  python rag.py status                  mostra o que está em uso

Quem acha os trechos: BGE-M3 no Ollama do seu PC (busca_semantica.py).
Quem escreve a resposta: o modelo do MODELO_TUTOR no .env (ia.py, com a reserva paga).

Regra da tese: a resposta é material de estudo. Cada afirmação aponta o trecho
de onde veio; o que não está nos trechos sai como NÃO CONFIRMADO. Nada vai para
a tese sem conferir no PDF original.
"""
from __future__ import annotations

import argparse
import re
import sys
from datetime import datetime
from pathlib import Path

from dotenv import dotenv_values

import busca_semantica as BS
import contexto_cofre

AQUI = Path(__file__).resolve().parent
SAIDAS = AQUI / "saidas"
CFG = {
    "MODELO_TUTOR": "anthropic/claude-sonnet-5",
    "MODELO_BARATO": "anthropic/claude-haiku-4-5-20251001",
    "MAX_TOKENS_RAG": "1200",
    **{k: v for k, v in dotenv_values(AQUI / ".env").items() if v is not None},
}

REGRAS = (
    "Você ajuda o Romulo a estudar para a tese sobre Síndrome de Pandora em felinos. "
    "Responda em português simples e correto, usando SOMENTE os trechos numerados recebidos. "
    "Depois de cada afirmação, indique o trecho entre colchetes, ex.: [2]. "
    "Não invente autor, ano, página, número, amostra ou resultado. "
    "Se os trechos não respondem a algo, escreva 'NÃO CONFIRMADO' e diga o que falta ler. "
    "Separe o que a fonte afirma da sua interpretação (marque como 'Interpretação:'). "
    "Trechos de fichamento são anotações do Romulo; trechos de PDF são o texto do artigo — "
    "quando os dois existirem, prefira o PDF."
)


def _mostrar(trechos: list[dict]) -> str:
    linhas = []
    for i, t in enumerate(trechos, 1):
        texto = re.sub(r"\s+", " ", t["texto"]).strip()
        linhas.append(f"[{i}] {BS.onde(t)}  (semelhança {t['nota']:.2f})\n    {texto[:400]}"
                      + ("…" if len(texto) > 400 else ""))
    return "\n\n".join(linhas)


def cmd_status(_a) -> int:
    print(f"Cofre ............ {contexto_cofre.raiz() or 'NÃO ENCONTRADO'}")
    print(f"Ollama ........... {BS.ollama_url()}")
    print(f"Modelo de busca .. {BS.modelo()} → "
          f"{'pronto' if BS.disponivel(forcar=True) else 'NÃO disponível (ligue o Ollama / ollama pull ' + BS.modelo() + ')'}")
    trechos, _ = BS._indice()
    print(f"Índice ........... {BS.pasta_indice()} ({len(trechos)} trechos)")
    tipos = {}
    for t in trechos:
        tipos[t["tipo"]] = tipos.get(t["tipo"], 0) + 1
    if tipos:
        print("                   " + " · ".join(f"{k}: {v}" for k, v in sorted(tipos.items())))
    print(f"Modelo que escreve {CFG.get('MODELO_TUTOR')}"
          + (f" (via {CFG['LLM_BASE_URL']})" if CFG.get("LLM_BASE_URL") else "")
          + (" + reserva paga" if CFG.get("RESERVA_API_KEY") else ""))
    return 0


def cmd_indexar(a) -> int:
    try:
        r = BS.indexar(forcar=a.tudo)
    except RuntimeError as e:                  # inclui ErroOllama: o índice anterior fica intacto
        print(f"✗ {e}")
        return 1
    print(f"✓ {r['arquivos']} arquivos · {r['novos']} vetorizados agora · "
          f"{r['reaproveitados']} já estavam prontos · {r['trechos']} trechos no índice")
    for e in r["erros"]:
        print(f"  ⚠ não li {e}")
    return 0


def _achar(pergunta: str, k: int) -> list[dict] | None:
    if not BS.disponivel(forcar=True):
        print(f"✗ Ollama sem o {BS.modelo()}. Ligue o Ollama e rode: ollama pull {BS.modelo()}")
        return None
    if not BS.tem_indice():
        print("✗ Índice vazio. Rode antes: python rag.py indexar")
        return None
    try:
        return BS.buscar(pergunta, k=k)
    except BS.ErroOllama as e:
        print(f"✗ {e}")
        return None


def cmd_buscar(a) -> int:
    trechos = _achar(a.pergunta, a.k)
    if trechos is None:
        return 1
    print(_mostrar(trechos) or "Nada encontrado.")
    return 0


def cmd_perguntar(a) -> int:
    if a.pergunta:
        return _responder(a.pergunta, a.k)
    while True:                                # modo conversa (usado pelo .bat)
        try:
            pergunta = input("\nPergunta (Enter vazio para sair): ").strip()
        except EOFError:
            return 0
        if not pergunta:
            return 0
        _responder(pergunta, a.k)


def _responder(pergunta: str, k: int) -> int:
    trechos = _achar(pergunta, k)
    if trechos is None:
        return 1
    if not trechos:
        print("Nada encontrado no acervo para essa pergunta.")
        return 0
    contexto = "\n\n".join(f"[{i}] ({BS.onde(t)})\n{t['texto']}" for i, t in enumerate(trechos, 1))
    pedido = f"Pergunta: {pergunta}\n\nTrechos do acervo:\n\n{contexto}"

    import ia
    llm_resp = {}

    def tarefa():
        llm = ia.criar_llm(CFG, "forte", int(CFG["MAX_TOKENS_RAG"]), temperature=0.2)
        llm_resp["texto"] = str(llm.call([{"role": "system", "content": REGRAS},
                                          {"role": "user", "content": pedido}]))
    print(f"  {len(trechos)} trechos achados pelo {BS.modelo()}; pedindo a resposta ao modelo de chat…")
    ia.com_reserva(CFG, tarefa, "perguntar ao acervo")

    fontes = "\n".join(f"[{i}] {BS.onde(t)}" for i, t in enumerate(trechos, 1))
    saida = (f"# {pergunta}\n\n{llm_resp['texto'].strip()}\n\n## Trechos usados\n\n{fontes}\n\n"
             f"> Material de estudo gerado com IA ({BS.modelo()} + {CFG.get('MODELO_TUTOR')}) em "
             f"{datetime.now():%d/%m/%Y %H:%M}. Conferir no PDF antes de usar na tese.\n")
    print("\n" + saida)
    SAIDAS.mkdir(exist_ok=True)
    nome = re.sub(r"[^\w]+", "_", pergunta.lower())[:50].strip("_")
    base = f"rag_{datetime.now():%Y-%m-%d_%H%M%S}_{nome}"
    arq, n = SAIDAS / f"{base}.md", 2
    while arq.exists():                        # nunca sobrescreve uma resposta anterior
        arq, n = SAIDAS / f"{base}_{n}.md", n + 1
    arq.write_text(saida, encoding="utf-8")
    print(f"Salvo em {arq}")
    return 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Perguntar ao acervo da tese (BGE-M3 + modelo de chat)")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("indexar")
    s.add_argument("--tudo", action="store_true", help="refaz o índice inteiro")
    s.set_defaults(f=cmd_indexar)
    for nome, f in (("buscar", cmd_buscar), ("perguntar", cmd_perguntar)):
        s = sub.add_parser(nome)
        s.add_argument("pergunta", nargs="?" if nome == "perguntar" else None)
        s.add_argument("-k", type=int, default=8, help="quantos trechos (padrão 8)")
        s.set_defaults(f=f)
    sub.add_parser("status").set_defaults(f=cmd_status)
    a = p.parse_args(argv)
    return a.f(a)


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
