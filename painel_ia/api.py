# -*- coding: utf-8 -*-
"""API FastAPI + Painel Web de Estudo e Escrita da Tese (bge-m3 + qwen3:14b)."""

import json
import re
import sqlite3
import sys
import threading
from contextlib import asynccontextmanager
from pathlib import Path

import numpy as np
import requests
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from config import BASE_DIR, DB_PATH, EMBED_MODEL, LLM_MODEL_ENV, OLLAMA_URL, PROMPT_SISTEMA_PATH, VAULT_DIR
import cache_traducao
import checagens_texto
import conferir_fichamento
import idioma
import revisao_portugues
import tutor_ferramentas
import tutor_guia
import tutor_prompt
import tutor_push
import tutor_rotina
import tutor_sessoes
import tutor_evidencias
from porteiro_gpu import GRANDE, reservar, situacao as situacao_gpu
from indexar import gerar_embedding, indexar_tudo, init_db, limpar_texto_pdf
from tese_tools import (FICHAMENTOS_DIR, auditar_tese, carregar_fontes, gerar_ponte_iot_api, ler_capitulo,
                        listar_capitulos, mapear_pdfs_para_fontes, obras_citadas)
from acesso_remoto import endereco_remoto, origens_remotas   # painel_local, que tese_tools põe no sys.path

def _post_gpu(nome: str, *args, **kwargs):
    """Chamada ao modelo grande só com a vez garantida pelo porteiro da GPU (uma grande por vez)."""
    with reservar(nome, GRANDE):
        return requests.post(*args, **kwargs)


# Só o site publicado e o Painel de Estudo conversam com este painel, além dele mesmo.
REMOTO = endereco_remoto()      # este PC na rede do Tailscale, para o celular; "" = só no próprio PC
ORIGENS = ["https://rcminitor.github.io", "http://127.0.0.1:8765", "http://localhost:8765", *origens_remotas(REMOTO)]


def recusar_estranhos(request: Request):
    """Outro site aberto no navegador não comanda este painel. Sem Origin (scripts, .bat) continua valendo:
    o navegador sempre informa a origem quando um site manda gravar ou executar alguma coisa."""
    origem = request.headers.get("origin")
    if (request.method not in ("GET", "HEAD", "OPTIONS") and origem
            and origem not in ORIGENS and origem != f"http://{request.headers.get('host')}"):
        raise HTTPException(status_code=403, detail="Pedido recusado: veio de outro site.")


@asynccontextmanager
async def _ligado(_app: FastAPI):
    """Enquanto o Painel IA está de pé, uma ronda por minuto manda os avisos (só para quem os ligou)."""
    parar = threading.Event()
    threading.Thread(target=tutor_push.vigiar, args=(ROTINA_DB_PATH, _dia_de_hoje, parar), daemon=True).start()
    try:
        yield
    finally:
        parar.set()


app = FastAPI(title="Pandora Estudo & Tese Local (GPU)", dependencies=[Depends(recusar_estranhos)], lifespan=_ligado)

app.add_middleware(
    CORSMiddleware,
    allow_origins=ORIGENS,
    allow_methods=["*"],
    allow_headers=["*"],
    allow_private_network=True,          # o site publicado lê o dia de hoje neste computador (Chrome)
)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", *([REMOTO] if REMOTO else [])])   # domínio alheio apontado para este PC

STATIC_DIR = BASE_DIR / "static"
SESSOES_DB_PATH = BASE_DIR / "tutor_sessoes.db"
ROTINA_DB_PATH = BASE_DIR / "tutor_rotina.db"      # tempo de foco, datas mudadas, fechamento do dia e avisos


class _Paginas(StaticFiles):
    """A página e os arquivos dela são conferidos a cada visita (o celular não fica com versão velha) e o
    vigia de avisos (sw.js) vale para o painel inteiro."""

    async def get_response(self, path, scope):
        resposta = await super().get_response(path, scope)
        resposta.headers["Cache-Control"] = "no-cache"
        resposta.headers["Service-Worker-Allowed"] = "/"
        return resposta


app.mount("/static", _Paginas(directory=STATIC_DIR), name="static")

_index_lock = threading.Lock()
_index_estado = {
    "rodando": False,
    "ultima_mensagem": "Pronto.",
    "ultimo_resumo": None,
}

_busca_cache_lock = threading.Lock()
_busca_cache = {
    "chave": None,
    "rows": None,
    "matriz": None,
}


def _carregar_cache_busca():
    """Carrega chunks e matriz de embeddings em memória, invalidando se o banco mudar."""
    st = DB_PATH.stat()
    chave = (str(DB_PATH), st.st_mtime_ns, st.st_size)
    with _busca_cache_lock:
        if _busca_cache["chave"] == chave and _busca_cache["rows"] is not None:
            return _busca_cache["rows"], _busca_cache["matriz"]

    conn = sqlite3.connect(str(DB_PATH))
    rows = conn.execute(
        """
        SELECT c.id, d.arquivo, d.caminho_relativo, d.categoria, d.tokens_estimados,
               c.pagina, c.texto, c.tokens_estimados, c.embedding
        FROM chunks c
        JOIN documentos d ON d.id = c.doc_id
        """
    ).fetchall()
    conn.close()

    matriz = np.vstack([np.frombuffer(r[8], dtype=np.float32) for r in rows]) if rows else None
    rows_sem_blob = [r[:8] for r in rows]
    with _busca_cache_lock:
        _busca_cache["chave"] = chave
        _busca_cache["rows"] = rows_sem_blob
        _busca_cache["matriz"] = matriz
    return rows_sem_blob, matriz


def _invalidar_cache_busca():
    with _busca_cache_lock:
        _busca_cache["chave"] = None
        _busca_cache["rows"] = None
        _busca_cache["matriz"] = None


class BuscaReq(BaseModel):
    pergunta: str
    top_k: int = 5
    categoria: str | None = None


class TrechoItem(BaseModel):
    arquivo: str
    categoria: str = "PDF"
    pagina: int = 1
    texto: str
    score: float = 0.0
    caminho_relativo: str = ""
    codigo: str = ""
    titulo_artigo: str = ""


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
    sessao_id: int | None = None
    modo: str = "revisao"
    auto_evidencias: bool = True


class NovaSessaoReq(BaseModel):
    capitulo: str = ""
    titulo: str = ""
    modo: str = "revisao"


class AjudanteEstudoReq(BaseModel):
    arquivo: str = ""
    codigo: str = ""
    titulo: str = ""
    foco: str = ""
    comentarios: str = ""
    guia_resumo: str = ""
    top_k: int = 4


def detectar_modelos_ollama() -> dict:
    try:
        resp = requests.get(f"{OLLAMA_URL}/api/tags", timeout=3)
        resp.raise_for_status()
        nomes = [m["name"] for m in resp.json().get("models", [])]
        embed_ok = any(n.startswith(EMBED_MODEL) for n in nomes)
        llm_modelo = LLM_MODEL_ENV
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
            "llm_modelo": LLM_MODEL_ENV,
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

    rows_all, matriz_all = _carregar_cache_busca()
    if not rows_all or matriz_all is None:
        return {"resultados": [], "economia": {"tokens_trechos": 0, "tokens_originais": 0, "percentual": 0}}

    if categoria and categoria != "Todos":
        indices_cat = [i for i, r in enumerate(rows_all) if r[3] == categoria]
        if not indices_cat:
            return {"resultados": [], "economia": {"tokens_trechos": 0, "tokens_originais": 0, "percentual": 0}}
        rows = [rows_all[i] for i in indices_cat]
        matriz = matriz_all[indices_cat]
    else:
        rows = rows_all
        matriz = matriz_all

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
    return FileResponse(STATIC_DIR / "index.html", headers={"Cache-Control": "no-cache"})


@app.get("/favicon.ico")
def favicon():
    return FileResponse(STATIC_DIR / "icone-192.png", media_type="image/png")


@app.get("/pdf")
def abrir_pdf(caminho: str):
    alvo = (VAULT_DIR / caminho).resolve()
    if not alvo.is_relative_to(VAULT_DIR.resolve()) or not alvo.exists() or alvo.suffix.lower() != ".pdf":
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


class RevisaoReq(BaseModel):
    original: str
    resposta: str


@app.post("/traduzir/revisao")
def aplicar_revisao_trecho(req: RevisaoReq):
    """Etapa 2 no painel: aplica a correção colada do Claude, ensina o glossário e atualiza o cache."""
    import re as _re
    from traduzir_artigo import aprender_glossario
    aprendidos = aprender_glossario(req.resposta)
    traducao = _re.split(r"^#{2,3}\s*Gloss[aá]rio\s*$", req.resposta, flags=_re.M | _re.I)[0].strip()
    if not traducao:
        raise HTTPException(status_code=400, detail="Resposta sem tradução corrigida.")
    cache_traducao.guardar_revisado(req.original, traducao)
    return {"traducao": traducao, "aprendidos": aprendidos}


@app.post("/traduzir")
def traduzir_trechos(req: TraduzirReq):
    if not req.trechos:
        return {"traducoes": []}
    info = detectar_modelos_ollama()
    if not info["ollama_online"]:
        raise HTTPException(status_code=503, detail="Ollama offline.")

    # Etapa 1 (GPU) com cache; o motor é o do traduzir_artigo.py.
    from traduzir_artigo import MODELO
    traducoes, alertas_lista = [], []
    for t in req.trechos:
        if _ja_esta_em_portugues(t.texto):
            traducoes.append(t.texto)
            alertas_lista.append([])
            continue
        try:
            trad, alertas, _ = cache_traducao.traduzir(t.texto)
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
                _invalidar_cache_busca()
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
                "think": False,
                "keep_alive": "15m",
                "messages": [
                    {"role": "system", "content": prompt_sistema + idioma.SO_PORTUGUES},
                    {"role": "user", "content": prompt_usuario},
                ],
                "options": {"temperature": 0.1, "num_ctx": tutor_prompt.NUM_CTX},
            },
            timeout=180,
        )
        resp.raise_for_status()
        tutor_prompt.registrar_uso(VAULT_DIR, acao=f"Estudo ({req.modo})", resultado="Apoio à leitura do acervo",
                                   modelo=info["llm_modelo"], palavras=len(req.pergunta.split()))
        return {"modelo": info["llm_modelo"], "resposta": idioma.limpar(prompt_usuario, resp.json()["message"]["content"])}
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"Erro ao consultar {info['llm_modelo']}: {exc}")


@app.post("/estudar/stream")
def estudar_stream(req: EstudarReq):
    """Versão em streaming (SSE) do resumo de trechos da busca."""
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

    def gerar():
        yield _sse("meta", {"modelo": info["llm_modelo"]})
        partes: list[str] = []
        limpador = idioma.Limpador(prompt_usuario)
        try:
            with reservar("tutor (estudar stream)", GRANDE):
                with requests.post(
                    f"{OLLAMA_URL}/api/chat",
                    json={
                        "model": info["llm_modelo"],
                        "stream": True,
                        "think": False,
                        "keep_alive": "15m",
                        "messages": [
                            {"role": "system", "content": prompt_sistema + idioma.SO_PORTUGUES},
                            {"role": "user", "content": prompt_usuario},
                        ],
                        "options": {"temperature": 0.1, "num_ctx": tutor_prompt.NUM_CTX},
                    },
                    stream=True,
                    timeout=180,
                ) as resp:
                    resp.raise_for_status()
                    for linha in resp.iter_lines(decode_unicode=True):
                        if not linha:
                            continue
                        try:
                            obj = json.loads(linha)
                        except json.JSONDecodeError:
                            continue
                        if obj.get("error"):              # o Ollama avisa a falha no meio do fluxo com HTTP 200
                            raise RuntimeError(obj["error"])
                        pedaco = limpador.limpar((obj.get("message") or {}).get("content", ""))
                        if pedaco:
                            partes.append(pedaco)
                            yield _sse("chunk", {"texto": pedaco})
                        if obj.get("done"):
                            break
                    else:
                        raise RuntimeError("a resposta foi interrompida antes do fim")
            tutor_prompt.registrar_uso(VAULT_DIR, acao=f"Estudo ({req.modo})", resultado="Apoio à leitura do acervo",
                                       modelo=info["llm_modelo"], palavras=len(req.pergunta.split()))
            yield _sse("done", {"modelo": info["llm_modelo"], "resposta": "".join(partes)})
        except Exception as exc:
            yield _sse("error", {"detail": f"Erro ao consultar {info['llm_modelo']}: {exc}"})

    return StreamingResponse(
        gerar(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


def _buscar_trechos_do_artigo(arquivo: str, codigo: str, titulo: str, foco: str, top_k: int = 4,
                              falhas: list[str] | None = None) -> list[dict]:
    """Busca trechos do PDF/fichamento do artigo no índice local; usa busca semântica quando há foco.
    O que falhar na busca entra em `falhas`, para a resposta avisar."""
    falhas = [] if falhas is None else falhas
    if not DB_PATH.exists():
        return []
    nome_arq = Path(arquivo).name.lower() if arquivo else ""
    cod = (codigo or "").strip().lower()
    conn = sqlite3.connect(str(DB_PATH))
    try:
        rows = []
        if nome_arq:
            rows = conn.execute(
                """
                SELECT d.arquivo, d.caminho_relativo, d.categoria, c.pagina, c.texto, c.embedding
                FROM chunks c
                JOIN documentos d ON d.id = c.doc_id
                WHERE LOWER(d.arquivo) = ? OR LOWER(d.caminho_relativo) LIKE ?
                ORDER BY c.pagina ASC, c.id ASC
                """,
                (nome_arq, f"%{nome_arq}"),
            ).fetchall()
        if not rows and cod:
            rows = conn.execute(
                """
                SELECT d.arquivo, d.caminho_relativo, d.categoria, c.pagina, c.texto, c.embedding
                FROM chunks c
                JOIN documentos d ON d.id = c.doc_id
                WHERE d.categoria = 'Fichamento' AND LOWER(d.arquivo) LIKE ?
                ORDER BY c.pagina ASC, c.id ASC
                """,
                (f"{cod} %",),
            ).fetchall()
    finally:
        conn.close()

    if not rows:
        consulta = " ".join(p for p in (titulo, foco) if p).strip()
        if not consulta:
            return []
        try:
            busca = _executar_busca(consulta, max(1, min(top_k, 4)), None)
            return busca.get("resultados", [])
        except Exception as exc:
            falhas.append(f"A busca no acervo falhou ({exc}); a resposta não tem trechos do artigo como apoio.")
            return []

    k = max(1, min(top_k, len(rows), 4))
    selecionados = rows[:k]
    if foco.strip() and len(rows) > k:
        try:
            q_emb = gerar_embedding(f"{titulo} {foco}".strip())
            matriz = np.vstack([np.frombuffer(r[5], dtype=np.float32) for r in rows])
            scores = matriz @ q_emb
            top_idx = np.argsort(scores)[::-1][:k]
            selecionados = [rows[int(i)] for i in top_idx]
        except Exception as exc:
            falhas.append(f"A busca pelo foco falhou ({exc}); usei os primeiros trechos do artigo, que podem não tratar do foco.")
            selecionados = rows[:k]

    return [
        {
            "arquivo": r[0],
            "caminho_relativo": r[1],
            "categoria": r[2],
            "pagina": int(r[3]),
            "texto": limpar_texto_pdf(r[4]),
        }
        for r in selecionados
    ]


@app.post("/estudo/ajudante")
def api_ajudante_estudo(req: AjudanteEstudoReq):
    """Ajudante do Tutor: gera proposta de estudo e comentários analíticos para um PDF do acervo."""
    if not (req.titulo.strip() or req.arquivo.strip() or req.codigo.strip()):
        raise HTTPException(status_code=400, detail="Selecione um artigo antes de consultar o Ajudante do Tutor.")

    falhas_busca: list[str] = []
    trechos = _buscar_trechos_do_artigo(req.arquivo, req.codigo, req.titulo, req.foco, req.top_k, falhas_busca)

    try:
        prompt_sistema, prompt_usuario, avisos = tutor_prompt.montar_prompt_ajudante_tutor(
            titulo=req.titulo,
            codigo=req.codigo,
            foco=req.foco,
            trechos=trechos,
            comentarios_pesquisador=req.comentarios,
            guia_resumo=req.guia_resumo,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    avisos.extend(falhas_busca)

    registro = {
        "vault_dir": VAULT_DIR,
        "acao": "Ajudante do Tutor",
        "capitulo": f"#{req.codigo}" if req.codigo else (req.titulo[:40] or "PDF"),
        "palavras": len(f"{req.foco} {req.comentarios}".split()),
        "alertas": avisos,
    }
    if tutor_prompt.pede_escrita(avisos):
        tutor_prompt.registrar_uso(resultado="Recusado: proteção da autoria", modelo="nenhum", **registro)
        return {
            "modelo": "bloqueio preventivo",
            "avisos": avisos,
            "trechos": trechos,
            "resposta": tutor_prompt.resposta_recusa(
                "o Ajudante do Tutor não escreve, não reescreve e não completa texto da qualificação, da tese ou dos artigos."
            ),
        }

    info = detectar_modelos_ollama()
    if not info["ollama_online"]:
        raise HTTPException(status_code=503, detail="Ollama não está respondendo em 127.0.0.1:11434.")

    try:
        resp = _post_gpu(
            "ajudante do tutor",
            f"{OLLAMA_URL}/api/chat",
            json={
                "model": info["llm_modelo"],
                "stream": False,
                "think": False,
                "keep_alive": "15m",
                "messages": [
                    {"role": "system", "content": prompt_sistema + idioma.SO_PORTUGUES},
                    {"role": "user", "content": prompt_usuario},
                ],
                "options": {
                    "temperature": 0.2,
                    "num_ctx": tutor_prompt.NUM_CTX,
                    "num_predict": tutor_prompt.NUM_PREDICT,
                },
            },
            timeout=240,
        )
        resp.raise_for_status()
        corpo = resp.json()
        if corpo.get("done_reason") == "length":
            avisos.append("A resposta do Ajudante do Tutor chegou no limite de tamanho e pode estar incompleta.")
        tutor_prompt.registrar_uso(
            resultado="Proposta de estudo e comentários gerados (sem escrever texto da tese)",
            modelo=info["llm_modelo"],
            **registro,
        )
        return {
            "modelo": info["llm_modelo"],
            "avisos": avisos,
            "trechos": trechos,
            "resposta": idioma.limpar(prompt_usuario, corpo["message"]["content"]),
        }
    except Exception as exc:
        tutor_prompt.registrar_uso(resultado="Erro ao consultar o modelo", modelo=info["llm_modelo"], **registro)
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


@app.get("/tese/ferramentas")
def api_ferramentas(consulta: str = ""):
    if consulta.strip():
        return {
            "consulta": consulta.strip(),
            "recomendadas": tutor_ferramentas.buscar_ferramentas_relevantes(consulta, max_itens=4),
        }
    return tutor_ferramentas.listar_catalogo()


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


# ---------------- SESSÕES DO TUTOR E BUSCA AUTOMÁTICA ----------------


@app.get("/tese/sessoes")
def api_listar_sessoes():
    return {"sessoes": tutor_sessoes.listar_sessoes(SESSOES_DB_PATH)}


@app.post("/tese/sessoes")
def api_criar_sessao(req: NovaSessaoReq):
    return tutor_sessoes.criar_sessao(SESSOES_DB_PATH, req.capitulo, req.titulo, req.modo)


@app.get("/tese/sessoes/{sessao_id}")
def api_obter_sessao(sessao_id: int):
    sessao = tutor_sessoes.obter_sessao(SESSOES_DB_PATH, sessao_id)
    if not sessao:
        raise HTTPException(status_code=404, detail="Sessão de tutoria não encontrada.")
    return sessao


@app.delete("/tese/sessoes/{sessao_id}")
def api_excluir_sessao(sessao_id: int):
    if not tutor_sessoes.excluir_sessao(SESSOES_DB_PATH, sessao_id):
        raise HTTPException(status_code=404, detail="Sessão de tutoria não encontrada.")
    return {"excluida": True, "id": sessao_id}


def _enriquecer_trechos_com_caminho(trechos: list[dict]) -> list[dict]:
    """Completa caminho_relativo a partir de pandora_index.db para permitir abrir o PDF na página."""
    if not trechos or not DB_PATH.exists():
        return trechos
    faltantes = {t["arquivo"].lower() for t in trechos if t.get("arquivo") and not t.get("caminho_relativo")}
    if not faltantes:
        return trechos
    try:
        conn = sqlite3.connect(str(DB_PATH))
        rows = conn.execute("SELECT LOWER(arquivo), caminho_relativo, categoria FROM documentos").fetchall()
        conn.close()
        mapa = {r[0]: (r[1], r[2]) for r in rows}
        for t in trechos:
            if not t.get("caminho_relativo"):
                achado = mapa.get(str(t.get("arquivo", "")).lower())
                if achado:
                    t["caminho_relativo"] = achado[0]
                    if not t.get("categoria"):
                        t["categoria"] = achado[1]
    except Exception:
        pass
    return trechos


def _carregar_evidencias_salvas(evidencias_meta: list[dict]) -> list[dict]:
    """Recarrega o texto das evidências do turno anterior direto do SQLite (0 GPU / 0 bge-m3)."""
    if not evidencias_meta or not DB_PATH.exists():
        return []
    saida: list[dict] = []
    try:
        conn = sqlite3.connect(str(DB_PATH))
        for ev in evidencias_meta:
            arq = str(ev.get("arquivo", "")).strip()
            pag = int(ev.get("pagina", 1) or 1)
            if not arq:
                continue
            row = conn.execute(
                """
                SELECT d.arquivo, d.caminho_relativo, d.categoria, c.pagina, c.texto
                FROM chunks c
                JOIN documentos d ON d.id = c.doc_id
                WHERE LOWER(d.arquivo) = ? AND c.pagina = ?
                ORDER BY c.id ASC
                LIMIT 1
                """,
                (arq.lower(), pag),
            ).fetchone()
            if row:
                saida.append({
                    "arquivo": row[0],
                    "caminho_relativo": row[1],
                    "categoria": row[2],
                    "pagina": int(row[3]),
                    "texto": limpar_texto_pdf(row[4]),
                    "score": 0.0,
                    "codigo": ev.get("codigo", ""),
                    "titulo_artigo": ev.get("titulo_artigo", ""),
                })
        conn.close()
    except Exception:
        return []
    return saida


def _citacoes_ou_codigos(texto: str) -> set[str]:
    cods = tutor_evidencias.codigos(texto)
    cits = {f"{a.lower()}:{ano}" for a, ano in tutor_evidencias.citacoes(texto or "")}
    return cods | cits


def _buscar_evidencias_automaticas(rascunho, ja_anexados, max_total=tutor_evidencias.MAX_EVIDENCIAS, capitulo=""):
    return tutor_evidencias.recuperar(
        rascunho, _enriquecer_trechos_com_caminho([dict(t) for t in ja_anexados]),
        DB_PATH, carregar_fontes(), gerar_embedding, max_total, obras_citadas(capitulo))


def _evidencias_resumo(trechos: list[dict]) -> list[dict]:
    return [
        {
            "arquivo": t.get("arquivo", ""),
            "caminho_relativo": t.get("caminho_relativo", ""),
            "categoria": t.get("categoria", "PDF"),
            "pagina": int(t.get("pagina", 1) or 1),
            "codigo": t.get("codigo", ""),
            "titulo_artigo": t.get("titulo_artigo", ""),
            "url_pdf": tutor_evidencias.url_pdf(t),
        }
        for t in trechos
    ]


MODOS_SEM_CHECAGEM = ("ferramentas", "plano")      # o que vai na caixa é pergunta, não é texto da tese


def _dia_de_hoje() -> dict:
    return tutor_rotina.hoje(ROTINA_DB_PATH, vault_dir=VAULT_DIR)


def _contexto_do_plano() -> tuple[str, str]:
    """Para o modo Meu plano: o que o modelo recebe (datas, blocos, números e perguntas de hoje, conferidos no
    código) e o começo da resposta. "O que fazer agora" é escrito aqui porque o modelo trocava o horário dos blocos."""
    dia = _dia_de_hoje()
    guia = tutor_guia.como_escrever(VAULT_DIR, dia["datas"], dia["dia"])
    contexto = "\n".join(x for x in (tutor_rotina.contexto_para_o_tutor(dia), tutor_guia.perguntas_em_texto(guia)) if x)
    faca = dia["faca_agora"]
    agora = f"{faca['titulo']}. {faca['texto']}".strip()
    if faca["acao"] == "comecar":
        agora += " Ligue o cronômetro na aba Hoje."
    return contexto, f"1. **O que fazer agora**\n{agora}\n\n"


def _avisar_datas(prep: dict, resposta: str, avisos: list[str]) -> None:
    fora = tutor_rotina.datas_fora_do_plano(resposta, prep["contexto_plano"]) if prep["modo"] == "plano" else []
    if fora:
        avisos.append(f"Data que não está no seu plano: {', '.join(fora)}. Não confie nela; vale a aba Hoje.")


def _preparar_chamada_tutor(req: PreBancaReq) -> dict:
    rascunho = req.rascunho.strip()
    if not rascunho:
        raise HTTPException(status_code=400, detail="Cole ou escreva um parágrafo para revisar.")

    modo = req.modo if req.modo in tutor_sessoes.MODOS_VALIDOS else "revisao"
    sessao = tutor_sessoes.obter_sessao(SESSOES_DB_PATH, req.sessao_id) if req.sessao_id else None
    if sessao is None:
        titulo_auto = (req.capitulo or "").strip() or (rascunho[:48] + ("..." if len(rascunho) > 48 else ""))
        sessao = tutor_sessoes.criar_sessao(SESSOES_DB_PATH, req.capitulo, titulo_auto, modo)
        sessao["turnos"] = []

    turnos_anteriores = sessao.get("turnos", [])
    historico_tutor = req.historico_tutor.strip()
    if not historico_tutor and turnos_anteriores:
        historico_tutor = tutor_sessoes.formatar_historico_sessao(
            turnos_anteriores, max_chars=tutor_prompt.MAX_CHARS_HISTORICO
        )

    diff_resumo = ""
    if turnos_anteriores and modo != "plano":
        ultimo_rascunho = turnos_anteriores[-1].get("rascunho", "")
        diff_resumo = tutor_sessoes.resumir_diff_rascunho(ultimo_rascunho, rascunho)

    trechos_iniciais = [
        {
            "arquivo": t.arquivo,
            "caminho_relativo": t.caminho_relativo,
            "categoria": t.categoria,
            "pagina": t.pagina,
            "texto": t.texto,
            "score": t.score,
            "codigo": t.codigo,
            "titulo_artigo": t.titulo_artigo,
        }
        for t in req.trechos
    ]
    avisos_extras: list[str] = []
    reaproveitou_sessao = False
    contexto_ferramentas = contexto_plano = abertura = ""
    if modo == "plano":
        try:
            contexto_plano, abertura = _contexto_do_plano()
        except ValueError as exc:
            raise HTTPException(status_code=500, detail=f"Não consegui ler o seu plano: {exc}") from exc
        trechos_usados = []
    elif modo == "ferramentas":
        consulta_ferr = tutor_ferramentas.consulta_do_tutor(req.capitulo, rascunho, req.resposta_aluno)
        ferramentas_sel = tutor_ferramentas.buscar_ferramentas_relevantes(consulta_ferr, max_itens=4)
        contexto_ferramentas = tutor_ferramentas.formatar_contexto_ferramentas(ferramentas_sel)
        trechos_usados = _enriquecer_trechos_com_caminho(trechos_iniciais)
    else:
        if not trechos_iniciais and turnos_anteriores and req.auto_evidencias:
            ultimo_turno = turnos_anteriores[-1]
            novas_refs = _citacoes_ou_codigos(rascunho) - _citacoes_ou_codigos(ultimo_turno.get("rascunho", ""))
            if not novas_refs:
                reaproveitadas = _carregar_evidencias_salvas(ultimo_turno.get("evidencias", []))
                if reaproveitadas:
                    trechos_usados = reaproveitadas
                    reaproveitou_sessao = True
                    avisos_extras.append(
                        f"Reaproveitei {len(reaproveitadas)} evidência(s) desta sessão (0 GPU extra na busca)."
                    )
        if not reaproveitou_sessao:
            if req.auto_evidencias:
                trechos_usados, avisos_extras = _buscar_evidencias_automaticas(
                    rascunho, trechos_iniciais, capitulo=req.capitulo or sessao.get("capitulo", ""))
            else:
                trechos_usados = _enriquecer_trechos_com_caminho(trechos_iniciais)

    evidencias_selecionadas = []
    try:
        prompt_sistema, prompt_usuario, avisos = tutor_prompt.montar_prompt_pre_banca(
            rascunho=rascunho,
            capitulo=req.capitulo or sessao.get("capitulo", ""),
            trechos=trechos_usados,
            resposta_aluno=req.resposta_aluno,
            historico_tutor=historico_tutor,
            perfil="" if modo == "plano" else tutor_prompt.carregar_perfil(VAULT_DIR),
            diff_rascunho=diff_resumo,
            modo=modo,
            max_trechos=tutor_evidencias.MAX_EVIDENCIAS,
            evidencias_selecionadas=evidencias_selecionadas,
            avisos_evidencias=avisos_extras,
            contexto_ferramentas=contexto_ferramentas,
            contexto_plano=contexto_plano,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    avisos = avisos_extras + avisos
    return {
        "sessao_id": int(sessao["id"]),
        "modo": modo,
        "rascunho": rascunho,
        "contexto_plano": contexto_plano,
        "abertura": abertura,
        "capitulo": req.capitulo or sessao.get("capitulo", ""),
        "resposta_aluno": req.resposta_aluno.strip(),
        "diff_resumo": diff_resumo,
        "evidencias_usadas": _evidencias_resumo(evidencias_selecionadas),
        "prompt_sistema": prompt_sistema,
        "prompt_usuario": prompt_usuario,
        "avisos": avisos,
    }


def _leitura_argumento(info: dict, prep: dict) -> str:
    """Segunda chamada, curta, só para o argumento. Falha aqui nunca derruba a análise principal."""
    sistema, usuario = tutor_prompt.montar_prompt_argumento(prep["rascunho"], prep["capitulo"])
    try:
        resp = requests.post(
            f"{OLLAMA_URL}/api/chat",
            json={
                "model": info["llm_modelo"], "stream": False, "think": False, "keep_alive": "15m",
                "messages": [{"role": "system", "content": sistema + idioma.SO_PORTUGUES}, {"role": "user", "content": usuario}],
                "options": {"temperature": 0.2, "num_ctx": tutor_prompt.NUM_CTX,
                            "num_predict": tutor_prompt.NUM_PREDICT_ARGUMENTO},
            },
            timeout=120,
        )
        resp.raise_for_status()
        return idioma.limpar(usuario, resp.json()["message"]["content"]).strip()
    except Exception as exc:
        print(f"AVISO: leitura focada no argumento falhou: {exc}", file=sys.stderr, flush=True)
        return ""


AVISO_SEM_ARGUMENTO = "A leitura focada no argumento não respondeu; ficou só a análise principal."


@app.post("/tese/pre-banca")
def api_pre_banca(req: PreBancaReq):
    prep = _preparar_chamada_tutor(req)
    avisos = prep["avisos"]
    registro = {
        "vault_dir": VAULT_DIR,
        "acao": f"Tutor ({prep['modo']})",
        "capitulo": prep["capitulo"],
        "palavras": len(prep["rascunho"].split()),
        "alertas": avisos,
    }

    if tutor_prompt.pede_escrita(avisos):
        tutor_prompt.registrar_uso(resultado="Recusado: proteção da autoria", modelo="nenhum", **registro)
        recusa = tutor_prompt.resposta_recusa(
            "o Tutor não escreve, não reescreve e não completa texto da qualificação, da tese ou dos artigos."
        )
        tutor_sessoes.registrar_turno(
            SESSOES_DB_PATH, prep["sessao_id"], prep["modo"], prep["rascunho"],
            prep["resposta_aluno"], recusa, "nenhum (pedido recusado pela regra)",
            avisos, prep["evidencias_usadas"], capitulo=prep["capitulo"],
        )
        return {
            "sessao_id": prep["sessao_id"],
            "modo": prep["modo"],
            "modelo": "nenhum (pedido recusado pela regra)",
            "avisos": avisos,
            "recusado": True,
            "diff_resumo": prep["diff_resumo"],
            "evidencias_usadas": prep["evidencias_usadas"],
            "avaliacao": recusa,
        }

    if prep["modo"] not in MODOS_SEM_CHECAGEM:
        achados = _checar_texto(prep["rascunho"], usar_busca=False, capitulo=prep["capitulo"])
        avisos.extend(achados["avisos"])
        prompt_usuario = checagens_texto.anexar_ao_prompt(prep["prompt_sistema"], prep["prompt_usuario"], achados)
    else:
        prompt_usuario = prep["prompt_usuario"]

    info = detectar_modelos_ollama()
    if not info["ollama_online"]:
        raise HTTPException(status_code=503, detail="Ollama não está respondendo.")

    try:
        resp = _post_gpu(
            "pré-banca",
            f"{OLLAMA_URL}/api/chat",
            json={
                "model": info["llm_modelo"],
                "stream": False,
                "think": False,
                "keep_alive": "15m",
                "messages": [
                    {"role": "system", "content": prep["prompt_sistema"] + idioma.SO_PORTUGUES},
                    {"role": "user", "content": prompt_usuario},
                ],
                "options": {
                    "temperature": 0.2,
                    "num_ctx": tutor_prompt.NUM_CTX,
                    "num_predict": tutor_prompt.NUM_PREDICT,
                },
            },
            timeout=300,
        )
        resp.raise_for_status()
        dados = resp.json()
        if dados.get("done_reason") == "length":
            avisos.append("A resposta do Tutor chegou no limite de tamanho e pode estar incompleta.")
        avaliacao = prep.get("abertura", "") + idioma.limpar(prompt_usuario, dados["message"]["content"])
        if tutor_prompt.usa_leitura_argumento(prep["modo"]):
            with reservar("pré-banca (argumento)", GRANDE):
                argumento = _leitura_argumento(info, prep)
            if argumento:
                avaliacao = tutor_prompt.juntar_argumento(avaliacao, argumento)
            else:
                avisos.append(AVISO_SEM_ARGUMENTO)
        _avisar_datas(prep, avaliacao, avisos)
        tutor_prompt.registrar_uso(
            resultado="Análise feita (aponta e pergunta, sem escrever)",
            modelo=info["llm_modelo"],
            **registro,
        )
        tutor_sessoes.registrar_turno(
            SESSOES_DB_PATH, prep["sessao_id"], prep["modo"], prep["rascunho"],
            prep["resposta_aluno"], avaliacao, info["llm_modelo"],
            avisos, prep["evidencias_usadas"], capitulo=prep["capitulo"],
        )
        return {
            "sessao_id": prep["sessao_id"],
            "modo": prep["modo"],
            "modelo": info["llm_modelo"],
            "avaliacao": avaliacao,
            "avisos": avisos,
            "diff_resumo": prep["diff_resumo"],
            "evidencias_usadas": prep["evidencias_usadas"],
        }
    except Exception as exc:
        tutor_prompt.registrar_uso(resultado="Erro ao consultar o modelo", modelo=info["llm_modelo"], **registro)
        raise HTTPException(status_code=503, detail=f"Erro ao consultar {info['llm_modelo']}: {exc}")


def _sse(evento: str, payload: dict) -> str:
    return f"event: {evento}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"


@app.post("/tese/pre-banca/stream")
def api_pre_banca_stream(req: PreBancaReq):
    """Versão em streaming (SSE) do Tutor de Tese: envia tokens conforme a GPU gera."""
    prep = _preparar_chamada_tutor(req)
    avisos = prep["avisos"]
    registro = {
        "vault_dir": VAULT_DIR,
        "acao": f"Tutor ({prep['modo']})",
        "capitulo": prep["capitulo"],
        "palavras": len(prep["rascunho"].split()),
        "alertas": avisos,
    }

    if tutor_prompt.pede_escrita(avisos):
        tutor_prompt.registrar_uso(resultado="Recusado: proteção da autoria", modelo="nenhum", **registro)
        recusa = tutor_prompt.resposta_recusa(
            "o Tutor não escreve, não reescreve e não completa texto da qualificação, da tese ou dos artigos."
        )
        tutor_sessoes.registrar_turno(
            SESSOES_DB_PATH, prep["sessao_id"], prep["modo"], prep["rascunho"],
            prep["resposta_aluno"], recusa, "nenhum (pedido recusado pela regra)",
            avisos, prep["evidencias_usadas"], capitulo=prep["capitulo"],
        )

        def gen_recusa():
            yield _sse("meta", {
                "sessao_id": prep["sessao_id"],
                "modo": prep["modo"],
                "modelo": "nenhum (pedido recusado pela regra)",
                "avisos": avisos,
                "diff_resumo": prep["diff_resumo"],
                "evidencias_usadas": prep["evidencias_usadas"],
            })
            yield _sse("done", {
                "sessao_id": prep["sessao_id"],
                "modo": prep["modo"],
                "modelo": "nenhum (pedido recusado pela regra)",
                "avisos": avisos,
                "recusado": True,
                "diff_resumo": prep["diff_resumo"],
                "evidencias_usadas": prep["evidencias_usadas"],
                "avaliacao": recusa,
            })

        return StreamingResponse(gen_recusa(), media_type="text/event-stream")

    if prep["modo"] not in MODOS_SEM_CHECAGEM:
        achados = _checar_texto(prep["rascunho"], usar_busca=False, capitulo=prep["capitulo"])
        avisos.extend(achados["avisos"])
        prompt_usuario = checagens_texto.anexar_ao_prompt(prep["prompt_sistema"], prep["prompt_usuario"], achados)
    else:
        prompt_usuario = prep["prompt_usuario"]

    info = detectar_modelos_ollama()
    if not info["ollama_online"]:
        raise HTTPException(status_code=503, detail="Ollama não está respondendo.")

    def gerar():
        yield _sse("meta", {
            "sessao_id": prep["sessao_id"],
            "modo": prep["modo"],
            "modelo": info["llm_modelo"],
            "avisos": avisos,
            "diff_resumo": prep["diff_resumo"],
            "evidencias_usadas": prep["evidencias_usadas"],
        })
        partes: list[str] = []
        limpador = idioma.Limpador(prompt_usuario)
        done_reason = ""
        if prep.get("abertura"):
            partes.append(prep["abertura"])
            yield _sse("chunk", {"texto": prep["abertura"]})
        try:
            with reservar("pré-banca (stream)", GRANDE):
                with requests.post(
                    f"{OLLAMA_URL}/api/chat",
                    json={
                        "model": info["llm_modelo"],
                        "stream": True,
                        "think": False,
                        "keep_alive": "15m",
                        "messages": [
                            {"role": "system", "content": prep["prompt_sistema"] + idioma.SO_PORTUGUES},
                            {"role": "user", "content": prompt_usuario},
                        ],
                        "options": {
                            "temperature": 0.2,
                            "num_ctx": tutor_prompt.NUM_CTX,
                            "num_predict": tutor_prompt.NUM_PREDICT,
                        },
                    },
                    stream=True,
                    timeout=300,
                ) as resp:
                    resp.raise_for_status()
                    for linha in resp.iter_lines(decode_unicode=True):
                        if not linha:
                            continue
                        try:
                            obj = json.loads(linha)
                        except json.JSONDecodeError:
                            continue
                        if obj.get("error"):              # o Ollama avisa a falha no meio do fluxo com HTTP 200
                            raise RuntimeError(obj["error"])
                        pedaco = limpador.limpar((obj.get("message") or {}).get("content", ""))
                        if pedaco:
                            partes.append(pedaco)
                            yield _sse("chunk", {"texto": pedaco})
                        if obj.get("done"):
                            done_reason = obj.get("done_reason") or ""
                            break
                    else:
                        raise RuntimeError("a resposta foi interrompida antes do fim")
                if tutor_prompt.usa_leitura_argumento(prep["modo"]):
                    argumento = _leitura_argumento(info, prep)
                    if argumento:
                        extra = tutor_prompt.sufixo_argumento(argumento)
                        partes.append(extra)
                        yield _sse("chunk", {"texto": extra})
                    else:
                        avisos.append(AVISO_SEM_ARGUMENTO)

            if done_reason == "length":
                avisos.append("A resposta do Tutor chegou no limite de tamanho e pode estar incompleta.")
            avaliacao = "".join(partes)
            _avisar_datas(prep, avaliacao, avisos)
            tutor_prompt.registrar_uso(
                resultado="Análise feita (aponta e pergunta, sem escrever)",
                modelo=info["llm_modelo"],
                **registro,
            )
            tutor_sessoes.registrar_turno(
                SESSOES_DB_PATH, prep["sessao_id"], prep["modo"], prep["rascunho"],
                prep["resposta_aluno"], avaliacao, info["llm_modelo"],
                avisos, prep["evidencias_usadas"], capitulo=prep["capitulo"],
            )
            yield _sse("done", {
                "sessao_id": prep["sessao_id"],
                "modo": prep["modo"],
                "modelo": info["llm_modelo"],
                "avaliacao": avaliacao,
                "avisos": avisos,
                "diff_resumo": prep["diff_resumo"],
                "evidencias_usadas": prep["evidencias_usadas"],
            })
        except Exception as exc:
            tutor_prompt.registrar_uso(resultado="Erro ao consultar o modelo", modelo=info["llm_modelo"], **registro)
            yield _sse("error", {"detail": f"Erro ao consultar {info['llm_modelo']}: {exc}"})

    return StreamingResponse(
        gerar(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.get("/tese/regras")
def api_regras():
    """O que a IA pode e não pode no projeto, pelas normas (mostrado na tela do Tutor)."""
    return {"texto": tutor_prompt.texto_regras()}


class CopiaNuvemReq(BaseModel):
    capitulo: str = ""
    rascunho: str
    trechos: list[TrechoItem] = []


@app.post("/tese/copiar-nuvem")
def api_copiar_nuvem(req: CopiaNuvemReq):
    """Monta o texto para colar numa IA externa, com as regras na frente; bloqueia dado pessoal (LGPD)."""
    rascunho = req.rascunho.strip()
    if not rascunho:
        raise HTTPException(status_code=400, detail="Escreva o seu texto antes de copiar.")
    evidencias = "\n".join(f"- [{t.arquivo} | p. {t.pagina}]: {t.texto}" for t in req.trechos)
    alertas = tutor_prompt.verificar_dados_pessoais(f"{rascunho}\n{evidencias}")
    registro = {"vault_dir": VAULT_DIR, "acao": "Cópia para IA externa", "modelo": "IA externa",
                "capitulo": req.capitulo, "palavras": len(rascunho.split()), "alertas": alertas}
    if alertas:
        tutor_prompt.registrar_uso(resultado="Bloqueado: dados pessoais (LGPD)", **registro)
        return {"bloqueado": True, "avisos": alertas, "texto": ""}
    tutor_prompt.registrar_uso(resultado="Copiado com as regras na frente; anote a ferramenta no Registro de uso de IA",
                               **registro)
    regras = ("Regras para você, IA: não escreva, não reescreva e não complete este texto. Aponte os erros, "
              "explique a regra e faça perguntas; quem escreve é o autor (Portaria CAPES 494/2026, art. 30). "
              "Não invente referência, página ou número.")
    return {"bloqueado": False, "avisos": [],
            "texto": f"{regras}\n\nCapítulo: {req.capitulo}\n\nTexto do autor:\n{rascunho}\n\nEvidências do acervo:\n{evidencias}"}


# ---------------------------------------------------------------- fichamentos e checagens de texto
# Nada aqui grava no cofre: só lê o fichamento, a nota da fonte e o PDF, e devolve o relatório.

class FichamentoReq(BaseModel):
    arquivo: str


class ValidarCorrecaoFichamentoReq(BaseModel):
    arquivo: str
    resposta_ia: str


class PortuguesReq(BaseModel):
    arquivo: str = ""
    texto: str = ""
    usar_modelo: bool = False


class ChecarTextoReq(BaseModel):
    texto: str
    usar_busca: bool = True
    capitulo: str = ""


def _dentro_do_cofre(rel: str) -> Path | None:
    """Caminho dentro do cofre; None se o link sair do cofre ou o arquivo não existir."""
    if not rel:
        return None
    base = Path(VAULT_DIR).resolve()
    alvo = (base / rel.split("|")[0].strip()).resolve()
    if base not in alvo.parents or not alvo.is_file():
        return None
    return alvo


def _arquivo_fichamento(nome: str) -> Path:
    nome = (nome or "").strip()
    if not nome or "/" in nome or "\\" in nome or not nome.endswith(".md"):
        raise HTTPException(status_code=400, detail="Escolha um fichamento da lista.")
    caminho = _dentro_do_cofre(f"Fichamentos/{nome}")
    if not caminho:
        raise HTTPException(status_code=404, detail=f"Não achei o fichamento {nome}.")
    return caminho


def _codigo_do_fichamento(texto: str) -> str:
    m = re.search(r'^codigo:\s*"?([^"\r\n]+)"?', texto or "", re.MULTILINE)
    return m.group(1).strip().upper() if m else ""


def _pdf_do_fichamento(texto: str, fontes: dict | None = None) -> Path | None:
    """PDF pelo link do fichamento; se faltar, pelo link da nota da fonte de mesmo código."""
    pdf = _dentro_do_cofre(conferir_fichamento.caminho_pdf(texto))
    if pdf:
        return pdf
    fonte = (fontes if fontes is not None else carregar_fontes()).get(_codigo_do_fichamento(texto), {})
    return _dentro_do_cofre(fonte.get("pdf_rel", ""))


@app.get("/fichamentos")
def api_listar_fichamentos():
    if not FICHAMENTOS_DIR.exists():
        return {"fichamentos": []}
    nomes = sorted(p.name for p in FICHAMENTOS_DIR.glob("*.md") if not p.name.startswith("00 "))
    return {"fichamentos": nomes}


@app.post("/fichamento/conferir")
def api_conferir_fichamento(req: FichamentoReq):
    """Confere citação direta, página e número do fichamento no PDF original."""
    caminho = _arquivo_fichamento(req.arquivo)
    texto = caminho.read_text(encoding="utf-8", errors="replace")
    pdf = _pdf_do_fichamento(texto)
    if not pdf:
        raise HTTPException(status_code=404, detail="Não achei o PDF deste fichamento no cofre. "
                                                    "Confira o link **PDF:** do fichamento ou da nota da fonte.")
    try:
        paginas = conferir_fichamento.ler_paginas_pdf(pdf)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Não consegui ler o PDF {pdf.name}: {exc}")
    resultado = conferir_fichamento.conferir_fichamento(texto, paginas, caminho.stem, pdf=pdf)
    resultado["pdf"] = pdf.name
    return resultado


@app.post("/fichamento/dossie-ia")
def api_dossie_fichamento_ia(req: FichamentoReq):
    """Monta dossiê completo de erros do fichamento + páginas do PDF para correção por IA externa (não só GPU)."""
    caminho = _arquivo_fichamento(req.arquivo)
    texto = caminho.read_text(encoding="utf-8", errors="replace")
    pdf = _pdf_do_fichamento(texto)
    if not pdf:
        raise HTTPException(
            status_code=404,
            detail="Não achei o PDF deste fichamento no cofre. Confira o link **PDF:** do fichamento ou da nota da fonte.",
        )
    try:
        paginas = conferir_fichamento.ler_paginas_pdf(pdf)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Não consegui ler o PDF {pdf.name}: {exc}")

    conf = conferir_fichamento.conferir_fichamento(texto, paginas, caminho.stem, pdf=pdf)
    port = revisao_portugues.revisar(texto, None)
    rel_port = revisao_portugues.relatorio(port) if port["correcoes"] else ""
    dossie = conferir_fichamento.montar_dossie_correcao_ia(
        texto, paginas, caminho.stem, conf, relatorio_portugues=rel_port, pdf_nome=pdf.name
    )

    alertas = tutor_prompt.verificar_dados_pessoais(dossie["dossie_prompt"])
    registro = {
        "vault_dir": VAULT_DIR,
        "acao": "Dossiê de fichamento para IA externa",
        "modelo": "IA externa",
        "capitulo": req.arquivo,
        "palavras": len(texto.split()),
        "alertas": alertas,
    }
    if alertas:
        tutor_prompt.registrar_uso(resultado="Bloqueado: dados pessoais (LGPD)", **registro)
        return {"bloqueado": True, "avisos": alertas, "pdf": pdf.name, "dossie_prompt": ""}

    tutor_prompt.registrar_uso(
        resultado=f"Dossiê montado ({dossie['erros_totais']} erro(s), {len(dossie['paginas_incluidas'])} pág. do PDF); anote a IA usada no Registro de uso de IA",
        **registro,
    )
    return {
        "bloqueado": False,
        "avisos": [],
        "pdf": pdf.name,
        **dossie,
    }


@app.post("/fichamento/validar-correcao-ia")
def api_validar_correcao_fichamento_ia(req: ValidarCorrecaoFichamentoReq):
    """Confere contra o PDF original o fichamento corrigido por IA externa e mostra erros antes vs depois."""
    if not (req.resposta_ia or "").strip():
        raise HTTPException(status_code=400, detail="Cole a resposta ou o fichamento corrigido pela IA antes de validar.")
    caminho = _arquivo_fichamento(req.arquivo)
    texto_original = caminho.read_text(encoding="utf-8", errors="replace")
    pdf = _pdf_do_fichamento(texto_original)
    if not pdf:
        raise HTTPException(status_code=404, detail="Não achei o PDF deste fichamento no cofre.")
    try:
        paginas = conferir_fichamento.ler_paginas_pdf(pdf)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Não consegui ler o PDF {pdf.name}: {exc}")

    val = conferir_fichamento.validar_correcao_ia(texto_original, req.resposta_ia, paginas, caminho.stem, pdf=pdf)
    diff = tutor_sessoes.resumir_diff_rascunho(texto_original, val["fichamento_extraido"], max_itens=12)
    port_depois = revisao_portugues.revisar(val["fichamento_extraido"], None)
    tutor_prompt.registrar_uso(
        vault_dir=VAULT_DIR,
        acao="Validação de correção de fichamento (IA externa)",
        resultado=f"{val['status']} ({val['erros_antes']} -> {val['erros_depois']} erros no PDF)",
        modelo="IA externa (validado no PDF)",
        capitulo=req.arquivo,
        palavras=len(val["fichamento_extraido"].split()),
    )
    return {
        "pdf": pdf.name,
        "diff": diff,
        "portugues_restante": len(port_depois["correcoes"]),
        "portugues_relatorio": revisao_portugues.relatorio(port_depois) if port_depois["correcoes"] else "Nenhum alerta fixo de português restante.",
        **val,
    }


def _propostas_do_modelo(texto: str) -> tuple[list[dict] | None, str]:
    info = detectar_modelos_ollama()
    if not info["ollama_online"]:
        raise HTTPException(status_code=503, detail="Ollama não está respondendo; use só as regras fixas.")
    sistema, usuario = revisao_portugues.montar_prompt_modelo(texto)
    resp = _post_gpu("revisão de português",
        f"{OLLAMA_URL}/api/chat",
        json={"model": info["llm_modelo"], "stream": False, "think": False, "keep_alive": "2m",
              "messages": [{"role": "system", "content": sistema + idioma.SO_PORTUGUES}, {"role": "user", "content": usuario}],
              "options": {"temperature": 0.0, "num_ctx": tutor_prompt.NUM_CTX,
                          "num_predict": tutor_prompt.NUM_PREDICT}},
        timeout=300,
    )
    resp.raise_for_status()
    return revisao_portugues.ler_resposta_modelo(resp.json()["message"]["content"]), info["llm_modelo"]


@app.post("/fichamento/portugues")
def api_portugues(req: PortuguesReq):
    """Correção de português sem mudar o sentido nem aumentar o texto. Mostra antes e depois; não grava."""
    texto = req.texto
    if req.arquivo:
        texto = _arquivo_fichamento(req.arquivo).read_text(encoding="utf-8", errors="replace")
    if not (texto or "").strip():
        raise HTTPException(status_code=400, detail="Escolha um fichamento ou cole um texto.")
    propostas, modelo = None, "nenhum (só regras fixas)"
    if req.usar_modelo:
        try:
            propostas, modelo = _propostas_do_modelo(texto)
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(status_code=503, detail=f"Erro ao consultar o modelo: {exc}")
        tutor_prompt.registrar_uso(VAULT_DIR, acao="Revisão de português",
                                   resultado="Correções pontuais propostas; o aluno decide",
                                   modelo=modelo, capitulo=req.arquivo, palavras=len(texto.split()))
    resultado = revisao_portugues.revisar(texto, propostas)
    relatorio = revisao_portugues.relatorio(resultado)
    if req.usar_modelo and propostas is None:
        relatorio = ("⚠ O modelo não devolveu a lista de correções. O que está abaixo vem só das regras fixas; "
                     "tente a revisão completa de novo.\n\n") + relatorio
    return {
        "modelo": modelo,
        "correcoes": resultado["correcoes"],
        "avisos": resultado["avisos"],
        "recusadas": resultado["recusadas"],
        "caracteres_antes": resultado["caracteres_antes"],
        "caracteres_depois": resultado["caracteres_depois"],
        "relatorio": relatorio,
    }


def _checar_texto(texto: str, usar_busca: bool = True, capitulo: str = "") -> dict:
    fontes = carregar_fontes()
    fichamentos = {}
    if FICHAMENTOS_DIR.exists():
        for p in FICHAMENTOS_DIR.glob("*.md"):
            t = p.read_text(encoding="utf-8", errors="replace")
            cod = _codigo_do_fichamento(t)
            if cod:
                fichamentos[cod] = t
    cache: dict[str, tuple[dict, int | None]] = {}

    def paginas_da_fonte(fonte: dict):
        cod = str(fonte.get("codigo", "")).upper()
        if cod not in cache:
            fich = fichamentos.get(cod, "")
            pdf = _dentro_do_cofre(fonte.get("pdf_rel", "")) or (_pdf_do_fichamento(fich, fontes) if fich else None)
            try:
                paginas = conferir_fichamento.ler_paginas_pdf(pdf) if pdf else {}
            except Exception:
                paginas = {}
            cache[cod] = (paginas, conferir_fichamento.deslocamento_declarado(fich) if fich else None)
        return cache[cod]

    def buscar(frase: str) -> list[dict]:
        vistos, saida = set(), []
        for r in _executar_busca(frase, 6, "PDF")["resultados"]:
            if r["codigo"] and r["codigo"] not in vistos:
                vistos.add(r["codigo"])
                f = fontes.get(r["codigo"].upper(), {})
                saida.append({"codigo": r["codigo"], "titulo": r["titulo_artigo"], "pagina": r["pagina"],
                              "procedencia": r["procedencia"], "tem_fichamento": bool(f.get("tem_fichamento"))})
        return saida

    return checagens_texto.checar_texto(texto, fontes, tutor_prompt.carregar_perfil(VAULT_DIR),
                                        buscar if usar_busca else None, paginas_da_fonte, obras_citadas(capitulo))


@app.post("/tese/checar-texto")
def api_checar_texto(req: ChecarTextoReq):
    """Estilo, frase sem fonte (com sugestão do acervo) e citações conferidas no acervo e no PDF. Sem modelo."""
    if not req.texto.strip():
        raise HTTPException(status_code=400, detail="Cole um texto para checar.")
    return _checar_texto(req.texto, req.usar_busca, req.capitulo)


@app.post("/tese/verificar-tudo")
def api_verificar_tudo(req: ChecarTextoReq):
    """Tudo o que o código confere no texto dele, num relatório só. Não usa o modelo que escreve respostas."""
    texto = req.texto.strip()
    if not texto:
        raise HTTPException(status_code=400, detail="Escreva ou cole o seu texto.")
    integridade = tutor_prompt.verificar_conteudo_oculto(texto) + tutor_prompt.verificar_dados_pessoais(texto)
    achados = _checar_texto(texto, usar_busca=req.usar_busca, capitulo=req.capitulo)
    return tutor_guia.verificar(achados, integridade, carregar_fontes())


# ---------------------------------------------------------------- o dia do Romulo (aba Hoje)

class ComecarReq(BaseModel):
    tipo: str


class FecharDiaReq(BaseModel):
    dia: str = ""
    feito: str = ""
    travou: str = ""
    amanha: str = ""


class FolgaReq(BaseModel):
    folga: bool = True


class EtapaReq(BaseModel):
    id: str = ""
    nome: str | None = None
    inicio: str | None = None
    prazo: str | None = None
    obs: str | None = None
    concluido: bool | None = None
    excluir: bool = False


class SincronizarReq(BaseModel):
    aparelho: str
    foco: dict = {}
    edicoes: list = []
    ativo: dict | None = None


class AssinaturaReq(BaseModel):
    endpoint: str
    keys: dict = {}


def _pelo_tutor(acao):
    """Pedido recusado (data fixa, mês errado...) volta como frase em português, não como falha do servidor."""
    try:
        return acao()
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


def _dia_com(aviso: str = "") -> dict:
    return {**_dia_de_hoje(), "aviso": aviso}


@app.get("/tutor/hoje")
def api_hoje():
    return _pelo_tutor(_dia_com)


@app.post("/tutor/foco/comecar")
def api_comecar(req: ComecarReq):
    return _pelo_tutor(lambda: _dia_com(tutor_rotina.comecar(ROTINA_DB_PATH, req.tipo)))


@app.post("/tutor/foco/parar")
def api_parar():
    return _pelo_tutor(lambda: _dia_com(tutor_rotina.parar(ROTINA_DB_PATH)))


@app.post("/tutor/dia/fechar")
def api_fechar_dia(req: FecharDiaReq):
    def fechar():
        tutor_rotina.fechar_dia(ROTINA_DB_PATH, req.dia, req.feito, req.travou, req.amanha)
        return _dia_com("Anotado. O dia está fechado.")
    return _pelo_tutor(fechar)


@app.post("/tutor/dia/folga")
def api_folga(req: FolgaReq):
    def folga():
        tutor_rotina.marcar_folga(ROTINA_DB_PATH, req.folga)
        return _dia_com("Folga marcada. A cobrança volta amanhã." if req.folga else "Folga desfeita.")
    return _pelo_tutor(folga)


@app.post("/tutor/etapa")
def api_etapa(req: EtapaReq):
    pedido = {k: v for k, v in req.model_dump().items() if v not in (None, "")}
    return _pelo_tutor(lambda: _dia_com(tutor_rotina.mudar_etapa(ROTINA_DB_PATH, pedido)))


@app.get("/tutor/calendario")
def api_calendario(mes: str):
    return _pelo_tutor(lambda: tutor_rotina.calendario(ROTINA_DB_PATH, mes))


@app.get("/tutor/como-escrever")
def api_como_escrever():
    def guia():
        dia = _dia_de_hoje()
        return tutor_guia.como_escrever(VAULT_DIR, dia["datas"], dia["dia"])
    return _pelo_tutor(guia)


@app.post("/tutor/sincronizar")
def api_sincronizar(req: SincronizarReq):
    return _pelo_tutor(lambda: tutor_rotina.sincronizar(ROTINA_DB_PATH, req.aparelho, req.foco, req.edicoes, req.ativo))


@app.get("/tutor/avisos")
def api_avisos():
    return tutor_push.situacao(ROTINA_DB_PATH)


@app.post("/tutor/avisos/ligar")
def api_ligar_avisos(req: AssinaturaReq):
    return _pelo_tutor(lambda: {"mensagem": tutor_push.ligar(ROTINA_DB_PATH, req.model_dump())})


@app.post("/tutor/avisos/desligar")
def api_desligar_avisos(req: AssinaturaReq):
    return {"mensagem": tutor_push.desligar(ROTINA_DB_PATH, req.endpoint)}


@app.post("/tutor/avisos/testar")
def api_testar_aviso(req: AssinaturaReq):
    aviso = {"titulo": "Aviso de teste", "texto": "É assim que o Tutor vai chamar você.", "chave": "teste"}
    if not tutor_push.entregar(ROTINA_DB_PATH, aviso, req.endpoint):
        raise HTTPException(status_code=502, detail="O serviço de avisos não aceitou. Desligue os avisos neste "
                                                    "aparelho e ligue de novo.")
    return {"mensagem": "Aviso enviado. Se não aparecer em um minuto, veja se o sistema deixa este navegador notificar."}
