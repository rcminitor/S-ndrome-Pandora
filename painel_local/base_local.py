"""Integração da base vetorial local (bge-m3 + gpt-oss-pandora:20b) no painel."""
from __future__ import annotations

import importlib.util
import json
import re
import sys
import threading
from pathlib import Path

import requests
from flask import Blueprint, current_app, jsonify, request

bp = Blueprint("base_local", __name__)

ESTUDO_LOCAL_DIR = Path(__file__).resolve().parent.parent / "painel_ia"
sys.path.insert(0, str(ESTUDO_LOCAL_DIR))
import idioma  # noqa: E402
from porteiro_gpu import GRANDE, RERANKER, GpuOcupada, reservar  # noqa: E402
_LOCK = threading.Lock()
_ESTADO = {
    "rodando": False,
    "ultima_mensagem": "Pronto.",
    "ultimo_resumo": None,
}
_MODS_CACHE = None
_RERANKER_LOCK = threading.Lock()
_RERANKER = None


def _carregar_estudo_local():
    global _MODS_CACHE
    if _MODS_CACHE is not None:
        return _MODS_CACHE
    if not ESTUDO_LOCAL_DIR.exists():
        raise RuntimeError(f"Projeto pandora-estudo-local não encontrado em {ESTUDO_LOCAL_DIR}")

    def _load(nome: str, arquivo: str):
        spec = importlib.util.spec_from_file_location(f"pandora_local_{nome}", ESTUDO_LOCAL_DIR / arquivo)
        mod = importlib.util.module_from_spec(spec)
        assert spec and spec.loader
        spec.loader.exec_module(mod)
        return mod

    if str(ESTUDO_LOCAL_DIR) not in sys.path:
        sys.path.insert(0, str(ESTUDO_LOCAL_DIR))

    cfg = _load("config", "config.py")
    idx = _load("indexar", "indexar.py")
    api_mod = _load("api", "api.py")
    _MODS_CACHE = (cfg, idx, api_mod)
    return _MODS_CACHE


def _nome_seguro(texto: str) -> str:
    limpo = re.sub(r'[\\/:*?"<>|#^\[\]]+', "_", texto or "material")
    limpo = re.sub(r"\s+", " ", limpo).strip(" .")
    return (limpo[:60] or "material").strip()


def _transcrever_audio_gpu(caminho_audio: Path) -> str:
    """Transcreve áudio .m4a do NotebookLM usando faster-whisper na GPU."""
    import gc
    import ctranslate2
    from faster_whisper import WhisperModel

    usa_cuda = ctranslate2.get_cuda_device_count() > 0
    modelo = WhisperModel(
        "medium",
        device="cuda" if usa_cuda else "cpu",
        compute_type="float16" if usa_cuda else "int8",
    )
    try:
        segmentos, info = modelo.transcribe(str(caminho_audio), vad_filter=True)
        linhas = [seg.text.strip() for seg in segmentos if seg.text and seg.text.strip()]
        idioma = getattr(info, "language", "") or "desconhecido"
        return f"*(Idioma detectado: {idioma})*\n\n" + "\n\n".join(linhas)
    finally:
        del modelo
        gc.collect()


def sincronizar_notebooklm_para_base(biblioteca_dir: Path | None = None) -> int:
    """Copia relatórios .md baixados do NotebookLM para notebooklm_md/ sem duplicar."""
    cfg, _, _ = _carregar_estudo_local()
    nb_dir: Path = cfg.NOTEBOOKLM_DIR
    nb_dir.mkdir(parents=True, exist_ok=True)
    if not biblioteca_dir:
        return 0
    materiais_dir = Path(biblioteca_dir) / "NotebookLM" / "Materiais"
    if not materiais_dir.exists():
        return 0

    copiados = 0
    for reg_path in materiais_dir.glob("*/registro.json"):
        try:
            reg = json.loads(reg_path.read_text(encoding="utf-8"))
        except Exception:
            continue
        tipo = reg.get("tipo")
        if tipo not in {"report", "audio"}:
            continue
        titulo = reg.get("titulo") or "Material NotebookLM"
        chave = (reg.get("id") or reg_path.parent.name)[:8]
        cabecalho = (
            f"# {titulo}\n\n"
            f"- **Origem:** NotebookLM ({reg.get('conta', '')} · {tipo})\n"
            f"- **Caderno:** {reg.get('caderno', '')}\n"
            f"- **Data:** {reg.get('data', '')}\n"
            f"- **Artigos vinculados:** {', '.join(reg.get('artigos') or []) or 'nenhum'}\n\n---\n\n"
        )
        if tipo == "report":
            arq_md = reg_path.parent / reg.get("arquivo", "material.md")
            if not arq_md.is_file():
                continue
            destino = nb_dir / f"{_nome_seguro(titulo)}__{chave}.md"
            conteudo = cabecalho + arq_md.read_text(encoding="utf-8", errors="replace")
            if not destino.exists() or destino.read_text(encoding="utf-8", errors="replace") != conteudo:
                destino.write_text(conteudo, encoding="utf-8")
                copiados += 1
        elif tipo == "audio":
            arq_audio = reg_path.parent / reg.get("arquivo", "material.m4a")
            if not arq_audio.is_file():
                continue
            destino = nb_dir / f"{_nome_seguro(titulo)}__{chave}_audio.md"
            if destino.exists() and destino.stat().st_size > 0:
                continue
            try:
                _ESTADO["ultima_mensagem"] = f"Transcrevendo áudio na GPU: {titulo}…"
                texto_transcrito = _transcrever_audio_gpu(arq_audio)
                destino.write_text(cabecalho + texto_transcrito + "\n", encoding="utf-8")
                copiados += 1
            except Exception as exc:
                _ESTADO["ultima_mensagem"] = f"Erro ao transcrever {titulo}: {exc}"
    return copiados


def _usar_reranker_padrao() -> bool:
    arq = ESTUDO_LOCAL_DIR / "reranker_padrao.txt"
    if arq.exists():
        return arq.read_text(encoding="utf-8").strip() not in {"0", "false", "nao", "não"}
    return True


def _rerank_trechos(pergunta: str, trechos: list[dict], top_k: int) -> tuple[list[dict], bool]:
    global _RERANKER
    if not trechos:
        return [], False
    try:
        # espera curta: com tarefa grande na GPU, a busca segue sem rerank em vez de travar
        with _RERANKER_LOCK, reservar("reranker (carga)", RERANKER, espera_s=5):
            if _RERANKER is None:
                import torch
                from sentence_transformers import CrossEncoder

                cuda_ok = torch.cuda.is_available()
                kwargs = {"dtype": torch.float16} if cuda_ok else {}
                _RERANKER = CrossEncoder(
                    "BAAI/bge-reranker-v2-m3",
                    device="cuda" if cuda_ok else "cpu",
                    model_kwargs=kwargs,
                )
        pares = [(pergunta, t["texto"]) for t in trechos]
        with reservar("reranker", RERANKER, espera_s=5):
            scores = _RERANKER.predict(pares)
        ranqueados = []
        for t, s in zip(trechos, scores):
            item = dict(t)
            item["rerank_score"] = round(float(s), 4)
            ranqueados.append(item)
        ranqueados.sort(key=lambda x: x["rerank_score"], reverse=True)
        return ranqueados[:top_k], True
    except Exception:
        return trechos[:top_k], False


def _num_ctx_padrao() -> int:
    ctx_cfg = ESTUDO_LOCAL_DIR / "num_ctx_padrao.txt"
    if ctx_cfg.exists():
        try:
            v = int(ctx_cfg.read_text(encoding="utf-8").strip())
            return max(2048, min(16384, v))
        except Exception:
            pass
    return 8192


def _modelo_preferido(info: dict) -> str:
    modelo_cfg = ESTUDO_LOCAL_DIR / "modelo_padrao.txt"
    if modelo_cfg.exists():
        escolhido = modelo_cfg.read_text(encoding="utf-8").strip()
        if escolhido:
            return escolhido
    return info.get("llm_modelo") or "qwen3:14b"


def disparar_sync_background(biblioteca_dir: Path | None = None) -> bool:
    if _ESTADO["rodando"]:
        return False

    def _worker():
        with _LOCK:
            _ESTADO["rodando"] = True
            _ESTADO["ultima_mensagem"] = "Sincronizando NotebookLM e indexando com bge-m3…"
            try:
                novos_nb = sincronizar_notebooklm_para_base(biblioteca_dir)
                _, idx, _ = _carregar_estudo_local()
                resumo = idx.indexar_tudo(callback=lambda m: _ESTADO.__setitem__("ultima_mensagem", m))
                resumo["notebooklm_sincronizados"] = novos_nb
                _ESTADO["ultimo_resumo"] = resumo
                _ESTADO["ultima_mensagem"] = (
                    f"Concluído: {resumo.get('novos', 0)} novo(s), "
                    f"{resumo.get('atualizados', 0)} atualizado(s), "
                    f"{novos_nb} de NotebookLM."
                )
            except Exception as exc:
                _ESTADO["ultima_mensagem"] = f"Erro na indexação: {exc}"
            finally:
                _ESTADO["rodando"] = False

    threading.Thread(target=_worker, daemon=True).start()
    return True


@bp.get("/api/base_local/status")
def api_status():
    try:
        cfg, _, api_mod = _carregar_estudo_local()
        info = api_mod.detectar_modelos_ollama()
        info["llm_modelo"] = _modelo_preferido(info)
        stats = api_mod.stats_banco()
        nb_count = len(list(cfg.NOTEBOOKLM_DIR.rglob("*.md"))) if cfg.NOTEBOOKLM_DIR.exists() else 0
        prompt_txt = cfg.PROMPT_SISTEMA_PATH.read_text(encoding="utf-8") if cfg.PROMPT_SISTEMA_PATH.exists() else ""
        return jsonify({
            "ativo": True,
            "ollama": info,
            "banco": stats,
            "notebooklm_md_qtd": nb_count,
            "notebooklm_dir": str(cfg.NOTEBOOKLM_DIR),
            "db_path": str(cfg.DB_PATH),
            "indexacao": dict(_ESTADO),
            "num_ctx": _num_ctx_padrao(),
            "usar_reranker": _usar_reranker_padrao(),
            "prompt_sistema": prompt_txt,
        })
    except Exception as exc:
        return jsonify({"ativo": False, "erro": str(exc)}), 500


@bp.post("/api/base_local/indexar")
def api_indexar():
    bib = current_app.config.get("BIBLIOTECA_DIR")
    iniciou = disparar_sync_background(Path(bib) if bib else None)
    return jsonify({"iniciou": iniciou, "indexacao": dict(_ESTADO)})


@bp.post("/api/base_local/abrir_pasta")
def api_abrir_pasta():
    import os
    os.environ.setdefault("NO_PROXY", "127.0.0.1,localhost")
    os.environ.setdefault("no_proxy", "127.0.0.1,localhost")
    cfg, _, _ = _carregar_estudo_local()
    cfg.NOTEBOOKLM_DIR.mkdir(parents=True, exist_ok=True)
    os.startfile(str(cfg.NOTEBOOKLM_DIR))
    return jsonify({"ok": True, "pasta": str(cfg.NOTEBOOKLM_DIR)})


@bp.post("/api/base_local/prompt")
def api_salvar_prompt():
    dados = request.get_json(silent=True) or {}
    cfg, _, _ = _carregar_estudo_local()
    if "prompt_sistema" in dados:
        cfg.PROMPT_SISTEMA_PATH.write_text(str(dados["prompt_sistema"]).strip() + "\n", encoding="utf-8")
    if dados.get("modelo"):
        (ESTUDO_LOCAL_DIR / "modelo_padrao.txt").write_text(str(dados["modelo"]).strip(), encoding="utf-8")
    if dados.get("num_ctx"):
        ctx_val = max(2048, min(16384, int(dados["num_ctx"])))
        (ESTUDO_LOCAL_DIR / "num_ctx_padrao.txt").write_text(str(ctx_val), encoding="utf-8")
    if "usar_reranker" in dados:
        (ESTUDO_LOCAL_DIR / "reranker_padrao.txt").write_text("1" if dados["usar_reranker"] else "0", encoding="utf-8")
    return jsonify({"ok": True})


@bp.post("/api/base_local/consultar")
def api_consultar():
    dados = request.get_json(silent=True) or {}
    pergunta = str(dados.get("pergunta") or "").strip()
    if not pergunta:
        return jsonify({"erro": "Informe uma pergunta."}), 400
    categoria = dados.get("categoria") or "Todos"
    top_k = max(1, min(15, int(dados.get("top_k") or 8)))
    num_ctx = max(2048, min(16384, int(dados.get("num_ctx") or _num_ctx_padrao())))

    cfg, _, api_mod = _carregar_estudo_local()
    info = api_mod.detectar_modelos_ollama()
    if not info.get("ollama_online"):
        return jsonify({"erro": "Ollama não está respondendo em http://127.0.0.1:11434."}), 503

    modelo = str(dados.get("modelo") or _modelo_preferido(info)).strip()
    usar_reranker = bool(dados["usar_reranker"]) if "usar_reranker" in dados else _usar_reranker_padrao()
    busca_k = max(20, top_k * 3) if usar_reranker else top_k
    busca = api_mod._executar_busca(pergunta, busca_k, categoria)
    trechos = busca.get("resultados", [])
    reranked = False
    if usar_reranker and trechos:
        trechos, reranked = _rerank_trechos(pergunta, trechos, top_k)
    if not trechos:
        return jsonify({
            "modelo": modelo,
            "resposta": "Não consta na base indexada para o filtro selecionado.",
            "trechos": [],
        })

    contexto = "\n\n---\n\n".join(
        f"[{t['arquivo']} | {t['categoria']} | p. {t['pagina']}]\n{t['texto']}"
        for t in trechos
    )
    if cfg.PROMPT_SISTEMA_PATH.exists():
        prompt_sistema = cfg.PROMPT_SISTEMA_PATH.read_text(encoding="utf-8").strip()
    else:
        prompt_sistema = (
            "Você é um assistente acadêmico local para a tese sobre Síndrome de Pandora em felinos. "
            "Use EXCLUSIVAMENTE os trechos recuperados abaixo. Se não constar, diga 'Não consta na base indexada.'"
        )

    try:
        with reservar("consulta do painel local", GRANDE):
          resp = requests.post(
            f"{cfg.OLLAMA_URL}/api/chat",
            json={
                "model": modelo,
                "stream": False,
                "think": False,
                "keep_alive": "2m",
                "messages": [
                    {"role": "system", "content": prompt_sistema + idioma.SO_PORTUGUES},
                    {
                        "role": "user",
                        "content": f"Pergunta: {pergunta}\n\nTrechos recuperados da base:\n{contexto}",
                    },
                ],
                "options": {"temperature": 0.1, "num_ctx": num_ctx},
            },
            timeout=180,
        )
        resp.raise_for_status()
    except GpuOcupada as exc:
        return jsonify({"erro": str(exc)}), 503
    except requests.RequestException as exc:
        detalhe = getattr(getattr(exc, "response", None), "text", "") or str(exc)
        return jsonify({"erro": f"Ollama falhou com o modelo {modelo}: {detalhe[:300]}"}), 502
    return jsonify({
        "modelo": modelo,
        "reranked": reranked,
        "resposta": idioma.limpar(contexto, resp.json()["message"]["content"]),
        "trechos": [
            {
                "arquivo": t["arquivo"],
                "categoria": t["categoria"],
                "pagina": t["pagina"],
                "score": round(float(t["score"]), 3),
                "texto": t["texto"],
            }
            for t in trechos
        ],
    })
