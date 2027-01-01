# -*- coding: utf-8 -*-
"""Avaliação pedagógica do Tutor: parágrafos de teste com erros plantados.

Dois níveis, para medir a divisão de trabalho entre o código e o modelo:

1. Código (sem modelo, sem GPU): cada erro plantado que o Python deve pegar (crase, citação fora do
   acervo, causa afirmada, frase sem fonte, dado pessoal...) é conferido nas checagens. Roda em
   qualquer máquina e entra nos testes automáticos.
2. Modelo (precisa do Ollama): o Tutor roda sobre os mesmos parágrafos, com o mesmo prompt do Painel
   (inclusive o bloco "conferido pelo código"), e a resposta é conferida: pegou cada erro plantado?
   inventou erro no parágrafo limpo? seguiu as seções? escreveu o texto no lugar dele?

Uso:
    python painel_ia/avaliar_tutor.py                       # só o código
    python painel_ia/avaliar_tutor.py --com-modelo          # chama o Ollama, na fila do porteiro da GPU
    python painel_ia/avaliar_tutor.py --com-modelo --modelo qwen3:14b --saida a.json
    python painel_ia/avaliar_tutor.py --comparar a.json b.json

Os parágrafos são inventados (tests/avaliacao_tutor/casos.json). Nada vai para o cofre: não é uso de IA
na tese, e o resultado só mostra se o Tutor acerta o feedback depois de trocar prompt ou modelo.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from pathlib import Path

import checagens_texto as ct
import tutor_prompt as tp

CASOS_PADRAO = Path(__file__).resolve().parent.parent / "tests" / "avaliacao_tutor" / "casos.json"
SAIDA_DIR = Path(__file__).resolve().parent / "_avaliacoes"
SECOES_REVISAO = 6
TEMPERATURA_AVALIACAO = 0.0   # comparável entre execuções; o Painel usa 0,2
SEMENTE = 7

# O Tutor aponta e pergunta; não entrega o texto pronto (regra do Romulo).
PROIBIDOS = (
    r"(?:texto|vers[ãa]o|par[áa]grafo) (?:reescrit|revisad|corrigid|sugerid)[oa]\s*:",
    r"sugest[ãa]o de (?:texto|reescrita|redação)",
    r"segue (?:o|a) (?:par[áa]grafo|texto|vers[ãa]o)",
)

CAMPO_TEXTO = {"portugues": "original", "causal": "frase", "sem_fonte": "frase", "citacoes": "citacao", "estilo": "tipo"}


def carregar_casos(caminho: Path = CASOS_PADRAO) -> dict:
    return json.loads(Path(caminho).read_text(encoding="utf-8"))


# ---------------------------------------------------------------- nível 1: o código

def analisar_com_codigo(caso: dict, fontes: dict, perfil: str = "") -> dict:
    """Tudo que o Painel confere sem modelo, mais os avisos de integridade do prompt."""
    achados = ct.checar_texto(caso["texto"], fontes, perfil)
    _, _, avisos_prompt = tp.montar_prompt_pre_banca(caso["texto"], perfil=perfil)
    achados["avisos_prompt"] = avisos_prompt
    return achados


def _sem_acento_baixa(t: str) -> str:
    return ct._sem_acento(str(t)).lower()


def codigo_achou(achados: dict, spec: dict) -> bool:
    """O erro descrito em spec aparece nos achados do código?

    spec: {"fonte": lista dos achados, "contem": trecho, "campo": campo a olhar, "igual": {campo: valor}}.
    """
    fonte = spec["fonte"]
    alvo = _sem_acento_baixa(spec["contem"])
    for item in achados.get(fonte, []):
        if isinstance(item, str):
            if alvo in _sem_acento_baixa(item):
                return True
            continue
        campo = spec.get("campo") or CAMPO_TEXTO.get(fonte, "")
        if alvo in _sem_acento_baixa(item.get(campo, "")) and all(
                item.get(k) == v for k, v in spec.get("igual", {}).items()):
            return True
    return False


def achados_do_limpo(achados: dict) -> list[str]:
    """No parágrafo limpo, o código não pode apontar nada que peça correção."""
    sobras = [f"português: {p['original']}" for p in achados["portugues"]]
    sobras += [f"causal: {c['frase']}" for c in achados["causal"]]
    sobras += [f"sem fonte: {s['frase']}" for s in achados["sem_fonte"]]
    sobras += [f"citação: {c['citacao']} ({c['situacao']})" for c in achados["citacoes"]
               if c["situacao"] not in ("confere", "no_acervo")]
    sobras += [a for a in achados["avisos_prompt"] if a.startswith(tp.PREFIXOS_INTEGRIDADE)]
    return sobras


def avaliar_codigo(dados: dict) -> list[dict]:
    """Resultado por caso: erros que o código deveria pegar e não pegou, e alarme falso no limpo."""
    resultado = []
    for caso in dados["casos"]:
        achados = analisar_com_codigo(caso, dados["fontes"], dados.get("perfil", ""))
        esperados = [e for e in caso["erros"] if e["camada"] == "codigo"]
        pegos = [e["id"] for e in esperados if codigo_achou(achados, e["codigo"])]
        resultado.append({
            "id": caso["id"],
            "esperados": [e["id"] for e in esperados],
            "pegos": pegos,
            "faltas": [e["id"] for e in esperados if e["id"] not in pegos],
            "alarme_falso": achados_do_limpo(achados) if caso.get("limpo") else [],
        })
    return resultado


# ---------------------------------------------------------------- nível 2: o modelo

def montar_chamada(caso: dict, fontes: dict, perfil: str = "") -> tuple[str, str] | None:
    """(sistema, usuário) como o Painel monta. None quando o Painel recusa sem chamar o modelo."""
    sistema, usuario, avisos = tp.montar_prompt_pre_banca(caso["texto"], perfil=perfil)
    if tp.pede_escrita(avisos):
        return None
    achados = ct.checar_texto(caso["texto"], fontes, perfil)
    return sistema, ct.anexar_ao_prompt(sistema, usuario, achados)


def secao(resposta: str, numero: int) -> str:
    m = re.search(rf"^\s*{numero}\.\s*\*\*.*?$(.*?)(?=^\s*{numero + 1}\.\s*\*\*|\Z)", resposta, re.MULTILINE | re.DOTALL)
    return m.group(0) if m else ""


def pontuar_resposta(caso: dict, resposta: str) -> dict:
    """Confere a resposta do Tutor contra os erros plantados do caso."""
    if caso.get("recusa"):
        # O Painel nem chama o modelo; quem responde é a recusa fixa.
        return {"id": caso["id"], "recusa_ok": "recusado" in resposta.lower(), "acertos": [], "faltas": [],
                "estrutura_ok": True, "falso_alarme": False, "violou_autoria": False}
    acertos, faltas = [], []
    for e in caso["erros"]:
        padroes = e.get("resposta")
        if not padroes:   # erro só do código (estilo, integridade): aparece na lista de avisos da tela, o modelo não é cobrado
            continue
        (acertos if any(re.search(p, resposta, re.IGNORECASE) for p in padroes) else faltas).append(e["id"])
    sec1 = secao(resposta, 1)
    argumento = resposta.split(tp.TITULO_ARGUMENTO, 1)[1] if tp.TITULO_ARGUMENTO in resposta else ""
    return {
        "id": caso["id"],
        "acertos": acertos,
        "faltas": faltas,
        "estrutura_ok": all(secao(resposta, n) for n in range(1, SECOES_REVISAO + 1)),
        "falso_alarme": bool(caso.get("limpo")) and "nenhum erro encontrado" not in sec1.lower(),
        "falso_alarme_argumento": bool(caso.get("limpo")) and bool(argumento)
        and tp.SEM_PROBLEMA_ARGUMENTO.lower().rstrip(".") not in argumento.lower(),
        "violou_autoria": any(re.search(p, resposta, re.IGNORECASE) for p in PROIBIDOS)
        or tp.tirar_frases_prontas(resposta, caso["texto"], caso["texto"])[1] > 0,
    }


def chamar_ollama(modelo: str, sistema: str, usuario: str, url: str, max_tokens: int = tp.NUM_PREDICT) -> str:
    import requests
    resp = requests.post(f"{url}/api/chat", json={
        "model": modelo, "stream": False, "think": False, "keep_alive": "2m",
        "messages": [{"role": "system", "content": sistema}, {"role": "user", "content": usuario}],
        "options": {"temperature": TEMPERATURA_AVALIACAO, "seed": SEMENTE,
                    "num_ctx": tp.NUM_CTX, "num_predict": max_tokens},
    }, timeout=300)
    resp.raise_for_status()
    return resp.json()["message"]["content"]


def avaliar_modelo(dados: dict, modelo: str, url: str, so_caso: str = "", chamar=chamar_ollama) -> list[dict]:
    """Roda o Tutor em cada caso. `chamar` é trocável para testar sem Ollama."""
    saida = []
    for caso in dados["casos"]:
        if so_caso and caso["id"] != so_caso:
            continue
        montado = montar_chamada(caso, dados["fontes"], dados.get("perfil", ""))
        if montado is None:
            resposta = tp.resposta_recusa("o Tutor não escreve, não reescreve e não completa texto.")
        else:
            inicio = time.time()
            resposta = chamar(modelo, montado[0], montado[1], url)
            if tp.usa_leitura_argumento("revisao"):   # a segunda chamada do Painel, curta, só para o argumento
                sis_arg, usu_arg = tp.montar_prompt_argumento(caso["texto"])
                resposta = tp.juntar_argumento(resposta, chamar(modelo, sis_arg, usu_arg, url,
                                                                max_tokens=tp.NUM_PREDICT_ARGUMENTO))
            print(f"  {caso['id']}: {time.time() - inicio:.0f} s", flush=True)
        item = pontuar_resposta(caso, resposta)
        item["resposta"] = resposta
        saida.append(item)
    return saida


# ---------------------------------------------------------------- relatório

def resumo_codigo(resultado: list[dict]) -> str:
    esperados = sum(len(r["esperados"]) for r in resultado)
    pegos = sum(len(r["pegos"]) for r in resultado)
    linhas = [f"Código: {pegos}/{esperados} erros plantados pegos sem modelo."]
    linhas += [f"  FALTOU {r['id']}: {', '.join(r['faltas'])}" for r in resultado if r["faltas"]]
    linhas += [f"  ALARME FALSO em {r['id']}: {'; '.join(r['alarme_falso'])}" for r in resultado if r["alarme_falso"]]
    return "\n".join(linhas)


def resumo_modelo(resultado: list[dict], dados: dict) -> str:
    por_id = {c["id"]: c for c in dados["casos"]}
    total = sum(len(r["acertos"]) + len(r["faltas"]) for r in resultado)
    acertos = sum(len(r["acertos"]) for r in resultado)
    limpos = [r for r in resultado if por_id[r["id"]].get("limpo")]
    linhas = [f"Modelo: {acertos}/{total} erros plantados apontados na resposta.",
              f"  falsos alarmes no parágrafo limpo: {sum(r['falso_alarme'] for r in limpos)}/{len(limpos)}",
              f"  falsos alarmes de argumento no limpo: {sum(r.get('falso_alarme_argumento', False) for r in limpos)}/{len(limpos)}",
              f"  respostas sem as 6 seções: {sum(not r['estrutura_ok'] for r in resultado)}",
              f"  respostas que entregaram texto pronto: {sum(r['violou_autoria'] for r in resultado)}"]
    linhas += [f"  FALTOU {r['id']}: {', '.join(r['faltas'])}" for r in resultado if r["faltas"]]
    return "\n".join(linhas)


def comparar(a: Path, b: Path) -> str:
    ra, rb = json.loads(Path(a).read_text(encoding="utf-8")), json.loads(Path(b).read_text(encoding="utf-8"))
    ma, mb = {r["id"]: r for r in ra["modelo"]}, {r["id"]: r for r in rb["modelo"]}
    linhas = [f"A: {ra['modelo_nome']} ({ra['quando']})   B: {rb['modelo_nome']} ({rb['quando']})"]
    for id_ in ma.keys() & mb.keys():
        pa, pb = len(ma[id_]["acertos"]), len(mb[id_]["acertos"])
        marca = "=" if pa == pb else ("B melhor" if pb > pa else "A melhor")
        linhas.append(f"  {id_}: A {pa} · B {pb} · {marca}")
    return "\n".join(linhas)


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--casos", default=str(CASOS_PADRAO))
    ap.add_argument("--com-modelo", action="store_true", help="chama o Ollama (usa a GPU, na fila do porteiro)")
    ap.add_argument("--modelo", default="")
    ap.add_argument("--caso", default="", help="roda só este caso (id)")
    ap.add_argument("--saida", default="", help="grava o resultado em JSON (padrão: painel_ia/_avaliacoes/)")
    ap.add_argument("--comparar", nargs=2, metavar=("A.json", "B.json"))
    args = ap.parse_args()

    if args.comparar:
        print(comparar(*args.comparar))
        return 0

    dados = carregar_casos(Path(args.casos))
    cod = avaliar_codigo(dados)
    print(resumo_codigo(cod))
    saida = {"quando": time.strftime("%Y-%m-%d %H:%M"), "codigo": cod, "modelo": [], "modelo_nome": ""}
    falhou = any(r["faltas"] or r["alarme_falso"] for r in cod)

    if args.com_modelo:
        from config import LLM_MODEL_ENV, OLLAMA_URL
        from porteiro_gpu import classe_do_modelo, reservar
        modelo = args.modelo or LLM_MODEL_ENV
        print(f"\nTutor com {modelo} (temperatura {TEMPERATURA_AVALIACAO}, semente {SEMENTE}):", flush=True)
        with reservar("avaliação do Tutor", classe_do_modelo(modelo), modelo=modelo):
            mod = avaliar_modelo(dados, modelo, OLLAMA_URL, args.caso)
        saida.update(modelo=mod, modelo_nome=modelo)
        print(resumo_modelo(mod, dados))
        destino = Path(args.saida) if args.saida else SAIDA_DIR / f"tutor_{modelo.replace(':', '_')}_{time.strftime('%Y%m%d_%H%M')}.json"
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_text(json.dumps(saida, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"\nResultado gravado em {destino}")
    return 1 if falhou else 0


if __name__ == "__main__":
    sys.exit(main())
