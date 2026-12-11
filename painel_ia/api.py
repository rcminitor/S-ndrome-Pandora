# -*- coding: utf-8 -*-
"""API FastAPI + Painel Web de Estudo e Escrita da Tese (bge-m3 + qwen2.5-coder)."""

import hashlib
import json
import re
import sqlite3
import threading

import numpy as np
import requests
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel

from config import BASE_DIR, DB_PATH, EMBED_MODEL, LLM_MODEL_ENV, OLLAMA_URL, PROMPT_SISTEMA_PATH, VAULT_DIR
from porteiro_gpu import GRANDE, reservar, situacao as situacao_gpu
from indexar import gerar_embedding, indexar_tudo, init_db, limpar_texto_pdf
from tese_tools import auditar_tese, gerar_ponte_iot_api, ler_capitulo, listar_capitulos, mapear_pdfs_para_fontes

def _post_gpu(nome: str, *args, **kwargs):
    """Chamada ao modelo grande só com a vez garantida pelo porteiro da GPU (uma grande por vez)."""
    with reservar(nome, GRANDE):
        return requests.post(*args, **kwargs)


app = FastAPI(title="Pandora Estudo & Tese Local (GPU)")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

STATIC_DIR = BASE_DIR / "static"

_index_lock = threading.Lock()
_index_estado = {
    "rodando": False,
    "ultima_mensagem": "Pronto.",
    "ultimo_resumo": None,
}


class BuscaReq(BaseModel):
    pergunta: str
    top_k: int = 5
    categoria: str | None = None


class TrechoItem(BaseModel):
    arquivo: str
    categoria: str
    pagina: int
    texto: str
    score: float = 0.0


class EstudarReq(BaseModel):
    pergunta: str
    trechos: list[TrechoItem]
    modo: str = "sintese"  # "sintese" | "mapa" | "pre_fichamento"


class DossieReq(BaseModel):
    ideia_paragrafo: str
    top_k: int = 6


class PreBancaReq(BaseModel):
    capitulo: str = ""
    rascunho: str
    resposta_aluno: str = ""
    historico_tutor: str = ""
    trechos: list[TrechoItem] = []


def detectar_modelos_ollama() -> dict:
    try:
        resp = requests.get(f"{OLLAMA_URL}/api/tags", timeout=3)
        resp.raise_for_status()
        nomes = [m["name"] for m in resp.json().get("models", [])]
        embed_ok = any(n.startswith(EMBED_MODEL) for n in nomes)
        llm_modelo = LLM_MODEL_ENV
        if not llm_modelo:
            cands = [n for n in nomes if "qwen2.5-coder" in n]
            if cands:
                preferido = [c for c in cands if "14b" in c] or [c for c in cands if "7b" in c]
                llm_modelo = preferido[0] if preferido else cands[0]
            else:
                llm_modelo = "qwen2.5-coder:14b"
        return {
            "ollama_online": True,
            "modelos": nomes,
            "embed_ok": embed_ok,
            "llm_modelo": llm_modelo,
            "llm_ok": any(n.startswith(llm_modelo.split(":")[0]) for n in nomes),
        }
    except Exception:
        return {
            "ollama_online": False,
            "modelos": [],
            "embed_ok": False,
            "llm_modelo": LLM_MODEL_ENV or "qwen2.5-coder:7b",
            "llm_ok": False,
        }


def stats_banco() -> dict:
    if not DB_PATH.exists():
        return {"documentos": 0, "chunks": 0, "tokens_indexados": 0}
    conn = sqlite3.connect(str(DB_PATH))
    init_db(conn)
    docs, toks = conn.execute(
        "SELECT COUNT(*), COALESCE(SUM(tokens_estimados), 0) FROM documentos"
    ).fetchone()
    chunks = conn.execute("SELECT COUNT(*) FROM chunks").fetchone()[0]
    conn.close()
    return {"documentos": docs, "chunks": chunks, "tokens_indexados": toks}


def _executar_busca(pergunta: str, top_k: int, categoria: str | None = None) -> dict:
    if not DB_PATH.exists():
        raise HTTPException(status_code=400, detail="Índice ainda não criado. Clique em 'Atualizar Índice'.")

    try:
        q_emb = gerar_embedding(pergunta)
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"Erro ao consultar bge-m3 no Ollama: {exc}")

    conn = sqlite3.connect(str(DB_PATH))
    sql = """
        SELECT c.id, d.arquivo, d.caminho_relativo, d.categoria, d.tokens_estimados,
               c.pagina, c.texto, c.tokens_estimados, c.embedding
        FROM chunks c
        JOIN documentos d ON d.id = c.doc_id
    """
    params = []
    if categoria and categoria != "Todos":
        sql += " WHERE d.categoria = ?"
        params.append(categoria)

    rows = conn.execute(sql, params).fetchall()
    conn.close()

    if not rows:
        return {"resultados": [], "economia": {"tokens_trechos": 0, "tokens_originais": 0, "percentual": 0}}

    matriz = np.vstack([np.frombuffer(r[8], dtype=np.float32) for r in rows])
    scores = matriz @ q_emb
    k = max(1, min(top_k, len(rows)))
    top_idx = np.argsort(scores)[::-1][:k]

    mapa_fontes = mapear_pdfs_para_fontes()
    resultados = []
    docs_vistos = {}
    tokens_trechos = 0
    for idx in top_idx:
        r = rows[int(idx)]
        score = float(scores[int(idx)])
        fonte_info = mapa_fontes.get(r[1].lower(), {})
        texto_limpo = limpar_texto_pdf(r[6])
        resultados.append(
            {
                "id": r[0],
                "arquivo": r[1],
                "caminho_relativo": r[2],
                "categoria": r[3],
                "pagina": r[5],
                "texto": texto_limpo,
                "tokens_estimados": r[7],
                "score": round(score, 4),
                "codigo": fonte_info.get("codigo", ""),
                "titulo_artigo": fonte_info.get("titulo", ""),
                "abnt": fonte_info.get("abnt", ""),
                "procedencia": fonte_info.get("procedencia", ""),
            }
        )
        docs_vistos[r[2]] = r[4]
        tokens_trechos += r[7]

    tokens_originais = sum(docs_vistos.values())
    economia_pct = (
        round((1 - (tokens_trechos / tokens_originais)) * 100, 1)
        if tokens_originais > 0
        else 0.0
    )

    return {
        "resultados": resultados,
        "economia": {
            "tokens_trechos": tokens_trechos,
            "tokens_originais": tokens_originais,
            "percentual": max(0.0, economia_pct),
        },
    }


@app.get("/")
def home():
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/favicon.ico")
def favicon():
    return FileResponse(BASE_DIR / "pandora_painel.ico")


@app.get("/pdf")
def abrir_pdf(caminho: str):
    alvo = (VAULT_DIR / caminho).resolve()
    if not str(alvo).startswith(str(VAULT_DIR.resolve())) or not alvo.exists() or alvo.suffix.lower() != ".pdf":
        raise HTTPException(status_code=404, detail="PDF não encontrado.")
    return FileResponse(alvo, media_type="application/pdf", headers={"Content-Disposition": f'inline; filename="{alvo.name}"'})


class TraduzirReq(BaseModel):
    trechos: list[TrechoItem]


_STOP_EN = frozenset("the of and to in is that for with as are was were be by on this which from or an at not have has had it its their these those between than also may can".split())
_STOP_PT = frozenset("de da do das dos que para com não uma um em os as por mais como foi são ao aos pela pelo seu sua entre também mas ou se na no nas nos".split())


def _ja_esta_em_portugues(texto: str) -> bool:
    """Só pula a tradução quando o português domina claramente; trechos mistos são traduzidos."""
    palavras = re.findall(r"[a-zçãõáéíóúâêô]+", texto.lower())
    if len(palavras) < 20:
        return False
    en = sum(p in _STOP_EN for p in palavras) / len(palavras)
    pt = sum(p in _STOP_PT for p in palavras) / len(palavras)
    return pt > 0.12 and pt > en * 3


_CACHE_TRAD = BASE_DIR / "cache_traducao_trechos.json"


def _ler_cache_trad() -> dict:
    try:
        return json.loads(_CACHE_TRAD.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _gravar_cache_trad(cache: dict) -> None:
    tmp = _CACHE_TRAD.with_suffix(".tmp")
    tmp.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
    tmp.replace(_CACHE_TRAD)


class RevisaoReq(BaseModel):
    original: str
    resposta: str


@app.post("/traduzir/revisao")
def aplicar_revisao_trecho(req: RevisaoReq):
    """Etapa 2 no painel: aplica a correção colada do Claude, ensina o glossário e atualiza o cache."""
    import re as _re
    from traduzir_artigo import MODELO, aprender_glossario
    from traduzir_lote import ler_glossario
    aprendidos = aprender_glossario(req.resposta)
    traducao = _re.split(r"^#{2,3}\s*Gloss[aá]rio\s*$", req.resposta, flags=_re.M | _re.I)[0].strip()
    if not traducao:
        raise HTTPException(status_code=400, detail="Resposta sem tradução corrigida.")
    cache = _ler_cache_trad()
    chave = hashlib.sha256(f"checagem-v2\n{MODELO}\n{ler_glossario()}\n{req.original}".encode("utf-8")).hexdigest()
    cache[chave] = {"t": traducao, "alertas": [], "origem": "revisado"}
    _gravar_cache_trad(cache)
    return {"traducao": traducao, "aprendidos": aprendidos}


@app.post("/traduzir")
def traduzir_trechos(req: TraduzirReq):
    if not req.trechos:
        return {"traducoes": []}
    info = detectar_modelos_ollama()
    if not info["ollama_online"]:
        raise HTTPException(status_code=503, detail="Ollama offline.")

    # Etapa 1 (GPU): mesma máquina do tradutor de artigos — glossário, proteção de fórmulas,
    # checagem de números/siglas/citações, nova tentativa se houver alerta, e cache por hash.
    from traduzir_artigo import MODELO, SISTEMA_EXTRA, pares_glossario, traduzir_bloco
    from traduzir_lote import ler_glossario, montar_sistema
    glossario = ler_glossario()
    sistema = montar_sistema(glossario) + SISTEMA_EXTRA
    glos = pares_glossario()
    cache = _ler_cache_trad()
    traducoes, alertas_lista = [], []
    for t in req.trechos:
        if _ja_esta_em_portugues(t.texto):
            traducoes.append(t.texto)
            alertas_lista.append([])
            continue
        chave = hashlib.sha256(f"checagem-v2\n{MODELO}\n{glossario}\n{t.texto}".encode("utf-8")).hexdigest()
        if chave in cache:
            traducoes.append(cache[chave]["t"])
            alertas_lista.append(cache[chave]["alertas"])
            continue
        try:
            trad, alertas = traduzir_bloco(t.texto, sistema, glos)
            if alertas:
                trad2, al2 = traduzir_bloco(t.texto, sistema, glos,
                                            "\n\nATENÇÃO, corrija na nova tradução: " + "; ".join(alertas))
                if len(al2) < len(alertas):
                    trad, alertas = trad2, al2
            cache[chave] = {"t": trad, "alertas": alertas}
            _gravar_cache_trad(cache)
            traducoes.append(trad)
            alertas_lista.append(alertas)
        except Exception as exc:
            traducoes.append(f"[Erro ao traduzir: {exc}] {t.texto}")
            alertas_lista.append(["erro na tradução"])
    # Etapa 2 (Claude): só os trechos com alerta precisam de revisão.
    return {"modelo": MODELO, "traducoes": traducoes, "alertas": alertas_lista,
            "revisar": [i for i, a in enumerate(alertas_lista) if a]}


@app.get("/status")
def status():
    return {
        "ollama": detectar_modelos_ollama(),
        "gpu": situacao_gpu(),
        "indice": stats_banco(),
        "indexacao": _index_estado,
    }


@app.post("/indexar")
def iniciar_indexacao():
    if _index_estado["rodando"]:
        return {"iniciado": False, "mensagem": "Indexação já está em andamento."}

    def worker():
        with _index_lock:
            _index_estado["rodando"] = True
            _index_estado["ultima_mensagem"] = "Iniciando indexação..."
            try:
                resumo = indexar_tudo(
                    callback=lambda m: _index_estado.update({"ultima_mensagem": m})
                )
                _index_estado["ultimo_resumo"] = resumo
                _index_estado["ultima_mensagem"] = "Indexação concluída."
            except Exception as exc:
                _index_estado["ultima_mensagem"] = f"Erro: {exc}"
            finally:
                _index_estado["rodando"] = False

    threading.Thread(target=worker, daemon=True).start()
    return {"iniciado": True}


@app.post("/buscar")
def buscar(req: BuscaReq):
    pergunta = req.pergunta.strip()
    if not pergunta:
        raise HTTPException(status_code=400, detail="Pergunta vazia.")
    return _executar_busca(pergunta, req.top_k, req.categoria)


@app.post("/estudar")
def estudar(req: EstudarReq):
    if not req.trechos:
        raise HTTPException(status_code=400, detail="Selecione ao menos um trecho.")

    info = detectar_modelos_ollama()
    if not info["ollama_online"]:
        raise HTTPException(status_code=503, detail="Ollama não está respondendo em 127.0.0.1:11434.")

    blocos = [f"### Trecho {i} — [{t.arquivo} | p. {t.pagina}]\n{t.texto}" for i, t in enumerate(req.trechos, start=1)]
    contexto = "\n\n".join(blocos)

    instrucoes = {
        "sintese": (
            "Responda à pergunta do pesquisador usando EXCLUSIVAMENTE os trechos fornecidos. "
            "Cite sempre [arquivo | p. X] após cada afirmação. Se algum dado não constar nos trechos, escreva NÃO CONFIRMADO."
        ),
        "mapa": (
            "Crie um mapa de leitura objetivo dizendo em qual arquivo e página o pesquisador deve conferir cada aspecto "
            "(problema, método, amostra, resultados) com base nos trechos abaixo. Nunca invente páginas ou números."
        ),
        "pre_fichamento": (
            "Monte um rascunho de pré-fichamento em tópicos (Objetivo, Método, Amostra, Achados principais, Citações literais) "
            "usando apenas os trechos abaixo. Marque qualquer campo ausente como NÃO CONFIRMADO e preserve [arquivo | p. X]."
        ),
    }

    if PROMPT_SISTEMA_PATH.exists():
        prompt_sistema = PROMPT_SISTEMA_PATH.read_text(encoding="utf-8").strip()
    else:
        prompt_sistema = (
            "Você é um assistente acadêmico local para a tese sobre Síndrome de Pandora em felinos. "
            "Responda em português. Use APENAS os trechos recuperados; se não constar, diga Não consta na base."
        )
    prompt_usuario = (
        f"Pergunta/Foco: {req.pergunta}\n\n"
        f"Tarefa: {instrucoes.get(req.modo, instrucoes['sintese'])}\n\n"
        f"Trechos recuperados:\n{contexto}"
    )

    try:
        resp = _post_gpu("tutor (estudar)",
            f"{OLLAMA_URL}/api/chat",
            json={
                "model": info["llm_modelo"],
                "stream": False,
                "keep_alive": "2m",
                "messages": [
                    {"role": "system", "content": prompt_sistema},
                    {"role": "user", "content": prompt_usuario},
                ],
                "options": {"temperature": 0.1, "num_ctx": 8192},
            },
            timeout=180,
        )
        resp.raise_for_status()
        return {"modelo": info["llm_modelo"], "resposta": resp.json()["message"]["content"]}
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"Erro ao consultar {info['llm_modelo']}: {exc}")


# ---------------- ROTAS DA TESE (1 a 5) ----------------


@app.get("/tese/capitulos")
def api_capitulos():
    return {"capitulos": listar_capitulos()}


@app.get("/tese/capitulo/{nome}")
def api_ler_capitulo(nome: str):
    try:
        return {"arquivo": nome, "conteudo": ler_capitulo(nome)}
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@app.get("/tese/auditoria")
def api_auditoria():
    return auditar_tese()


@app.get("/tese/ponte-iot")
def api_ponte_iot():
    return gerar_ponte_iot_api()


@app.post("/tese/dossie")
def api_dossie(req: DossieReq):
    ideia = req.ideia_paragrafo.strip()
    if not ideia:
        raise HTTPException(status_code=400, detail="Descreva a ideia do parágrafo ou seção.")
    fich = _executar_busca(ideia, max(2, req.top_k // 2), "Fichamento")
    pdfs = _executar_busca(ideia, req.top_k, "PDF")
    combinados = fich["resultados"] + pdfs["resultados"]
    return {
        "ideia": ideia,
        "evidencias": combinados,
        "economia_pdfs": pdfs["economia"],
    }


@app.post("/tese/pre-banca")
def api_pre_banca(req: PreBancaReq):
    rascunho = req.rascunho.strip()
    if not rascunho:
        raise HTTPException(status_code=400, detail="Cole ou escreva um parágrafo para revisar.")

    info = detectar_modelos_ollama()
    if not info["ollama_online"]:
        raise HTTPException(status_code=503, detail="Ollama não está respondendo.")

    evidencias_txt = ""
    if req.trechos:
        evidencias_txt = "\n\n".join(
            f"- [{t.arquivo} | p. {t.pagina}]: {t.texto}" for t in req.trechos
        )

    prompt_sistema = (
        "Você é um Tutor de Doutorado Socrático (orientador da UFC) acompanhando o Romulo na escrita da tese sobre Síndrome de Pandora em felinos. "
        "Seu papel NÃO é escrever o texto no lugar dele, e sim orientar o raciocínio científico dele: "
        "mostrar o que está forte, apontar o que falta (evidências, páginas, contrapontos, ligação com a lacuna da tese) "
        "e provocar reflexão com situações concretas que uma banca exigente levantaria. "
        "Regras do cofre: nunca invente dados, números ou páginas; exija citação com página quando houver dado numérico; "
        "verifique se 'Núcleo 1' ou 'Núcleo 2' são tratados como agrupamento proposto pela tese. Responda sempre em português."
    )

    bloco_dialogo = ""
    if req.historico_tutor and req.resposta_aluno:
        bloco_dialogo = (
            f"\n\nOrientação anterior do Tutor:\n{req.historico_tutor}\n\n"
            f"Resposta/Reflexão do Romulo às perguntas:\n\"\"\"\n{req.resposta_aluno}\n\"\"\"\n"
            "Avalie a resposta do Romulo, diga se ele está no bom caminho, aponte o que ainda falta amarrar e faça novas perguntas se necessário."
        )

    prompt_usuario = (
        f"Capítulo de contexto: {req.capitulo or 'Não especificado'}\n\n"
        f"Texto escrito pelo Romulo:\n\"\"\"\n{rascunho}\n\"\"\"\n\n"
        f"Evidências recuperadas do acervo:\n{evidencias_txt or '(Nenhuma evidência anexada ainda — avalie estrutura, clareza e o que precisa de citação)'}"
        f"{bloco_dialogo}\n\n"
        "Responda exatamente nestas 4 seções:\n"
        "1. **O que já está no bom caminho** (acertos de argumento e clareza).\n"
        "2. **O que falta neste texto** (lacunas de evidência, citação/página, contraponto metodológico ou conexão com a tese).\n"
        "3. **Situações para você refletir (Olhar de Banca)** (2 situações ou objeções reais que um avaliador faria sobre esse trecho).\n"
        "4. **Perguntas do Tutor para você responder agora** (3 perguntas diretas para você pensar e responder antes de avançar)."
    )

    try:
        resp = _post_gpu("pré-banca",
            f"{OLLAMA_URL}/api/chat",
            json={
                "model": info["llm_modelo"],
                "stream": False,
                "keep_alive": "2m",
                "messages": [
                    {"role": "system", "content": prompt_sistema},
                    {"role": "user", "content": prompt_usuario},
                ],
                "options": {"temperature": 0.2, "num_ctx": 8192},
            },
            timeout=180,
        )
        resp.raise_for_status()
        return {"modelo": info["llm_modelo"], "avaliacao": resp.json()["message"]["content"]}
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"Erro ao consultar {info['llm_modelo']}: {exc}")
