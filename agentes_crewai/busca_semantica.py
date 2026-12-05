"""
Busca por significado no cofre (RAG) com o BGE-M3
=================================================

O BGE-M3 não escreve: ele transforma cada trecho do cofre num vetor de números,
e trechos com o mesmo sentido ficam com vetores parecidos. Assim, uma pergunta
encontra os trechos certos mesmo quando usa outras palavras (ou outra língua).
Quem escreve a resposta continua sendo o modelo de chat dos agentes (ia.py).

O que entra no índice (configurável em RAG_PASTAS):
  Fichamentos\\   suas fichas de leitura (por seção)
  Fontes\\        a nota de cada fonte (metadados, referência ABNT)
  PDF\\           o texto dos artigos, página por página (página do PDF)
Fica de fora o que foi escrito com IA (Notas\\Tese, Leitura\\), porque não é fonte.

Onde roda: no Ollama do seu PC (http://localhost:11434), na RTX. Nada sai do PC.
  Uma vez:  ollama pull bge-m3

Onde fica o índice: %LOCALAPPDATA%\\Pandora\\rag (fora do cofre e fora do site).
Só arquivos novos ou alterados são vetorizados de novo.

Configuração (no .env desta pasta, todas opcionais):
  OLLAMA_URL=http://localhost:11434
  EMBED_MODELO=bge-m3
  RAG_PASTAS=Fichamentos,Fontes,PDF
  RAG_TRECHO_CHARS=1200
  RAG_DIR=            (pasta do índice)
"""
from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path

from dotenv import dotenv_values

import contexto_cofre

AQUI = Path(__file__).resolve().parent
_env = dotenv_values(AQUI / ".env")


def _cfg(nome: str, padrao: str) -> str:
    return os.environ.get(nome) or _env.get(nome) or padrao


def ollama_url() -> str:
    return _cfg("OLLAMA_URL", "http://localhost:11434").rstrip("/")


def modelo() -> str:
    return _cfg("EMBED_MODELO", "bge-m3")


def pasta_indice() -> Path:
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / ".local" / "share")
    return Path(_cfg("RAG_DIR", str(Path(base) / "Pandora" / "rag")))


def _pastas() -> list[str]:
    return [p.strip() for p in _cfg("RAG_PASTAS", "Fichamentos,Fontes,PDF").split(",") if p.strip()]


def _tam() -> int:
    return int(_cfg("RAG_TRECHO_CHARS", "1200"))


# ------------------------------------------------------------------ Ollama
_DISPONIVEL: dict = {"quando": 0.0, "ok": False}


def disponivel(forcar: bool = False) -> bool:
    """O Ollama está ligado e o BGE-M3 está baixado? (resposta guardada por 60 s)"""
    if not forcar and time.time() - _DISPONIVEL["quando"] < 60:
        return _DISPONIVEL["ok"]
    ok = False
    try:
        import requests
        r = requests.get(f"{ollama_url()}/api/tags", timeout=2)
        nomes = [m.get("name", "") for m in r.json().get("models", [])]
        ok = any(n.split(":")[0] == modelo().split(":")[0] for n in nomes)
    except Exception:
        ok = False
    _DISPONIVEL.update(quando=time.time(), ok=ok)
    return ok


def _embed(textos: list[str]) -> list[list[float]]:
    """Vetores do BGE-M3 (modo dense) pelo Ollama."""
    import requests
    saida: list[list[float]] = []
    for i in range(0, len(textos), 16):
        r = requests.post(f"{ollama_url()}/api/embed",
                          json={"model": modelo(), "input": textos[i:i + 16]}, timeout=300)
        r.raise_for_status()
        saida.extend(r.json()["embeddings"])
    return saida


def _normalizar(vetores):
    import numpy as np
    m = np.asarray(vetores, dtype=np.float32)
    if m.ndim == 1:
        m = m.reshape(1, -1)
    n = np.linalg.norm(m, axis=1, keepdims=True)
    n[n == 0] = 1
    return m / n


# ------------------------------------------------------------------ trechos
def _cortar(texto: str, tam: int) -> list[str]:
    """Divide por parágrafos sem passar de `tam` caracteres."""
    partes, atual = [], ""
    for par in re.split(r"\n\s*\n", texto):
        par = par.strip()
        if not par:
            continue
        while len(par) > tam:                      # parágrafo gigante: corta na marra
            if atual:
                partes.append(atual)
                atual = ""
            partes.append(par[:tam])
            par = par[tam:]
        if len(atual) + len(par) + 2 > tam and atual:
            partes.append(atual)
            atual = par
        else:
            atual = f"{atual}\n\n{par}" if atual else par
    if atual:
        partes.append(atual)
    return partes


def _codigo_md(arq: Path, texto: str) -> str:
    fm = re.match(r"^---\n(.*?)\n---\n", texto, re.S)
    if fm:
        m = re.search(r'^codigo:\s*"?(.*?)"?\s*$', fm.group(1), re.M)
        if m and m.group(1):
            return m.group(1)
    if " — Fichamento — " in arq.stem:
        return arq.stem.split(" ", 1)[0]
    return ""


def _trechos_md(arq: Path, rel: str, tipo: str) -> list[dict]:
    texto = arq.read_text(encoding="utf-8", errors="replace")
    codigo = _codigo_md(arq, texto)
    corpo = re.sub(r"^---\n.*?\n---\n", "", texto, count=1, flags=re.S)
    saida = []
    for bloco in re.split(r"\n(?=#{1,3} )", corpo):
        bloco = bloco.strip()
        if not bloco:
            continue
        secao = bloco.split("\n", 1)[0].lstrip("# ").strip() if bloco.startswith("#") else ""
        for t in _cortar(bloco, _tam()):
            saida.append({"arquivo": rel, "tipo": tipo, "codigo": codigo, "secao": secao,
                          "pagina": None, "texto": t})
    return saida


def _trechos_pdf(arq: Path, rel: str, codigos_pdf: dict) -> list[dict]:
    import pymupdf
    saida = []
    codigo = codigos_pdf.get(arq.name.lower(), "")
    with pymupdf.open(arq) as doc:
        for i, pagina in enumerate(doc):
            texto = re.sub(r"[ \t]+", " ", pagina.get_text("text") or "")
            texto = re.sub(r"(?<!\n)\n(?!\n)", " ", texto)     # junta linhas quebradas
            for t in _cortar(texto, _tam()):
                if len(t) >= 80:                               # ignora rodapés e cabeçalhos soltos
                    saida.append({"arquivo": rel, "tipo": "pdf", "codigo": codigo, "secao": "",
                                  "pagina": i + 1, "texto": t})
    return saida


def _codigos_dos_pdfs(raiz: Path) -> dict:
    """nome do PDF → código da fonte, tirado dos links nas notas de Fontes\\."""
    mapa = {}
    for f in contexto_cofre.fontes():
        arq = raiz / "Fontes" / f"{f['stem']}.md"
        try:
            t = arq.read_text(encoding="utf-8")
        except OSError:
            continue
        for nome in re.findall(r"([^/\\\[\]|()]+\.pdf)", t, re.I):
            mapa.setdefault(nome.strip().lower(), f["codigo"])
    return mapa


def _arquivos(raiz: Path) -> list[tuple[Path, str, str]]:
    """(arquivo, caminho relativo, tipo) de tudo que entra no índice."""
    saida = []
    for pasta in _pastas():
        base = raiz / pasta
        if not base.is_dir():
            continue
        tipo = {"fichamentos": "fichamento", "fontes": "fonte", "pdf": "pdf"}.get(pasta.lower(), "nota")
        for arq in sorted(base.rglob("*")):
            if not arq.is_file() or arq.name.startswith(("00 ", ".")):
                continue
            ext = arq.suffix.lower()
            if ext == ".md" or (ext == ".pdf" and tipo == "pdf"):
                saida.append((arq, arq.relative_to(raiz).as_posix(), "pdf" if ext == ".pdf" else tipo))
    return saida


# ------------------------------------------------------------------ índice
def _carregar() -> tuple[list[dict], object, dict]:
    import numpy as np
    d = pasta_indice()
    try:
        meta = json.loads((d / "trechos.json").read_text(encoding="utf-8"))
        vet = np.load(d / "vetores.npy")
        if len(meta["trechos"]) == len(vet):
            return meta["trechos"], vet, meta
    except (OSError, ValueError, KeyError):
        pass
    return [], np.zeros((0, 0), dtype=np.float32), {}


def indexar(forcar: bool = False, avisar=print) -> dict:
    """Atualiza o índice. Só vetoriza o que é novo ou mudou. Devolve um resumo."""
    import numpy as np
    raiz = contexto_cofre.raiz()
    if not raiz:
        raise RuntimeError("cofre não encontrado (configure COFRE_DIR no .env)")
    if not disponivel(forcar=True):
        raise RuntimeError(f"Ollama sem o {modelo()} em {ollama_url()}. "
                           f"Ligue o Ollama e rode uma vez: ollama pull {modelo()}")

    antigos, vet_antigos, meta = _carregar()
    if forcar or meta.get("modelo") != modelo() or meta.get("tam") != _tam():
        antigos, vet_antigos, meta = [], None, {}
    marcas_antigas = meta.get("arquivos", {})
    por_arquivo: dict[str, list[int]] = {}
    for i, t in enumerate(antigos):
        por_arquivo.setdefault(t["arquivo"], []).append(i)

    codigos_pdf = _codigos_dos_pdfs(raiz)
    trechos, vetores, marcas = [], [], {}
    novos_trechos: list[dict] = []
    resumo = {"arquivos": 0, "reaproveitados": 0, "novos": 0, "erros": []}
    for arq, rel, tipo in _arquivos(raiz):
        st = arq.stat()
        marca = [st.st_size, int(st.st_mtime)]
        marcas[rel] = marca
        resumo["arquivos"] += 1
        if marcas_antigas.get(rel) == marca and vet_antigos is not None:
            for i in por_arquivo.get(rel, []):
                trechos.append(antigos[i])
                vetores.append(vet_antigos[i])
            resumo["reaproveitados"] += 1
            continue
        try:
            ts = _trechos_pdf(arq, rel, codigos_pdf) if tipo == "pdf" else _trechos_md(arq, rel, tipo)
        except Exception as e:                                   # PDF corrompido, sem permissão...
            resumo["erros"].append(f"{rel}: {type(e).__name__}")
            marcas.pop(rel, None)
            continue
        novos_trechos.extend(ts)
        resumo["novos"] += 1

    if novos_trechos:
        avisar(f"  vetorizando {len(novos_trechos)} trechos de {resumo['novos']} arquivos com o {modelo()}…")
        for t, v in zip(novos_trechos, _normalizar(_embed([_para_vetor(t) for t in novos_trechos]))):
            trechos.append(t)
            vetores.append(v)

    d = pasta_indice()
    d.mkdir(parents=True, exist_ok=True)
    matriz = np.asarray(vetores, dtype=np.float32) if vetores else np.zeros((0, 0), dtype=np.float32)
    np.save(d / "vetores.npy", matriz)
    (d / "trechos.json").write_text(json.dumps(
        {"modelo": modelo(), "tam": _tam(), "cofre": str(raiz), "arquivos": marcas,
         "trechos": trechos, "gerado_em": time.strftime("%Y-%m-%d %H:%M")},
        ensure_ascii=False), encoding="utf-8")
    _CACHE.clear()
    resumo["trechos"] = len(trechos)
    return resumo


def _para_vetor(t: dict) -> str:
    """Texto que vai para o BGE-M3: o trecho com a seção como contexto."""
    return f"{t['secao']}\n{t['texto']}" if t.get("secao") else t["texto"]


_CACHE: dict = {}


def _indice():
    arq = pasta_indice() / "vetores.npy"
    marca = arq.stat().st_mtime if arq.exists() else None
    if "trechos" not in _CACHE or _CACHE.get("marca") != marca:
        trechos, vet, _ = _carregar()
        _CACHE.update(marca=marca, trechos=trechos, vet=vet)
    return _CACHE["trechos"], _CACHE["vet"]


def tem_indice() -> bool:
    trechos, _ = _indice()
    return bool(trechos)


def buscar(pergunta: str, k: int = 8, tipos: tuple[str, ...] | None = None,
           por_arquivo: int = 3) -> list[dict]:
    """Os k trechos mais parecidos com a pergunta (no máximo `por_arquivo` do mesmo arquivo)."""
    trechos, vet = _indice()
    if not trechos:
        return []
    q = _normalizar(_embed([pergunta]))[0]
    notas = vet @ q
    saida, contagem = [], {}
    for i in notas.argsort()[::-1]:
        t = trechos[i]
        if tipos and t["tipo"] not in tipos:
            continue
        if contagem.get(t["arquivo"], 0) >= por_arquivo:
            continue
        contagem[t["arquivo"]] = contagem.get(t["arquivo"], 0) + 1
        saida.append({**t, "nota": round(float(notas[i]), 3)})
        if len(saida) >= k:
            break
    return saida


def fichamentos_semelhantes(texto: str, n: int) -> list[str] | None:
    """Nomes (stem) dos n fichamentos mais ligados ao texto, por significado.
    None quando o BGE-M3 não está disponível — aí quem chamou usa a busca por palavras."""
    try:
        if not texto.strip() or not tem_indice() or not disponivel():
            return None
        achados = buscar(texto[:4000], k=n, tipos=("fichamento",), por_arquivo=1)
    except Exception:
        return None
    return [Path(t["arquivo"]).stem for t in achados]


def onde(t: dict) -> str:
    """Como citar a origem de um trecho: arquivo, página do PDF ou seção."""
    cod = f"#{t['codigo']} · " if t.get("codigo") else ""
    if t.get("pagina"):
        return f"{cod}{t['arquivo']}, pág. {t['pagina']} do PDF"
    return f"{cod}{t['arquivo']}" + (f" › {t['secao']}" if t.get("secao") else "")
