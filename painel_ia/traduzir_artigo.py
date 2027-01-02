# -*- coding: utf-8 -*-
"""Tradução de artigos do acervo: Marker (PDF -> Markdown com LaTeX) + Ollama (GPU)
+ checagem automática + arquivo de revisão para o Claude (só blocos com alerta) + PDF em LaTeX (Tectonic).

É o único tradutor do projeto (13/12/2026). A tarefa do Windows "Pandora - traducao diaria
(10 artigos)" roda --limite 10 todo dia às 19h; o "Traduzir PT" do painel usa este mesmo motor
(cache_traducao.py).

Fluxo (máximo de 5 artigos por rodada sem --limite):
  python traduzir_artigo.py --pasta Relevantes        # traduz os próximos 5 pendentes
  python traduzir_artigo.py "C:\\caminho\\artigo.pdf"   # só este artigo
  python traduzir_artigo.py --aplicar <nome>          # aplica <nome>_REVISADO.md (do Claude) e refaz o PDF
  python traduzir_artigo.py --montar <nome>           # só refaz .md/.tex/.pdf a partir dos blocos

Saída em <cofre>\\Traducoes_GPU\\ : <nome>.pdf, <nome>.pt.md, <nome>.tex,
<nome>_checagem.md (alertas automáticos) e <nome>_PARA_REVISAO.md (só blocos com alerta, para o Claude).
Estado de cada artigo em _estado.json. Tradução automática: serve para LER; confira no PDF
antes de citar.
"""
import argparse
import contextlib
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from datetime import date
from pathlib import Path
from urllib.parse import quote

import requests

from config import IGNORAR_PASTAS, OLLAMA_URL, PASTAS_PDF, VAULT_DIR
from pos_traducao import corrigir
from indexar import extrair_paginas_pdf
import gpu_segura as gpu
from idioma import tem_chines
import recortes
import ociosidade
from porteiro_gpu import GRANDE, JANELA_S, GpuOcupada, acordado, ceder, reservar, sozinho

# ───────────────────────── motor (Ollama) ─────────────────────────
MODELO = os.environ.get("PANDORA_TRAD_MODEL", "qwen3:14b")
SAIDA = VAULT_DIR / "Traducoes_GPU"
GLOSSARIO = Path(__file__).resolve().parent.parent / "scripts_gpu" / "glossario_traducao.txt"
PASTAS_FORA = IGNORAR_PASTAS | {"_Lixeira_Duplicatas", "_Recuperados_do_site", "Traduções"}

_EN = frozenset("the of and to in is that for with as are was were be by on this which from or an at not have has had it its their these those between than also may can".split())
_PT = frozenset("de da do das dos que para com não uma um em os as por mais como foi são ao aos pela pelo seu sua entre também mas ou se na no nas nos".split())


# palavras de título de seção, onde quase não há artigo nem preposição
_TITULO_EN = frozenset("discussion conclusion conclusions results methods analysis comparison transfer inventory "
                       "weights study studies dataset datasets evaluation limitations acknowledgements".split())


def ja_em_portugues(texto: str) -> bool:
    palavras = re.findall(r"[a-zçãõáéíóúâêô]+", texto.lower())
    if len(palavras) < 20:
        return False
    en = sum(p in _EN for p in palavras) / len(palavras)
    pt = sum(p in _PT for p in palavras) / len(palavras)
    # Artigo trilíngue (pt/en/es) tem inglês nas primeiras páginas: basta o português dominar.
    return pt > 0.10 and pt > en * 1.5


def bloco_ja_portugues(texto: str) -> bool:
    """Bloco já escrito em português: nunca vai ao modelo (português→português reescreve o autor)."""
    palavras = re.findall(r"[a-zçãõáéíóúâêô]+", texto.lower())
    if len(palavras) < 8:
        return False
    en = sum(p in _EN for p in palavras) / len(palavras)
    pt = sum(p in _PT for p in palavras) / len(palavras)
    return pt > 0.15 and pt > en * 2


def ler_glossario() -> str:
    if not GLOSSARIO.exists():
        return ""
    linhas = [l.strip() for l in GLOSSARIO.read_text(encoding="utf-8").splitlines()]
    termos = [l for l in linhas if l and not l.startswith(("#", "!"))]
    return "\n".join(termos)


def filtrar_glossario(glossario: str, texto: str) -> str:
    """Mantém só as linhas do glossário cujo termo de origem (ou sigla entre parênteses) aparece no bloco."""
    if not glossario or not texto:
        return ""
    low = texto.lower()
    usados = []
    for linha in glossario.splitlines():
        if "=" not in linha:
            continue
        ori = linha.split("=", 1)[0].strip()
        base = re.sub(r"\s*\([^)]*\)", "", ori).strip().lower()
        siglas = [s.lower() for s in re.findall(r"\(([A-Za-z0-9/-]{2,})\)", ori)]
        chaves = [c for c in [base, *siglas] if c]
        if any(re.search(rf"\b{re.escape(c)}(?:e?s)?\b", low) for c in chaves):
            usados.append(linha)
    return "\n".join(usados)


def montar_sistema(glossario: str) -> str:
    s = (
        "Tradutor científico veterinário rigoroso. Traduza para PORTUGUÊS DO BRASIL correto e claro. "
        "NÃO invente, NÃO resuma, NÃO comente. Preserve números, siglas, porcentagens, "
        "citações (Autor, ano) e nomes próprios exatamente como no original. "
        "Responda apenas com a tradução, só em português: nunca use caracteres chineses."
    )
    if glossario:
        s += "\n\nUse sempre estes termos (origem = destino):\n" + glossario
    return s


NUM_CTX = 8192
LIMITE_CTX = 0.85  # acima disso o Ollama pode cortar o início do prompt (instruções/glossário)


class ErroModelo(RuntimeError):
    """Falha do Ollama ou da GPU: vale descarregar e recarregar o modelo."""


class ErroSaida(RuntimeError):
    """Resposta ruim (cortada, vazia, curta ou em inglês): basta tentar de novo, sem recarregar.

    `saida` guarda o texto recusado, para quem chamou decidir se usa com alerta."""

    def __init__(self, motivo: str, saida: str = ""):
        super().__init__(motivo)
        self.saida = saida


def ainda_em_ingles(texto: str) -> bool:
    palavras = re.findall(r"[a-zçãõáéíóúâêô]+", texto.lower())
    if len(palavras) < 30:
        return False
    en = sum(p in _EN for p in palavras) / len(palavras)
    pt = sum(p in _PT for p in palavras) / len(palavras)
    return en > 0.08 and en > pt


def validar_saida(original: str, saida: str, dados: dict) -> None:
    """Levanta ErroSaida se a resposta não serve; avisa se o contexto está perto do limite."""
    if dados.get("done_reason") == "length":
        raise ErroSaida("tradução cortada no limite de tokens (done_reason=length)", saida)
    usado = dados.get("prompt_eval_count") or 0
    if usado > NUM_CTX * LIMITE_CTX:
        print(f"    aviso: prompt usou {usado}/{NUM_CTX} tokens de contexto; "
              "o glossário pode estar sendo cortado", flush=True)
    if not saida:
        raise ErroSaida("resposta vazia do modelo")
    if len(original) < 60 and len(saida) > 4 * len(original) + 120:
        raise ErroSaida(f"resposta inventada ({len(saida)} caracteres para um original de {len(original)})", saida)
    if len(original) >= 200 and len(saida) < 0.5 * len(original):
        raise ErroSaida(f"tradução curta demais ({len(saida)} de {len(original)} caracteres)", saida)
    if ainda_em_ingles(saida):
        raise ErroSaida("a resposta continua em inglês", saida)
    if tem_chines(original, saida):
        raise ErroSaida("a resposta trouxe caracteres chineses", saida)


def traduzir_pagina(texto: str, sistema: str, seed: int = 42) -> str:
    with reservar("tradução em lote", GRANDE):
        try:
            resp = _chamar(texto, sistema, seed)
            resp.raise_for_status()
            dados = resp.json()
        except requests.Timeout as exc:
            raise ErroSaida(f"tempo esgotado: {exc}") from exc
        except requests.HTTPError as exc:
            corpo = getattr(exc.response, "text", "") if exc.response is not None else ""
            if "repeat limit" in corpo.lower():
                raise ErroSaida(f"loop de repetição no modelo: {corpo[:120]}") from exc
            raise ErroModelo(str(exc)) from exc
        except (requests.RequestException, ValueError) as exc:
            raise ErroModelo(str(exc)) from exc
    saida = corrigir(dados.get("message", {}).get("content", "").strip())
    saida = re.sub(r"</?think>", "", re.sub(r"\s*/no_think\b", "", saida)).strip()  # eco do comando do prompt
    validar_saida(texto, saida, dados)
    return saida


def _chamar(texto: str, sistema: str, seed: int = 42):
    return requests.post(
        f"{OLLAMA_URL}/api/chat",
        json={
            "model": MODELO,
            "stream": False,
            "think": False,
            "keep_alive": "30m",
            "messages": [
                {"role": "system", "content": sistema},
                {"role": "user", "content": texto},
            ],
            "options": {
                "temperature": 0.05,
                "num_ctx": NUM_CTX,
                # português sai ~1,3x mais longo; folga para não cortar, teto para não entrar em loop.
                # Tabela gasta mais tokens por caractere (números e '|'): teto maior, senão sai cortada.
                "num_predict": min(4096, max(512, int(len(texto) * (1.0 if texto.count("|") >= 10 else 2 / 3)))),
                "seed": seed,
            },
        },
        timeout=600,
    )


def reiniciar_modelo() -> None:
    """Descarrega o modelo da VRAM (keep_alive 0); a próxima chamada recarrega limpo."""
    try:
        requests.post(f"{OLLAMA_URL}/api/generate", json={"model": MODELO, "keep_alive": 0}, timeout=60)
    except Exception:
        pass
    time.sleep(10)


def traduzir_pagina_com_reset(texto: str, sistema: str, tentativas: int = 3) -> str:
    """Tenta de novo com outro seed. Só recarrega o modelo em falha do Ollama/GPU.

    Se todas as respostas forem recusadas, levanta ErroSaida com a última resposta não vazia:
    quem chama usa esse texto com alerta, em vez de parar o documento inteiro."""
    recusada = ""
    for t in range(1, tentativas + 1):
        try:
            return traduzir_pagina(texto, sistema, seed=42 + t)
        except ErroModelo as exc:
            if t == tentativas:
                raise
            print(f"    falha do modelo ({exc}); reiniciando e tentando de novo ({t}/{tentativas - 1})", flush=True)
            reiniciar_modelo()
        except ErroSaida as exc:
            recusada = exc.saida or recusada
            if t == tentativas:
                raise ErroSaida(str(exc), recusada) from exc
            print(f"    resposta recusada ({exc}); tentando de novo ({t}/{tentativas - 1})", flush=True)
            time.sleep(2)


def listar(args) -> list[Path]:
    if args.arquivo:
        return [Path(a) for a in args.arquivo]
    achados = []
    for raiz in PASTAS_PDF:
        base = raiz / args.pasta if args.pasta else raiz  # caminho absoluto também funciona
        if not base.is_dir():
            continue
        for p in sorted(base.rglob("*.pdf")):
            if not (set(p.relative_to(base).parts[:-1]) & PASTAS_FORA):
                achados.append(p)
    return achados


DUET = VAULT_DIR / "PDF" / "Traduções"  # traduções feitas pelo Claude Duet: "<nome> — tradução.pdf"
SUFIXO_DUET = " — tradução"


def traducao_duet(pdf: Path) -> Path | None:
    """PDF traduzido pelo Duet para este artigo (o nome pode vir truncado), ou None."""
    if not DUET.is_dir():
        return None
    for t in DUET.glob("*.pdf"):
        base = t.stem.removesuffix(SUFIXO_DUET).strip()
        if base and pdf.stem.startswith(base):
            return t
    return None


MARKER =Path(r"C:\Users\rcmin\Ferramentas\marker-venv\Scripts\marker_single.exe")
TECTONIC = Path(r"C:\Users\rcmin\Ferramentas\tectonic\tectonic.exe")
TRAB = SAIDA / "_trabalho"
ESTADO = SAIDA / "_estado.json"
LIMITE_PADRAO = 5
MAX_BLOCO = 2800

PAUSA_PADRAO_MIN = 3          # entre artigos, com o modelo descarregado, para a placa esfriar
TEMP_RETOMAR_C = 55           # depois da pausa, só segue com a placa abaixo disso (espera até 2x a pausa)
CEDER_A_CADA_S = 180          # um artigo leva até meia hora, e o Tutor desiste depois de 10 min na fila

# Lista de referências: título como heading ("## References") ou linha curta sozinha ("**References**").
# Só o título: "Reference Point" ou "Reference-Target Sequence" (rótulo de figura) não abre a lista.
REFS = re.compile(r"^(?:#+\s*)?\**\s*(?:\d+\.?\s*)?(references?|reference list|bibliography|literature cited|"
                  r"works cited|cited literature|referências)(?:\s+(?:cited|and notes))?[\s*:.]*(?:$|[\[(]?\d)", re.I)
# Lista de referências colada no início de um parágrafo longo (Marker sem quebra após o título):
# "REFERENCES [1] C. Ladha...", "6. REFERENCES [1] X. Xiong...", "References Antonelli, M., ...",
# "References Altman DG (1991)...". Exige plural (nunca "Reference [33] demonstrated...").
REFS_INLINE = re.compile(
    r"^(?:#+\s*)?[*_]*\s*(?:\d+\.?\s*|[IVX]+\.\s*)?"
    r"(?:references|reference list|bibliography|literature cited|works cited|cited literature|referências)"
    r"(?:\s+(?:cited|and notes))?[\s*:.\-]*"
    r"(?:\[\d+\]|1\.\s+[A-ZÀ-Ý]|[A-ZÀ-Ý][a-zà-ÿA-Z\-]+(?:,\s*[A-Z]\.|\s+[A-Z]{1,3}\s*\(\d{4}))",
    re.I,
)
# Título de referências colado no meio de um bloco (após Conclusão ou Agradecimentos):
# separa o texto anterior (traduzível) da lista de referências (sempre no original).
REFS_MEIO = re.compile(
    r"(?:(?<=[.)!?\n])|(?<=\bAcknowledgements)|(?<=\bAcknowledgments)|(?<=\bACKNOWLEDGMENT)|(?<=\bACKNOWLEDGMENTS))\s+"
    r"(?=(?:\d+\.?\s*|[IVX]+\.\s*)?"
    r"(?:REFERENCES|References|BIBLIOGRAPHY|Bibliography|LITERATURE CITED|Literature Cited|REFERÊNCIAS|Referências)\s+"
    r"(?:\[\s*1\s*\]|1\.\s+[A-ZÀ-Ý]|[A-ZÀ-Ý][a-zà-ÿA-Z\-]+(?:,\s*[A-Z]\.|\s+[A-Z]{1,3}\s*\(\d{4})))"
)
# Título que encerra a lista: o que vem depois dela é texto e volta a ser traduzido.
DEPOIS_REFS = re.compile(r"^#+\s*\**\s*(?:\d+\.?\s*)?(supplement(?:ary|al)?|appendix|appendices|glossary)\b", re.I)
# Onde começa o texto do artigo: tudo antes (título, autores, afiliações, revista, ano, DOI) fica no original.
INICIO_TEXTO = re.compile(r"^(?:#+\s*)?\**\s*(?:\d+\.?\s*)?(abstract|summary|simple summary|lay summary|"
                          r"introduction|background|highlights|resumo)\b", re.I)
# Bloco curto de metadados em qualquer ponto (cabeçalho da revista, DOI, datas, correspondência, licença).
METADADO = re.compile(r"\bdoi\b|doi\.org|©|\bcopyright\b|\blicen[cs]ed? under\b|\bcorrespond(ence|ing author)\b|"
                      r"\be-?mail\s*:|@\w+\.\w|\borcid\b|^\W*citation\s*:|\bissn\b|"
                      r"^\W*(received|accepted|revised|published( online)?)\b[^.]{0,40}\d{4}", re.I | re.M)
LIMITE_METADADO = 400
# Referência autor-data ("Grbic, S., et al. (2018)."): em artigo de duas colunas, o Marker às vezes
# deixa o fim da lista depois do título do suplemento. Só vale depois de a lista ter aberto.
REF_AUTOR_DATA = re.compile(r"\b[A-Z]\.,\s(?:et al\.?|(?:and|&)\s[^()]{2,40}?)\s*\(\d{4}[a-z]?\)")
# Lista de referências sem título (o Marker às vezes perde o "References"): muitos "volume, páginas"
# ("8, 259–267" ou "23(4):925–935"), coisa que parágrafo de texto, mesmo cheio de citações, não tem.
VOL_PAGINAS = re.compile(r"\b\d+\s*(?:\(\d+\))?\s*[,:]\s*\d+\s*[–-]\s*\d+\b")
# Lista numerada entre colchetes (IEEE/CVPR/arXiv) sem "vol, p1-p2":
REF_COLCHETES = re.compile(r"(?:^|\s)\[\d{1,3}\]\s+[A-ZÀ-Ý][a-zà-ÿA-Z.\-]+(?:\s+|,\s*)[A-ZÀ-Ý]")
ANO_REF = re.compile(r"\b(?:19|20)\d{2}\b")
# Primeira referência numerada isolada ("1. Osborne CA, Johnston GR... 1984;14:409–38.")
PRIMEIRA_REF_NUM = re.compile(r"^\s*1\.\s+[A-ZÀ-Ý][a-zà-ÿ\-]+(?:\s+[A-Z]{1,3}|,\s*[A-Z]\.)")


def parece_referencias(b: str) -> bool:
    if b.lstrip().startswith("|"):
        return False
    n = len(VOL_PAGINAS.findall(b))
    if n >= 3 and n * 700 >= len(b):
        return True
    return len(REF_COLCHETES.findall(b)) >= 3 and len(ANO_REF.findall(b)) >= 3
PROT = re.compile(r"\$\$.+?\$\$|\$[^$\n]+?\$|!\[[^\]]*\]\([^)]*\)", re.S)
HOLD = re.compile(r"\[\[\s*M\s*(\d+)\s*\]\]")


# ───────────────────────── estado ─────────────────────────
def ler_estado() -> dict:
    return json.loads(ESTADO.read_text(encoding="utf-8")) if ESTADO.exists() else {}


def gravar_estado(est: dict) -> None:
    ESTADO.write_text(json.dumps(est, ensure_ascii=False, indent=1), encoding="utf-8")


# ───────────────────────── extração (Marker) ─────────────────────────
def extrair_markdown(pdf: Path) -> Path:
    destino = TRAB / pdf.stem / f"{pdf.stem}.md"
    if destino.exists():
        return destino
    TRAB.mkdir(parents=True, exist_ok=True)
    descarregar_ollama()
    gpu.esperar_vram_livre()  # nada pesado na placa antes do Marker
    env = dict(os.environ, HF_HUB_OFFLINE="1", PYTHONIOENCODING="utf-8",
               LAYOUT_BATCH_SIZE="4", DETECTOR_BATCH_SIZE="4", RECOGNITION_BATCH_SIZE="4",
               TABLE_REC_BATCH_SIZE="4", EQUATION_BATCH_SIZE="4")
    proc = subprocess.Popen([str(MARKER), str(pdf), "--output_dir", str(TRAB), "--output_format", "markdown"],
                            env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                            encoding="utf-8", errors="replace")
    try:
        while proc.poll() is None:
            gpu.verificar(gpu.LIMITE_USO_MARKER_MB)  # corta o Marker se a VRAM ou a temperatura passarem do limite
            time.sleep(3)
    except gpu.GpuInsegura:
        proc.kill()
        raise
    saida = proc.stdout.read()
    if not destino.exists():
        raise RuntimeError("Marker não gerou o Markdown: " + saida[-400:])
    return destino


def descarregar_ollama() -> None:
    """Descarrega TODOS os modelos do Ollama, não só o qwen: a checagem de sentido deixa o bge-m3
    carregado, e com ele na placa o Marker não começa (esperar_vram_livre para por segurança)."""
    try:
        nomes = {m["name"] for m in requests.get(f"{OLLAMA_URL}/api/ps", timeout=10).json().get("models", [])}
    except Exception:
        nomes = set()
    for nome in nomes | {MODELO}:
        try:
            requests.post(f"{OLLAMA_URL}/api/generate", json={"model": nome, "keep_alive": 0}, timeout=60)
        except Exception:
            pass


def limpar_md(t: str) -> str:
    t = re.sub(r"<math[^>]*display=\"block\"[^>]*>(.*?)</math>", lambda m: f"\n$${m.group(1).strip()}$$\n", t, flags=re.S)
    t = re.sub(r"<math[^>]*>(.*?)</math>", lambda m: f"${m.group(1).strip()}$", t, flags=re.S)
    t = re.sub(r"<span[^>]*></span>", "", t)
    return t


# ───────────────────────── blocos ─────────────────────────
def _abre_referencias(b: str) -> bool:
    linha = b.splitlines()[0].strip()
    if REFS.match(linha) and (linha.startswith("#") or len(linha) <= 40):
        return True
    return bool(REFS_INLINE.match(linha))


def _separar_blocos_refs(brutos: list[str]) -> list[str]:
    """Separa blocos em que 'REFERENCES [1]...' ou 'References Autor (ano)...' veio colado no fim
    da Conclusão ou dos Agradecimentos, para traduzir o texto anterior e manter as referências no original."""
    saida = []
    n = len(brutos)
    for i, b in enumerate(brutos):
        if i >= n // 3 and not b.lstrip().startswith("|") and not _abre_referencias(b):
            m = REFS_MEIO.search(b)
            if m and m.start() > 0:
                antes = b[:m.start()].strip()
                depois = b[m.end():].strip()
                if antes and depois:
                    saida.append(antes)
                    saida.append(depois)
                    continue
        saida.append(b)
    return saida


def _inicio_do_texto(brutos: list[str]) -> int:
    """Índice do primeiro bloco do texto do artigo (Abstract, Introduction...). Sem esse título,
    o primeiro parágrafo longo que não seja metadado."""
    # Título "Abstract/Introduction" tardio (visto em 20/12/2026: bloco 119 de 128 e 82 de 180) não é o
    # início do texto: tudo antes dele ficaria sem tradução. Nesse caso vale o primeiro parágrafo longo.
    limite_titulo = max(15, len(brutos) // 4)
    for i, b in enumerate(brutos):
        if INICIO_TEXTO.match(b.splitlines()[0].strip()):
            if i <= limite_titulo:
                return i
            break
    for i, b in enumerate(brutos):
        if len(b) >= 400 and not METADADO.search(b) and not b.startswith("#"):
            return i
    return 0


def dividir_blocos(md: str) -> list[dict]:
    """Lista de {'o': original, 'traduzir': bool, 'refs': bool}. Ficam no original: título, autores,
    revista, ano, DOI e afiliações (tudo antes do Abstract/Introduction), blocos curtos de metadados
    e a lista de referências (que nunca pode ser traduzida)."""
    brutos = _separar_blocos_refs([b.strip() for b in re.split(r"\n\s*\n", md.strip()) if b.strip()])
    inicio = _inicio_do_texto(brutos)
    blocos, em_refs, abriu_refs = [], False, False
    for i, b in enumerate(brutos):
        if _abre_referencias(b):
            # "References" seguido direto de "1 Introduction" é linha do sumário, não a lista
            if not (i + 1 < len(brutos) and brutos[i + 1].startswith("#") and INICIO_TEXTO.match(brutos[i + 1])):
                em_refs = abriu_refs = True
        elif DEPOIS_REFS.match(b):
            em_refs = False
        so_marcas = not re.sub(PROT, "", b).strip()
        sem_palavras = not re.search(r"[^\W\d_]{2,}", re.sub(PROT, "", b))  # "4224-0929", "12 (3)"
        metadado = i < inicio or (len(b) <= LIMITE_METADADO and bool(METADADO.search(b)))
        primeira_ref = (
            i > len(brutos) // 2
            and bool(PRIMEIRA_REF_NUM.match(b))
            and bool(ANO_REF.search(b))
            and i + 1 < len(brutos)
            and parece_referencias(brutos[i + 1])
        )
        refs = (em_refs or (i > len(brutos) // 2 and parece_referencias(b))
                or primeira_ref
                or (abriu_refs and bool(REF_AUTOR_DATA.search(b))))
        # fragmento de figura ("Output", "t prompt", "ing"): o modelo inventa texto em cima dele
        fragmento = len(re.sub(PROT, "", b).strip()) < 15 and not b.startswith("#")
        blocos.append({"o": b, "traduzir": not (refs or so_marcas or sem_palavras or metadado or fragmento), "refs": refs})
    return blocos


def proteger(t: str):
    lista = []

    def sub(m):
        lista.append(m.group(0))
        return f"[[M{len(lista) - 1}]]"

    return PROT.sub(sub, t), lista


def restaurar(t: str, lista: list[str]) -> str:
    return HOLD.sub(lambda m: lista[int(m.group(1))] if int(m.group(1)) < len(lista) else m.group(0), t)


CITACAO = re.compile(r"\[\d+(?:\s*[,–-]\s*\d+)*\]")
# "[[1–5]]", "[[1], [14]]": citação numérica com colchete dobrado ou picotado pelo modelo
CITACAO_DOBRADA = re.compile(r"\[\s*\[[\d\s,–\-\[\]]*\]\s*\]")
# Abreviações que legitimamente vêm seguidas de ponto + número sem ser chamada de referência ("Fig.2", "Vol.3")
_ABREV_SEM_REF = frozenset({
    "fig", "figs", "tab", "tabs", "eq", "eqs", "vol", "sec", "app", "ref", "refs",
    "ver", "art", "cap", "num", "nos", "est", "approx", "min", "max", "std", "avg",
    "jan", "feb", "fev", "mar", "apr", "abr", "may", "mai", "jun", "jul", "aug", "ago",
    "sep", "set", "oct", "out", "nov", "dec", "dez", "al", "eg", "ie", "vs", "dr",
    "prof", "sr", "sra", "etc", "inc", "ltd", "corp", "ext", "sup", "supp",
})
# Chamada numérica de referência que perdeu o sobrescrito na extração do PDF:
# "vozes humanas,107", "século.2", "gatos,4,5", "primárias.1-4", "(CIF).1"
CITACAO_GRUDADA = re.compile(
    r"(?P<alvo>[A-Za-zÀ-ÿ]{3,}|[A-Za-zÀ-ÿ]{2,}[)\"”])"
    r"(?P<pont>[.,;])"
    r"(?P<nums>[1-9]\d{0,2}(?:[–-][1-9]\d{0,2}|,[1-9]\d{0,2})*)"
    r"(?=(?:\s|$|[;:)\"”]))"
)


def formatar_citacoes_grudadas(texto: str) -> str:
    """Coloca entre colchetes chamadas numéricas de referência grudadas na pontuação por perda de sobrescrito.

    Ex.: 'vozes humanas,107' -> 'vozes humanas,[107]'; 'primárias.1-4' -> 'primárias.[1-4]'.
    Protege fórmulas ($...$), imagens, URLs/DOIs e abreviações como 'Fig.2', 'v.4', 'A.2'."""
    protegido, lista = proteger(texto)

    def trocar(m: re.Match) -> str:
        alvo = m.group("alvo")
        palavra = alvo.rstrip(")\"”").lower()
        if palavra in _ABREV_SEM_REF:
            return m.group(0)
        antes = protegido[max(0, m.start() - 25):m.start()].lower()
        if any(tok in antes for tok in ("http", "doi", "www.", "://", "@", "/")):
            return m.group(0)
        return f"{alvo}{m.group('pont')}[{m.group('nums')}]"

    return restaurar(CITACAO_GRUDADA.sub(trocar, protegido), lista)


def consertar_citacoes(orig: str, trad: str, n_marcadores: int) -> tuple[str, list[str]]:
    """Desfaz o que o modelo faz com chamadas de citação numéricas (visto em 14/12/2026).

    1. Marcador [[Mn]] que não existe no original (o modelo copiou o exemplo do prompt no lugar
       de "[1]" ou "[10, 11]"): volta a ser a citação do original que sumiu, na ordem; sem citação
       sobrando, sai do texto.
    2. Colchete dobrado ("[[1–5]]", "[[1], [14]]") volta ao colchete simples do original.
    3. Chamada numérica grudada na pontuação por perda de sobrescrito ("vozes humanas,107",
       "século.2") ganha colchetes ("vozes humanas,[107]", "século.[2]")."""
    alertas = []
    faltando = [c for c in CITACAO.findall(orig)]
    for c in CITACAO.findall(trad):
        if c in faltando:
            faltando.remove(c)

    def inventado(m):
        if int(m.group(1)) < n_marcadores:
            return m.group(0)
        return faltando.pop(0) if faltando else ""

    novo = HOLD.sub(inventado, trad)
    if novo != trad:
        alertas.append("marcador inventado pelo modelo trocado pela citação do original (conferir)")

    def achatar(m):
        dentro = re.sub(r"[\[\]]", "", m.group(0)).strip()
        return f"[{dentro}]"

    novo = CITACAO_DOBRADA.sub(achatar, novo)
    novo = formatar_citacoes_grudadas(novo)
    return re.sub(r" +([.,;:])", r"\1", novo).rstrip(), alertas


ABREV = re.compile(r"\b(?:et al|e\.g|i\.e|vs|Fig|Figs|Tab|Eq|No|cf|approx|ca|Dr|Prof|spp?)\.$", re.I)


def frases(texto: str) -> list[str]:
    """Divide em frases sem cortar em "et al.", "Fig.", "e.g." etc."""
    saida = []
    for f in re.split(r"(?<=[.!?])\s+", texto):
        if saida and ABREV.search(saida[-1]):
            saida[-1] += " " + f
        else:
            saida.append(f)
    return saida


def pedacos(texto: str):
    if texto.lstrip().startswith("|"):
        linhas = [re.sub(r"-{4,}", "---", re.sub(r" {2,}", " ", l)) for l in texto.splitlines()]
        compacto = "\n".join(linhas)
        if len(compacto) <= MAX_BLOCO:
            return [compacto]
        partes, atual = [], ""
        for linha in linhas:
            if len(atual) + len(linha) + 1 > MAX_BLOCO and atual:
                partes.append(atual)
                atual = ""
            atual += ("\n" if atual else "") + linha
        return partes + [atual] if atual else partes
    if len(texto) <= MAX_BLOCO:
        return [texto]
    partes, atual = [], ""
    for frase in frases(texto):
        if len(atual) + len(frase) > MAX_BLOCO and atual:
            partes.append(atual)
            atual = ""
        atual += (" " if atual else "") + frase
    return partes + [atual] if atual else partes


# ───────────────────────── checagem barata ─────────────────────────
def pares_glossario() -> list[tuple[str, str]]:
    pares = []
    for l in ler_glossario().splitlines():
        if "=" in l:
            o, d = (x.strip() for x in l.split("=", 1))
            pares.append((o.lower(), re.sub(r"\s*\(.*?\)", "", d).lower()))
    return pares


SECAO_APRENDIDOS = "# --- Aprendidos das revisões do Claude (a validar pelo Romulo; apague a linha que não quiser)"
_LINHA_GLOS = re.compile(r"^\s*[-*]?\s*([A-Za-z][\w ()/'-]{1,80}?)\s*=\s*(\S[^=\n]{0,80}?)\s*$")


def aprender_glossario(resposta: str) -> list[str]:
    """Lê a seção '### Glossário' da resposta do Claude e acrescenta ao glossário os termos novos.

    Não altera termo que já existe (o validado prevalece); só acrescenta origem ainda ausente."""
    m = re.search(r"^#{2,3}\s*Gloss[aá]rio\s*$(.*?)(?=^#{2,3}\s|\Z)", resposta, re.S | re.M | re.I)
    if not m:
        return []
    def norm(t: str) -> str:  # "behavior(s)", "behaviors" e "behavior" contam como o mesmo termo
        return re.sub(r"\(s\)|s\b", "", t.lower()).strip()

    existentes = {norm(o) for o, _ in pares_glossario()}
    novos = []
    for linha in m.group(1).splitlines():
        lm = _LINHA_GLOS.match(linha)
        if not lm:
            continue
        o, d = lm.group(1).strip(), lm.group(2).strip()
        if norm(o) in existentes or o.lower() == d.lower():
            continue
        existentes.add(norm(o))
        novos.append(f"{o} = {d}")
    if novos:
        txt = GLOSSARIO.read_text(encoding="utf-8").rstrip("\n")
        if SECAO_APRENDIDOS not in txt:
            txt += "\n\n" + SECAO_APRENDIDOS
        GLOSSARIO.write_text(txt + "\n" + "\n".join(novos) + "\n", encoding="utf-8")
    return novos


def siglas_glossario() -> dict[str, str]:
    """Pares de sigla do glossário: 'cystitis (FIC) = cistite (CIF)' -> {'FIC': 'CIF'}."""
    pares = {}
    for l in ler_glossario().splitlines():
        m = re.search(r"\(([A-Z][A-Z0-9]+)\)\s*=.*\(([A-Z][A-Z0-9]+)\)", l)
        if m:
            pares[m.group(1)] = m.group(2)
    return pares


def numeros(t: str) -> list[str]:
    t = re.sub(r"\$[^$]*\$", " ", t)
    # chamada de referência grudada na palavra ("euthanasia.1", "experts.8,9") ou já formatada
    # entre colchetes/sobrescrito junto à pontuação ("euthanasia.[1]", "humanas,<sup>107</sup>"): não é dado do estudo
    t = re.sub(
        r"(?<=[A-Za-zÀ-ú][.,;:)])(?:\[\d+(?:\s*[,–-]\s*\d+)*\]|<sup>\d+(?:\s*[,–-]\s*\d+)*</sup>|\d+(?:[,–-]\d+)*)(?=\s|$|[;:)\"”])"
        r"|(?<=[a-zà-ú])\d+(?:,\d+)*(?=[\s.,;]|$)",
        " ",
        t,
    )
    return sorted(n.replace(",", ".") for n in re.findall(r"\d+(?:[.,]\d+)?", t))


def ficou_no_original(orig: str, trad: str) -> bool:
    """Título ou frase curta devolvida em inglês: `ainda_em_ingles` só julga textos de 30 palavras ou mais.

    Exige palavra comum do inglês, para não acusar nome próprio, sigla ou rótulo ("SonoBase SAM2")."""
    if orig.lstrip().startswith("|") or trad.strip() != orig.strip():
        return False
    if re.match(r"(?:#+\s*)?(?:references\s*)?\[\d+\]", orig.strip(), re.I) or VOL_PAGINAS.search(orig):
        return False  # referência bibliográfica fica mesmo no original
    palavras = re.findall(r"[a-zà-ú]+", re.sub(PROT, " ", orig).lower())
    en = sum(p in _EN or p in _TITULO_EN for p in palavras)
    return len(palavras) >= 2 and en > sum(p in _PT for p in palavras)


def checar(orig: str, trad: str, glos) -> list[str]:
    alertas = []
    if ficou_no_original(orig, trad):
        alertas.append("ficou em inglês, igual ao original")
    o_txt, _ = proteger(orig)
    t_txt, _ = proteger(trad)
    if sorted(HOLD.findall(o_txt)) != sorted(HOLD.findall(t_txt)):
        alertas.append("fórmulas/figuras perdidas ou alteradas")
    no, nt = numeros(o_txt), numeros(t_txt)
    falt = [n for n in set(no) if no.count(n) > nt.count(n)]
    if falt:
        alertas.append("números ausentes na tradução: " + ", ".join(sorted(falt)[:8]))
    sobra = [n for n in set(nt) if nt.count(n) > no.count(n)]
    if sobra:
        alertas.append("números novos na tradução: " + ", ".join(sorted(sobra)[:8]))
    # linha toda em maiúsculas é título ("THE SEGMENTATION RESULT"): as palavras dela não são siglas
    com_minuscula = "\n".join(l for l in o_txt.splitlines() if re.search(r"[a-z]{2,}", l))
    siglas = set(re.findall(r"\b[A-Z][A-Z0-9]{2,}\b", com_minuscula))
    trocas = siglas_glossario()  # sigla que o glossário manda trocar (FIC -> CIF) não é perda
    perd = [s for s in siglas if s not in t_txt and not (trocas.get(s) and trocas[s] in t_txt)]
    if perd:
        alertas.append("siglas ausentes: " + ", ".join(sorted(perd)[:8]))
    cit_o = len(re.findall(r"et al\.?", o_txt))
    cit_t = len(re.findall(r"et al\.?", t_txt))
    if cit_o != cit_t:
        alertas.append(f"'et al.' no original {cit_o}x, na tradução {cit_t}x")
    low_o, low_t = o_txt.lower(), t_txt.lower()
    for ori, dest in glos:
        if re.search(rf"\b{re.escape(ori)}\b", low_o) and dest and dest not in low_t:
            alertas.append(f"glossário: '{ori}' deveria virar '{dest}'")
    if o_txt.count("|") and o_txt.count("|") != t_txt.count("|"):
        alertas.append("tabela com colunas alteradas")
    if len(t_txt) < 0.5 * len(o_txt) or len(t_txt) > 2.0 * len(o_txt):
        alertas.append("tamanho muito diferente do original (resumo ou repetição?)")
    return alertas


# ───────────────────────── tradução ─────────────────────────
SISTEMA_EXTRA = (
    "\n\nO texto é Markdown. Os marcadores entre colchetes duplos que aparecerem no texto representam "
    "fórmulas ou figuras: copie-os exatamente, no mesmo lugar da frase, sem traduzir nem alterar, e "
    "nunca crie marcador que não esteja no original. Chamadas de citação como [12] ou [3, 4] ficam "
    "exatamente como no original, com colchete simples. Se uma chamada numérica de referência vier "
    "grudada na palavra ou na pontuação por perda de sobrescrito (ex.: \"humans,107\", \"century.2\", "
    "\"studies.1-4\"), mantenha o número junto ao trecho, mas entre colchetes (ex.: \"humanas,[107]\", "
    "\"século.[2]\", \"estudos.[1-4]\") ou em sobrescrito (<sup>107</sup>), sem alterar decimais nem medidas. "
    "Preserve títulos (#), negrito, listas e tabelas com '|' (mesmo número de colunas). Não traduza "
    "nomes de autores, siglas de instrumentos, nem unidades. NUNCA traduza referências bibliográficas "
    "(lista de referências, títulos de artigos ou livros citados, nomes de periódicos, editoras, autores, "
    "anos ou DOIs): mantenha toda referência exatamente no idioma original."
)


# Checagem de sentido (local, sem token): bge-m3 compara original e tradução, e um léxico
# de direção pega inversões (aumentou/reduziu) que a similaridade sozinha deixa passar.
# Limite calibrado em 11/12/2026 com 9 pares: certos 0,877–0,896; errados 0,52–0,83.
LIMITE_SENTIDO = 0.85
# grupo: (gatilho em inglês, gatilho em português, também aceito em inglês, também aceito em português).
# O gatilho abre o alerta; os aceitos só o dispensam ("outperforms" traduzido por "supera"). Lista curta
# de propósito: medida em 25/12/2026 em 5.912 blocos, corta 75% dos alarmes falsos e ainda acusa 96% das
# inversões plantadas que a versão anterior acusava. Palavra genérica aqui esconde erro de verdade.
_DIRECAO = {
    "aumento": (r"\bincreas\w*|\bhigher\b|\belevat\w*|\bgreater\b|\bmore\b|\brais\w*",
                r"\baument\w*|\bmaior\w*|\bmais\b|\belev\w*",
                r"\bhighest\b|\bgreatest\b|\bmost\b|\blarge(?:r|st)\b|\bimprov\w*|\benhanc\w*|\bsuperior\w*"
                r"|\boutperform\w*|\bsurpass\w*|\bexceed\w*|\bfurther\b|\blonger\b|\bstronger\b|\bolder\b"
                r"|\bbroader\b|\bwider\b|\bdeeper\b|\bfaster\b|\bbetter\b|\w+ier\b",
                r"\bsuperior\w*|\bsuper(?:a|am|ou|aram|ando)\b"),
    "redução": (r"\bdecreas\w*|\breduc\w*|\blower\b(?! urinary)|\bless\b|\bfewer\b|\bdeclin\w*",
                r"\breduz\w*|\bredu[çt]\w*|\bdiminu\w*|\bmenor\w*|\bmenos\b|\bqueda\b|\bcaiu\b",
                r"\blowest\b|\bleast\b|\bsmall(?:er|est)\b|\bminim\w*|\bbelow\b|\bdrop\w*|\bfell\b|\bworse\b"
                r"|\binferior\b|\bshorter\b",
                r"\binferior\w*|\babaixo\b|\bca[ií]ram\b|\bdecr[eé]\w*|\bdeclín\w*"),
    "negação": (r"\bnot\b|\bno\b(?!\.)|\bnever\b|\bwithout\b|n['’]t\b",
                r"\bnão\b|\bnenhum\w*|\bnunca\b|\bsem\b",
                r"\bnone\b|\bnor\b|\bneither\b|\bcannot\b|\bnon-?\w+|\w+-free\b|\bfree of\b|\bfail\w*|\black\w*"
                r"|\bun(?:able|seen|changed|affected|known|corrected|clear|likely|labell?ed|prompted|supervised|used)\b",
                r"\bnem\b|\bjamais\b"),
}


def checar_sentido(orig: str, trad: str) -> list[str]:
    alertas = []
    lo, lt = orig.lower(), trad.lower()
    for nome, (en, pt, en_aceito, pt_aceito) in _DIRECAO.items():
        if re.search(en, lo) and not re.search(f"{pt}|{pt_aceito}", lt):
            alertas.append(f"sentido: o original indica {nome} e a tradução não")
        elif re.search(pt, lt) and not re.search(f"{en}|{en_aceito}", lo):
            alertas.append(f"sentido: a tradução indica {nome} que o original não tem")
    if orig.lstrip().startswith("#"):
        return alertas
    try:
        from indexar import gerar_embedding
        sim = float(gerar_embedding(orig) @ gerar_embedding(trad))
        if sim < LIMITE_SENTIDO:
            alertas.append(f"sentido possivelmente diferente do original (similaridade {sim:.2f})")
    except Exception as exc:  # sem bge-m3 a checagem de números/siglas continua valendo, mas avisa
        alertas.append(f"checagem de sentido não rodou ({type(exc).__name__})")
    return alertas


_CRITICOS = (
    "ficou em inglês",
    "fórmulas/figuras",
    "números ausentes",
    "números novos",
    "tabela com colunas",
    "tamanho muito diferente",
    "tradução recusada",
    "marcador inventado",
    "sentido: ",
)


def _alerta_critico(alerta: str) -> bool:
    return any(alerta.startswith(p) for p in _CRITICOS)


def traduzir_sem_chines(texto: str, sistema: str) -> str:
    """Último recurso: frase a frase (ou linha a linha). A frase que insistir no chinês fica no original."""
    linhas = "\n" in texto
    saida = []
    for parte in texto.split("\n") if linhas else frases(texto):
        if re.search(r"[^\W\d_]", parte):
            try:
                parte = traduzir_pagina(parte, sistema)
            except ErroSaida:
                pass
        saida.append(parte)
    return ("\n" if linhas else " ").join(saida)


def traduzir_bloco(orig: str, sistema: str, glos, dica: str = "") -> tuple[str, list[str]]:
    protegido, lista = proteger(orig)
    partes, recusas = [], []
    for p in pedacos(protegido):
        try:
            partes.append(traduzir_pagina_com_reset(p, sistema + dica))
        except ErroSaida as exc:  # entra com alerta (vai para o arquivo de revisão); não para o artigo
            texto = exc.saida or p
            partes.append(traduzir_sem_chines(p, sistema + dica) if tem_chines(p, texto) else texto)
            recusas.append(f"tradução recusada pela checagem: {exc}")
    juntador = "\n" if orig.lstrip().startswith("|") else " "
    saida, avisos_cit = consertar_citacoes(orig, restaurar(juntador.join(partes), lista), len(lista))
    sentido = checar_sentido(orig, saida)  # bge-m3 na CPU: não ocupa a GPU
    return saida, recusas + avisos_cit + checar(orig, saida, glos) + sentido


def _hash(texto: str) -> str:
    return hashlib.sha1(texto.encode("utf-8")).hexdigest()[:16]


def carregar_cache(cache_f: Path, blocos: list[dict]) -> dict:
    """Cache de blocos já traduzidos, só com entradas que correspondem ao bloco de mesmo número.

    Cada entrada guarda o hash do original ('h'). Se a divisão em blocos mudar (Marker refeito,
    regra nova de metadados), a tradução antiga não é usada para outro trecho: o bloco é refeito.
    Cache antigo, sem hash, só vale se os blocos mantidos no original coincidirem um a um."""
    if not cache_f.exists():
        return {}
    cache = json.loads(cache_f.read_text(encoding="utf-8"))
    if any("h" not in c for c in cache.values()):
        originais = [(k, c) for k, c in cache.items() if c.get("origem") == "original"]
        alinhado = (len(cache) == len(blocos) and originais and
                    all(int(k) < len(blocos) and c["t"] == blocos[int(k)]["o"] for k, c in originais))
        if not alinhado:
            print("    cache antigo não corresponde aos blocos atuais; será refeito", flush=True)
            return {}
        for k, c in cache.items():
            c["h"] = _hash(blocos[int(k)]["o"])
    validos = {k: c for k, c in cache.items()
               if int(k) < len(blocos) and c.get("h") == _hash(blocos[int(k)]["o"])}
    # Regra mais nova separa "Acknowledgements References Autor..." em dois blocos. Se o bloco junto
    # tinha ficado no original, os dois pedaços continuam no original.
    for i, (a, b) in enumerate(zip(blocos, blocos[1:])):
        c = cache.get(str(i), {})
        if (str(i) not in validos and b.get("refs") and c.get("origem") == "original"
                and c["t"].split() == a["o"].split() + b["o"].split()):
            for j, parte in ((i, a), (i + 1, b)):
                validos[str(j)] = {"t": parte["o"], "alertas": [], "origem": "original", "h": _hash(parte["o"])}
    return validos


def traduzir_blocos(stem: str, blocos: list[dict]) -> dict:
    pasta = TRAB / stem
    cache_f = pasta / "blocos.json"
    cache = carregar_cache(cache_f, blocos)
    if cache_f.exists():  # também guarda o que carregar_cache descartou por não corresponder
        shutil.copy2(cache_f, cache_f.with_name("blocos.anterior.json"))
    glossario_completo = ler_glossario()
    glos = pares_glossario()
    n_trad = sum(b["traduzir"] for b in blocos)
    feitos = 0
    desde = time.time()
    for i, b in enumerate(blocos):
        k = str(i)
        if b.get("refs"):  # referências bibliográficas nunca podem ser traduzidas
            cache[k] = {"t": b["o"], "alertas": [], "origem": "original", "h": _hash(b["o"])}
            continue
        if cache.get(k, {}).get("origem") == "revisado":  # correção conferida: a rodada nova não apaga
            feitos += b["traduzir"]
            continue
        if not b["traduzir"]:
            cache[k] = {"t": b["o"], "alertas": [], "origem": "original", "h": _hash(b["o"])}
            continue
        # refaz o "original" antigo e o que a GPU gravou com chinês antes desta checagem
        if k in cache and cache[k].get("origem") != "original" and not tem_chines(b["o"], cache[k]["t"]):
            feitos += 1
            continue
        if bloco_ja_portugues(b["o"]):
            cache[k] = {"t": b["o"], "alertas": [], "origem": "original", "h": _hash(b["o"])}
            continue
        if time.time() - desde >= CEDER_A_CADA_S:
            ceder()
            desde = time.time()
        gpu.verificar(gpu.LIMITE_USO_OLLAMA_MB)
        sistema = montar_sistema(filtrar_glossario(glossario_completo, b["o"])) + SISTEMA_EXTRA
        trad, alertas = traduzir_bloco(b["o"], sistema, glos)
        if any(_alerta_critico(a) for a in alertas):
            dica = "\n\nATENÇÃO, corrija na nova tradução: " + "; ".join(alertas)
            trad2, alertas2 = traduzir_bloco(b["o"], sistema, glos, dica)
            if len(alertas2) < len(alertas):
                trad, alertas = trad2, alertas2
        cache[k] = {"t": trad, "alertas": alertas, "origem": "gpu", "h": _hash(b["o"])}
        cache_f.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
        feitos += 1
        print(f"    bloco {feitos}/{n_trad}" + (f"  ({len(alertas)} alerta(s))" if alertas else ""), flush=True)
    cache_f.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
    return cache


# ───────────────────────── Markdown -> LaTeX ─────────────────────────
ESC = {"\\": r"\textbackslash{}", "&": r"\&", "%": r"\%", "$": r"\$", "#": r"\#", "_": r"\_",
       "{": r"\{", "}": r"\}", "~": r"\textasciitilde{}", "^": r"\textasciicircum{}"}


# A fonte do texto (Latin Modern) não tem ≤, ≥, β, μ, ₂ etc.: sem isto o sinal some do PDF, calado.
FORA_DA_FONTE = re.compile(r"[^\x00-\u024F\u02C6-\u02DD\u0300-\u036F\u2000-\u2031\u2039\u203A\u20AC\u2122]+")


def _com_simbolos(t: str, math: bool = False) -> str:
    return FORA_DA_FONTE.sub(lambda m: (r"\text{\simb " if math else r"{\simb ") + m[0] + "}", t)


def _escapar_tex(t: str) -> str:
    return "".join(ESC.get(c, c) for c in t)


def _chaves_balanceadas(s: str) -> bool:
    nivel = 0
    i = 0
    while i < len(s):
        c = s[i]
        if c == "\\":
            i += 2
            continue
        if c == "{":
            nivel += 1
        elif c == "}":
            nivel -= 1
            if nivel < 0:
                return False
        i += 1
    return nivel == 0


def _sanitizar_math(item: str, em_tabela: bool = False) -> str:
    bloco = item.startswith("$$") and item.endswith("$$") and len(item) >= 4
    interno = item[2:-2] if bloco else item[1:-1]
    # Marker às vezes escapa o cifrão de fechamento ($\uparrow\$): se ficar '\' solta no fim, o LaTeX não fecha o modo math.
    if re.search(r"(?<!\\)(?:\\\\)*\\$", interno):
        sem_barra = interno[:-1]
        if sem_barra.strip().startswith("\\"):
            interno = sem_barra
        else:
            return _escapar_tex(interno)
    if not _chaves_balanceadas(interno) or ("&" in interno and r"\begin{" not in interno):
        return _escapar_tex(interno)
    interno = _com_simbolos(interno, math=True)
    if bloco and not em_tabela:
        return r"\[" + interno + r"\]"
    return "$" + interno.replace("\n", " ") + "$"


def _quebrar_linhas_tex(texto: str, limite: int = 1500) -> str:
    """Evita linhas gigantes que estouram o buf_size (200 KB) do XeTeX."""
    saida = []
    for linha in texto.splitlines():
        if len(linha) <= limite:
            saida.append(linha)
            continue
        atual = linha
        while len(atual) > limite:
            corte = atual.rfind(" ", 0, limite)
            if corte <= 0:
                corte = atual.find(" ", limite)
            if corte <= 0:
                break
            saida.append(atual[:corte])
            atual = atual[corte + 1:]
        saida.append(atual)
    return "\n".join(saida)


# Só marcação HTML de verdade sai do texto. Com "<[^>]+>", "p < 0,05 … AUC > 0,8" perdia, calado,
# tudo o que estava entre os dois sinais.
TAG_HTML = re.compile(r"<!--.*?-->|</?(?:a|b|br|center|code|div|em|font|h[1-6]|i|img|li|math|ol|p|pre|small|span|"
                      r"strong|sub|sup|table|tbody|td|th|thead|tr|u|ul)(?:\s+[\w:-]+\s*=[^<>]*)?\s*/?>", re.I)


def tex_inline(t: str, pasta: Path, em_tabela: bool = False) -> str:
    protegido, lista = proteger(t)
    # "\_" e "\*" do Markdown são o próprio sinal: a barra saía no PDF e estragava DOI ("3\_1")
    protegido = re.sub(r"\\([*_#\[\]])", lambda m: "\ue000" if m[1] == "*" else m[1], protegido)
    # antes de escapar: depois, "&lt;" já virou "\&lt;" e sobrava uma barra que fazia o sinal sumir
    s = _escapar_tex(re.sub(r"&(lt|gt|amp);", lambda m: {"lt": "<", "gt": ">", "amp": "&"}[m[1]], protegido))
    s = re.sub(r"\*\*(.+?)\*\*", r"\\textbf{\1}", s)
    s = re.sub(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])", r"\\emph{\1}", s)
    s = re.sub(r"<sup>(.*?)</sup>", r"\\textsuperscript{\1}", s)
    s = re.sub(r"<sub>(.*?)</sub>", r"\\textsubscript{\1}", s)
    s = re.sub(r"<br\s*/?>", r"\\newline ", s)
    s = _com_simbolos(TAG_HTML.sub("", s.replace("\ue000", "*")))

    def volta(m):
        item = lista[int(m.group(1))] if int(m.group(1)) < len(lista) else ""
        if item.startswith("!["):
            mc = re.search(r"\(([^)]*)\)", item)
            caminho = mc.group(1).strip() if mc else ""
            if not caminho or re.match(r"^(?:https?|data):", caminho, re.I) or not (pasta / caminho).is_file():
                nome = Path(caminho).name if caminho and not caminho.startswith("data:") else "imagem"
                return r"\textit{[Figura indispon\'ivel: " + _escapar_tex(nome) + r"]}"
            return (r"\par\begin{center}\includegraphics[width=0.85\linewidth,height=0.75\textheight,keepaspectratio]{"
                    + caminho.replace("\\", "/") + r"}\end{center}\par ")
        if item.startswith("$"):
            return _sanitizar_math(item, em_tabela=em_tabela)
        return item

    return HOLD.sub(volta, s)


def _dividir_celulas_tabela(linha: str) -> list[str]:
    """Divide células por '|' sem cortar fórmulas matemáticas que contenham '|' (ex.: $P(y|x)$)."""
    prot, lista = proteger(linha.strip().strip("|"))
    return [restaurar(c.strip(), lista) for c in prot.split("|")]


def tex_tabela(linhas: list[str], pasta: Path) -> str:
    linhas = [l for l in linhas if not re.match(r"^\|?\s*:?-{2,}", l)]
    if not linhas:
        return ""
    linhas = [_dividir_celulas_tabela(l) for l in linhas]
    ncol = max(len(l) for l in linhas)
    tam = r"\scriptsize" if ncol >= 6 else r"\small"
    # xltabular continua na página seguinte; com tabularx, tabela maior que a página saía cortada
    out = [r"\begingroup" + tam, r"\begin{xltabular}{\linewidth}{" + "|".join(["L"] * ncol).join(["|", "|"]) + "}", r"\hline"]
    for i, l in enumerate(linhas):
        l = l + [""] * (ncol - len(l))
        cel = [tex_inline(c, pasta, em_tabela=True) for c in l]
        # nome comprido (multi_gemini_flash, 0,94(0,87–1,00)) pode quebrar, senão invade a coluna vizinha
        cel = [c if r"\includegraphics" in c else re.sub(r"(\\_|/|(?<=\d)(?=\())", r"\1\\allowbreak{}", c) for c in cel]
        out.append(" & ".join((r"\textbf{" + c + "}") if i == 0 and c else c for c in cel) + r" \\ \hline")
    out += [r"\end{xltabular}", r"\endgroup"]
    return "\n".join(out)


def md_para_tex(blocos_md: list[str], titulo: str, pasta: Path) -> str:
    corpo = []
    # Bloco revisado à mão pode trazer várias partes (títulos, parágrafos, tabela); cada uma é
    # montada separada, senão viram um parágrafo só, com "##" literais e tabelas desfeitas.
    partes = [p.strip("\n") for b in blocos_md
              for p in re.split(r"\n[ \t]*\n|^(#{1,6}[ \t]+.*)$", b, flags=re.M) if p and p.strip()]
    for b in partes:
        # "100723." no começo da linha é número do artigo na revista, não item de lista
        linhas = re.sub(r"\n[ \t]*(?=\d{4,}[.)]\s)", " ", b).splitlines()
        if all(l.lstrip().startswith("|") for l in linhas) and len(linhas) >= 2:
            corpo.append(tex_tabela(linhas, pasta))
            continue
        m = re.match(r"^(#+)\s+(.*)", linhas[0])
        if m and len(linhas) == 1:
            n, txt = len(m.group(1)), tex_inline(m.group(2).strip("* "), pasta)
            corpo.append({1: r"\section*{", 2: r"\section*{", 3: r"\subsection*{"}.get(n, r"\paragraph*{") + txt + "}")
            continue
        if all(re.match(r"^\s*([-*•]|\d+[.)])\s+", l) for l in linhas):
            env = "enumerate" if re.match(r"^\s*\d", linhas[0]) else "itemize"
            # o número vem do texto: lista partida em blocos recomeçava do 1, e a referência [24] virava a 1
            itens = [(rf"\item[{m[1]}] " if (m := re.match(r"\s*(\d+[.)])\s", l)) else r"\item ")
                     + tex_inline(re.sub(r"^\s*([-*•]|\d+[.)])\s+", "", l), pasta) for l in linhas]
            corpo.append(f"\\begin{{{env}}}\n" + "\n".join(itens) + f"\n\\end{{{env}}}")
            continue
        # duas colunas de espaço no fim da linha são quebra no Markdown (ex.: uma referência por linha)
        corpo += [tex_inline(" ".join(l.strip() for l in p.splitlines()), pasta) for p in re.split(r"[ ]{2,}\n", b) if p.strip()]
    pre = (r"\documentclass[11pt,a4paper]{article}" "\n"
           r"\usepackage{fontspec}" "\n"
           r"\usepackage[brazil]{babel}" "\n"
           r"\usepackage{amsmath,amssymb,graphicx,xltabular,booktabs,hyperref,microtype}" "\n"
           r"\usepackage[margin=2.5cm]{geometry}" "\n"
           r"\newfontfamily\simb{Segoe UI Symbol}" "\n"
           # \hspace{0pt} deixa separar em sílabas também a 1ª palavra da célula
           r"\newcolumntype{L}{>{\raggedright\arraybackslash\hspace{0pt}}X}" "\n"
           r"\setlength{\parskip}{0.6em}\setlength{\parindent}{0pt}\sloppy" "\n"
           r"\begin{document}" "\n"
           r'\shorthandoff{"}' "\n"  # no babel em português, a aspa reta engole o espaço seguinte
           r"\noindent\textit{\small Tradu\c{c}\~ao autom\'atica (GPU) com revis\~ao assistida. "
           r"Para leitura: confira no PDF original antes de citar.}\par\medskip" "\n")
    return _quebrar_linhas_tex(pre + "\n\n".join(corpo) + "\n\\end{document}\n")


def compilar(tex: Path) -> bool:
    for flags in (["-Z", "continue-on-errors"], []):
        r = subprocess.run([str(TECTONIC), "-X", "compile", *flags, tex.name], cwd=tex.parent,
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
        if tex.with_suffix(".pdf").exists() and r.returncode == 0:
            return True
        log = (r.stderr or r.stdout)[-1500:]
    (tex.parent / "compilacao.log").write_text(log, encoding="utf-8")
    return tex.with_suffix(".pdf").exists()


# ───────────────────────── arquivo ao lado do PDF ─────────────────────────
# <nome>.traducao.md, na mesma pasta do PDF (PDF\ do cofre não vai para Git nenhum; o painel só o
# serve em 127.0.0.1). Cada bloco começa com um comentário "<!-- bloco N · origem -->"; o original
# vai num callout recolhido do Obsidian e o painel monta as duas colunas a partir dele.
def arquivo_ao_lado(pdf: Path) -> Path:
    return pdf.with_name(pdf.stem + ".traducao.md")


def escrever_ao_lado(pdf: Path, blocos: list[dict], cache: dict, extras: list[list[str]]) -> Path:
    revisados = sum(cache[str(i)].get("origem") == "revisado" for i in range(len(blocos)))
    alertas = sum(bool(cache[str(i)].get("alertas")) for i in range(len(blocos)))
    partes = ["---", f'original: "[[{pdf.name}]]"', f"gerado: {date.today()}", f"modelo: {MODELO}",
              f"blocos_revisados_pelo_claude: {revisados}", f"blocos_com_alerta: {alertas}", "---", "",
              "> [!warning] Tradução automática (GPU local) com revisão pontual do Claude. Serve para LER;",
              "> confira no PDF original antes de citar. Título, autores, revista, DOI e referências ficam no original.", ""]
    for i, b in enumerate(blocos):
        c = cache[str(i)]
        origem = c.get("origem", "original")
        if b.get("refs") or origem == "original" or (not b["traduzir"] and origem != "revisado"):
            partes += [f"<!-- bloco {i} · original -->", b["o"], ""]
            partes += [linha for e in extras[i] for linha in (e, "")]
            continue
        nota = f" · alerta: {'; '.join(c['alertas'])}" if c.get("alertas") else ""
        partes += [f"<!-- bloco {i} · {origem}{nota.replace('--', '–')} -->", "> [!quote]- Original",
                   *("> " + l for l in b["o"].splitlines()), "", c["t"].strip(), ""]
        partes += [linha for e in extras[i] for linha in (e, "")]
    destino = arquivo_ao_lado(pdf)
    destino.write_text("\n".join(partes), encoding="utf-8")
    return destino


def pdf_do_estado(stem: str, est: dict) -> Path | None:
    rel = est.get(stem, {}).get("arquivo")
    return VAULT_DIR / rel if rel else None


# ───────────────────────── montagem e revisão ─────────────────────────
def montar(stem: str, pdf: Path | None = None) -> dict:
    pasta = TRAB / stem
    md_orig = limpar_md((pasta / f"{stem}.md").read_text(encoding="utf-8"))
    blocos = dividir_blocos(md_orig)
    cache = carregar_cache(pasta / "blocos.json", blocos)
    faltam = [i for i, b in enumerate(blocos) if str(i) not in cache]
    if faltam:  # a divisão em blocos mudou desde a tradução: montar misturaria trechos
        sys.exit(f"{stem}: {len(faltam)} bloco(s) sem tradução correspondente. "
                 f"Rode de novo: python traduzir_artigo.py \"{pdf or stem}\"")
    trad = [b["o"] if b.get("refs") else cache[str(i)]["t"] for i, b in enumerate(blocos)]
    # figuras e tabelas recortadas do PDF original (o Marker não as grava)
    feitos = recortes.recortar(pdf, pasta / "recortes") if pdf is not None and pdf.exists() else {}
    originais = [b["o"] for b in blocos]

    def com_recortes(prefixo: str) -> list[str]:
        extras = recortes.distribuir(originais, feitos, prefixo)
        return [parte for t, e in zip(trad, extras) for parte in (t, *e)]

    def relativo(base: Path) -> str:  # caminho da pasta de recortes visto de `base`, próprio para Markdown
        return quote(Path(os.path.relpath(pasta / "recortes", base)).as_posix()) + "/"

    (SAIDA / f"{stem}.pt.md").write_text(f"# {stem}\n\n" + "\n\n".join(com_recortes(relativo(SAIDA))) + "\n",
                                         encoding="utf-8")
    # compila dentro da pasta do Marker, onde estão os recortes
    tex = pasta / f"{stem}.tex"
    tex.write_text(md_para_tex(com_recortes("recortes/"), stem, pasta), encoding="utf-8")
    ok = compilar(tex)
    shutil.copy2(tex, SAIDA / f"{stem}.tex")
    if ok:
        shutil.copy2(tex.with_suffix(".pdf"), SAIDA / f"{stem}.pdf")
    if pdf is not None and pdf.exists():
        escrever_ao_lado(pdf, blocos, cache, recortes.distribuir(originais, feitos, relativo(pdf.parent)))
    return {"pdf": ok, "blocos": blocos, "cache": cache}


def escrever_checagem_e_revisao(stem: str, blocos: list[dict], cache: dict) -> int:
    flags = [(i, cache[str(i)]["alertas"]) for i in range(len(blocos)) if cache[str(i)].get("alertas")]
    linhas = [f"# Checagem automática: {stem}", "",
              f"{len(flags)} bloco(s) com alerta de {sum(b['traduzir'] for b in blocos)} traduzidos.", ""]
    for i, al in flags:
        linhas += [f"## Bloco {i}", *[f"- {a}" for a in al], "", "Original:", "", blocos[i]["o"][:600], ""]
    (SAIDA / f"{stem}_checagem.md").write_text("\n".join(linhas), encoding="utf-8")

    instr = (
        f"# Pedido de revisão: {stem}\n\n"
        "Você é revisor de tradução científica (veterinária e estatística) para o português do Brasil.\n"
        "Abaixo, cada bloco tem ORIGINAL (inglês) e TRADUÇÃO (feita por modelo local). Confira o sentido,\n"
        "números, siglas, nomes, terminologia e concordância. Regras:\n"
        "- Corrija apenas o que estiver errado ou pouco natural; não resuma nem acrescente.\n"
        "- Mantenha Markdown, LaTeX ($...$), tabelas e marcadores [[M0]] como estão.\n"
        "- Chamadas numéricas de referência grudadas em palavra ou pontuação por perda de sobrescrito\n"
        "  (ex.: \"vozes humanas,107\", \"século.2\", \"primárias.1-4\"): nunca deixe o número solto\n"
        "  grudado; mantenha junto ao trecho entre colchetes ([107], [2], [1-4]) ou em sobrescrito\n"
        "  (<sup>107</sup>), sem alterar decimais, medidas nem versões (ex.: 0,05; v.4).\n"
        "- Referências bibliográficas NUNCA podem ser traduzidas (nem títulos de artigos ou livros\n"
        "  citados, nem nomes de periódicos, editoras, autores, anos ou DOIs). Se algum bloco ou\n"
        "  trecho de referências vier traduzido, restaure o ORIGINAL integralmente no idioma de origem.\n"
        "- Termos fixos: tutor (não proprietário); caixa de areia; eixo HHA; siglas FIC/CIF, FLUTD, MEMO como no glossário.\n"
        "- Só vieram os blocos com ALERTA da checagem automática: resolva o problema apontado em cada um.\n\n"
        "FORMATO DA RESPOSTA: devolva SOMENTE os blocos que você alterou, cada um assim:\n\n"
        "### Bloco N\n<tradução corrigida completa do bloco>\n\n"
        "Se corrigiu algum TERMO técnico (não frase), acrescente ao final:\n\n### Glossário\ntermo em inglês = termo em português\n\n"
        "Se nenhum bloco precisar de mudança, responda apenas: SEM ALTERAÇÕES.\n\n---\n"
    )
    partes = [instr]
    # Economia de tokens: só vão ao Claude os blocos que a checagem local marcou.
    for i, b in enumerate(blocos):
        al = cache[str(i)].get("alertas")
        if not b["traduzir"] or not al:
            continue
        partes.append(f"### Bloco {i}" + (f"  (ALERTA: {'; '.join(al)})" if al else "") +
                      f"\nORIGINAL:\n{b['o']}\n\nTRADUÇÃO:\n{cache[str(i)]['t']}\n\n---\n")
    (SAIDA / f"{stem}_PARA_REVISAO.md").write_text("".join(partes), encoding="utf-8")
    return len(flags)


def aplicar_revisao(stem: str) -> int:
    arq = SAIDA / f"{stem}_REVISADO.md"
    if not arq.exists():
        sys.exit(f"Salve a resposta do Claude em: {arq}")
    txt = arq.read_text(encoding="utf-8")
    cache_f = TRAB / stem / "blocos.json"
    cache = json.loads(cache_f.read_text(encoding="utf-8"))
    n = 0
    aprendidos = aprender_glossario(txt)
    if aprendidos:
        print(f"{len(aprendidos)} termo(s) novo(s) no glossário: " + "; ".join(aprendidos))
    for m in re.finditer(r"^### Bloco (\d+)[^\n]*\n(.*?)(?=^### Bloco \d+|^#{2,3}\s*Gloss|\Z)", txt, re.S | re.M | re.I):
        k, novo = m.group(1), re.sub(r"\n-{3,}\s*$", "", m.group(2).strip()).strip()
        if k in cache and novo:
            # [REMOVER]: sobra da extração (rótulo solto de figura); some da tradução, o original fica na nota
            cache[k].update({"t": "" if novo == "[REMOVER]" else novo, "origem": "revisado", "alertas": []})
            n += 1
    cache_f.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
    return n


# ───────────────────────── ritmo da placa ─────────────────────────
def passou_da_hora(ate: str | None) -> bool:
    """--ate 06:30 rodando à noite: depois da meia-noite e antes das 06:30 ainda não passou."""
    if not ate:
        return False
    agora = time.localtime()
    hh, mm = map(int, ate.split(":"))
    limite, atual = hh * 60 + mm, agora.tm_hour * 60 + agora.tm_min
    inicio = getattr(passou_da_hora, "inicio", None)
    if inicio is None:
        inicio = passou_da_hora.inicio = atual
    if inicio <= limite:          # começou antes do limite no mesmo dia
        return atual >= limite or atual < inicio
    return limite <= atual < inicio  # começou à noite: só passa depois do limite da manhã


def pausar(minutos: float) -> None:
    """Intervalo entre artigos, sem segurar a placa: quem está na fila (o Tutor) entra."""
    if minutos > 0:
        print(f"    pausa de {minutos:g} min para a placa descansar...", flush=True)
    time.sleep(max(minutos * 60, JANELA_S))


@contextlib.contextmanager
def vez_na_placa(esfriar_min: float, espera_s: int = 3600):
    """A placa para um artigo. Começa com ela fria (espera até esfriar_min) e sai sem modelo carregado.
    Em 13/12/2026 a placa caiu no 8º artigo seguido de um lote sem pausa."""
    with reservar("tradução de artigo (Marker + Ollama)", GRANDE, espera_s=espera_s):
        fim = time.time() + esfriar_min * 60
        while time.time() < fim and gpu.ler()[1] > TEMP_RETOMAR_C:
            time.sleep(15)
        try:
            yield
        finally:
            descarregar_ollama()


# ───────────────────────── principal ─────────────────────────
def preparar(pdf: Path, est: dict) -> str | None:
    """Fase 1 (só Marker na placa). Devolve mensagem se o artigo deve ser pulado."""
    pag = extrair_paginas_pdf(pdf)
    if not pag:
        est[pdf.stem] = {"estado": "sem texto (escaneado)", "data": str(date.today())}
        return "sem texto no PDF"
    if ja_em_portugues(" ".join(t for _, t in pag[:10])):
        est[pdf.stem] = {"estado": "português", "data": str(date.today())}
        return "já está em português"
    extrair_markdown(pdf)
    return None


def traduzir_e_montar(pdf: Path, est: dict) -> str:
    """Fase 2 (só Ollama na placa)."""
    stem = pdf.stem
    blocos = dividir_blocos(limpar_md((TRAB / stem / f"{stem}.md").read_text(encoding="utf-8")))
    traduzir_blocos(stem, blocos)
    r = montar(stem, pdf)
    n_al = escrever_checagem_e_revisao(stem, r["blocos"], r["cache"])
    est[stem] = {"estado": "traduzido", "data": str(date.today()), "alertas": n_al, "pdf": r["pdf"],
                 "arquivo": (pdf.relative_to(VAULT_DIR) if pdf.is_relative_to(VAULT_DIR) else pdf).as_posix()}
    return f"ok, {n_al} bloco(s) com alerta, PDF {'gerado' if r['pdf'] else 'NÃO compilou (veja o .tex)'}"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("arquivo", nargs="*")
    ap.add_argument("--pasta")
    ap.add_argument("--limite", type=int, default=LIMITE_PADRAO)
    ap.add_argument("--aplicar", metavar="NOME")
    ap.add_argument("--montar", metavar="NOME")
    ap.add_argument("--pausa", type=float, default=PAUSA_PADRAO_MIN,
                    help="minutos de pausa entre artigos, com o modelo fora da placa (padrão 3)")
    ap.add_argument("--ate", metavar="HH:MM", help="não começa artigo novo depois deste horário")
    ap.add_argument("--ocioso", type=float, default=0, metavar="MIN",
                    help="só começa (e só pega artigo novo) com MIN minutos sem teclado/mouse")
    args = ap.parse_args()
    SAIDA.mkdir(exist_ok=True)

    if args.aplicar or args.montar:
        est = ler_estado()
        stem = args.aplicar or args.montar
        if args.aplicar:
            print(f"{aplicar_revisao(stem)} bloco(s) revisados aplicados.")
        r = montar(stem, pdf_do_estado(stem, est))
        escrever_checagem_e_revisao(stem, r["blocos"], r["cache"])
        est.setdefault(stem, {})["estado"] = "revisado" if args.aplicar else est.get(stem, {}).get("estado", "traduzido")
        est[stem]["pdf"] = r["pdf"]
        gravar_estado(est)
        print("PDF atualizado." if r["pdf"] else "PDF não compilou; veja o .tex.")
        return 0

    try:
        requests.get(f"{OLLAMA_URL}/api/tags", timeout=5).raise_for_status()
    except Exception:
        print("Ollama offline. Abra o Ollama e rode de novo.")
        return 1
    if not MARKER.exists() or not TECTONIC.exists():
        print("Marker ou Tectonic não encontrado em C:\\Users\\rcmin\\Ferramentas.")
        return 1
    try:
        with sozinho("lote de tradução"):      # dois lotes se alternando gravariam o _estado.json um por cima do outro
            return traduzir_lote(args)
    except GpuOcupada as exc:
        print(exc)
        return 4


def traduzir_lote(args) -> int:
    est = ler_estado()
    pendentes = [p for p in listar(args) if p.stem not in est]
    if args.arquivo:  # artigo escolhido: traduz, mas avisa se o Duet já fez
        for p in pendentes:
            if (t := traducao_duet(p)):
                print(f"Aviso: o Duet já traduziu este artigo ({t.name}).", flush=True)
    else:  # lote: pula o que o Duet já traduziu
        pendentes = [p for p in pendentes if not traducao_duet(p)]
    lote = pendentes[: args.limite]
    print(f"{len(pendentes)} pendente(s); nesta rodada: {len(lote)}.")
    if not lote:
        return 3  # nada pendente
    prontos = []
    # Estas esperas são sempre sem a placa: o Tutor pode estar usando, e daqui não se descarrega nada.
    pode = lambda: not passou_da_hora(args.ate) and ociosidade.esperar(args.ocioso, lambda: passou_da_hora(args.ate))
    if not pode():
        print(f"Passou de {args.ate} sem o computador ficar parado; nada traduzido.", flush=True)
        return 5
    try:
        with acordado():
            print("FASE 1: extração com o Marker (o Ollama fica descarregado).", flush=True)
            for i, pdf in enumerate(lote, 1):
                pausa = min(args.pausa, 0.5) if i > 1 else 0  # o Marker já sai da placa ao terminar; pausa curta
                if i > 1:
                    pausar(pausa)
                if not pode():
                    print(f"Passou de {args.ate}: paro aqui; o resto fica para a próxima rodada.", flush=True)
                    break
                with vez_na_placa(pausa, 3600 if i > 1 else 600):
                    print(f"[{i}/{len(lote)}] {pdf.name}", flush=True)
                    try:
                        msg = preparar(pdf, est)
                    except gpu.GpuInsegura:
                        raise
                    except Exception as exc:
                        msg = f"erro: {exc}"
                gravar_estado(est)
                if msg:
                    print(f"    {msg}", flush=True)
                else:
                    prontos.append(pdf)
            print("FASE 2: tradução no Ollama (o Marker já terminou).", flush=True)
            for i, pdf in enumerate(prontos, 1):
                pausa = args.pausa if i > 1 else 0
                pausar(pausa)
                if not pode():
                    print(f"Passou de {args.ate}: paro aqui; o Markdown já extraído fica pronto para a próxima rodada.", flush=True)
                    break
                with vez_na_placa(pausa):
                    if i == 1:
                        descarregar_ollama()
                        gpu.esperar_vram_livre()
                    t0 = time.time()
                    print(f"[{i}/{len(prontos)}] {pdf.name}", flush=True)
                    try:
                        msg = traduzir_e_montar(pdf, est)
                    except (gpu.GpuInsegura, GpuOcupada):
                        raise
                    except Exception as exc:
                        msg = f"erro: {exc}"
                gravar_estado(est)
                print(f"    {msg} ({(time.time() - t0) / 60:.1f} min)", flush=True)
    except GpuOcupada as exc:
        print(f"{exc}\nO que já foi traduzido está salvo.")
        return 4  # outra tarefa não soltou a placa: tente de novo mais tarde
    except gpu.GpuInsegura as exc:
        gravar_estado(est)
        print(f"\nPARADO POR SEGURANÇA DA PLACA: {exc}\nO progresso foi salvo; rode de novo quando a placa estiver livre.")
        return 2
    restam = len(pendentes) - len(lote)
    print(f"\nPronto. PDFs em {SAIDA}. Restam {restam} pendente(s).")
    print("Cada tradução está ao lado do PDF (<nome>.traducao.md). Os blocos com alerta estão em")
    print("*_PARA_REVISAO.md, para o Claude revisar; a resposta dele vai em <nome>_REVISADO.md (--aplicar).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
