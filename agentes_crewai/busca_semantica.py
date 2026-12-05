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

Onde fica o índice: %LOCALAPPDATA%\\Pandora\\rag\\indice.npz (fora do cofre e fora do site).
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
import sys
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
    """Tamanho do trecho. Valor inválido ou pequeno demais vira o mínimo de 200."""
    try:
        return max(200, int(_cfg("RAG_TRECHO_CHARS", "1200")))
    except ValueError:
        return 1200


class ErroOllama(RuntimeError):
    """O Ollama falhou no meio do trabalho (desligou, sem memória, modelo removido...)."""


# ------------------------------------------------------------------ Ollama
_DISPONIVEL: dict = {"quando": 0.0, "ok": False, "digest": ""}


def disponivel(forcar: bool = False) -> bool:
    """O Ollama está ligado e o BGE-M3 está baixado? (resposta guardada por 60 s)"""
    if not forcar and time.time() - _DISPONIVEL["quando"] < 60:
        return _DISPONIVEL["ok"]
    ok = False
    try:
        import requests
        r = requests.get(f"{ollama_url()}/api/tags", timeout=2)
        nome = modelo() if ":" in modelo() else f"{modelo()}:latest"
        for m in r.json().get("models", []):
            if m.get("name") == nome or m.get("model") == nome:
                ok = True
                _DISPONIVEL["digest"] = m.get("digest", "")
    except Exception:
        ok = False
    _DISPONIVEL.update(quando=time.time(), ok=ok)
    return ok


def digest() -> str:
    """Identidade do modelo baixado: muda quando o `ollama pull` traz outra versão."""
    disponivel()
    return _DISPONIVEL["digest"]


def _embed(textos: list[str]) -> list[list[float]]:
    """Vetores do BGE-M3 (modo dense) pelo Ollama."""
    import requests
    saida: list[list[float]] = []
    try:
        for i in range(0, len(textos), 16):
            r = requests.post(f"{ollama_url()}/api/embed",
                              json={"model": modelo(), "input": textos[i:i + 16]}, timeout=300)
            r.raise_for_status()
            saida.extend(r.json()["embeddings"])
    except (requests.RequestException, ValueError, KeyError) as e:
        raise ErroOllama(f"o Ollama falhou ao vetorizar ({type(e).__name__}: {str(e)[:120]})") from e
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


def _trechos_pdf(arq: Path, rel: str, codigo: str) -> list[dict]:
    import pymupdf
    saida = []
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
    """PDF → código da fonte, tirado dos links nas notas de Fontes\\.
    Chaves: o caminho relativo ao cofre (quando o link traz a pasta) e, como reserva,
    o nome do arquivo — mas só se esse nome não for usado por fontes diferentes."""
    por_caminho, por_nome, nomes_ambiguos = {}, {}, set()
    for f in contexto_cofre.fontes():
        arq = raiz / "Fontes" / f"{f['stem']}.md"
        try:
            t = arq.read_text(encoding="utf-8")
        except OSError:
            continue
        for link in re.findall(r"([^\[\]|()<>\"\n]+?\.pdf)", t, re.I):
            link = link.strip().replace("\\", "/").lstrip("./").lower()
            if "/" in link:
                por_caminho.setdefault(link, f["codigo"])
            nome = link.rsplit("/", 1)[-1]
            if por_nome.get(nome, f["codigo"]) != f["codigo"]:
                nomes_ambiguos.add(nome)
            por_nome.setdefault(nome, f["codigo"])
    for n in nomes_ambiguos:
        por_nome.pop(n, None)
    return {"caminho": por_caminho, "nome": por_nome}


def _codigo_do_pdf(mapa: dict, rel: str) -> str:
    rel = rel.lower()
    return mapa["caminho"].get(rel) or mapa["nome"].get(rel.rsplit("/", 1)[-1], "")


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
# Um arquivo só (indice.npz) com os vetores E os trechos: é gravado num temporário e
# trocado de uma vez (os.replace), então quem busca nunca vê vetores de uma versão
# com trechos de outra.
ARQ_INDICE = "indice.npz"


def _carregar() -> tuple[list[dict], object, dict]:
    import numpy as np
    try:
        with np.load(pasta_indice() / ARQ_INDICE, allow_pickle=False) as z:
            meta = json.loads(bytes(z["meta"]).decode("utf-8"))
            vet = z["vetores"]
        if len(meta["trechos"]) == len(vet):
            return meta["trechos"], vet, meta
    except (OSError, ValueError, KeyError):
        pass
    return [], np.zeros((0, 0), dtype=np.float32), {}


def _gravar(vetores, meta: dict) -> None:
    import numpy as np
    d = pasta_indice()
    d.mkdir(parents=True, exist_ok=True)
    tmp = d / f"indice.{os.getpid()}.tmp.npz"
    np.savez(tmp, vetores=vetores,
             meta=np.frombuffer(json.dumps(meta, ensure_ascii=False).encode("utf-8"), dtype=np.uint8))
    os.replace(tmp, d / ARQ_INDICE)


class _Trava:
    """Impede duas indexações ao mesmo tempo (a mais lenta apagaria a mais nova)."""
    def __init__(self):
        self.arq = pasta_indice() / "indexando.lock"

    def __enter__(self):
        self.arq.parent.mkdir(parents=True, exist_ok=True)
        try:
            if time.time() - self.arq.stat().st_mtime > 3 * 3600:   # trava esquecida por um travamento
                self.arq.unlink()
        except OSError:
            pass
        try:
            os.close(os.open(self.arq, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
        except FileExistsError:
            raise RuntimeError("já existe uma indexação em andamento; espere ela terminar") from None
        return self

    def __exit__(self, *_):
        try:
            self.arq.unlink()
        except OSError:
            pass


def indexar(forcar: bool = False, avisar=print) -> dict:
    """Atualiza o índice. Só vetoriza o que é novo ou mudou. Devolve um resumo."""
    raiz = contexto_cofre.raiz()
    if not raiz:
        raise RuntimeError("cofre não encontrado (configure COFRE_DIR no .env)")
    if not disponivel(forcar=True):
        raise RuntimeError(f"Ollama sem o {modelo()} em {ollama_url()}. "
                           f"Ligue o Ollama e rode uma vez: ollama pull {modelo()}")
    with _Trava():
        return _indexar(raiz, forcar, avisar)


def _indexar(raiz: Path, forcar: bool, avisar) -> dict:
    import numpy as np
    antigos, vet_antigos, meta = _carregar()
    identidade = {"modelo": modelo(), "digest": digest(), "tam": _tam(), "cofre": str(raiz.resolve())}
    if forcar or any(meta.get(k) != v for k, v in identidade.items()):
        antigos, vet_antigos, meta = [], None, {}      # outro modelo, outra versão, outro cofre: refaz
    marcas_antigas = meta.get("arquivos", {})
    por_arquivo: dict[str, list[int]] = {}
    for i, t in enumerate(antigos):
        por_arquivo.setdefault(t["arquivo"], []).append(i)

    mapa_pdf = _codigos_dos_pdfs(raiz)
    trechos, vetores, marcas = [], [], {}
    novos_trechos: list[dict] = []
    resumo = {"arquivos": 0, "reaproveitados": 0, "novos": 0, "erros": []}

    def reaproveitar(rel):
        for i in por_arquivo.get(rel, []):
            trechos.append(antigos[i])
            vetores.append(vet_antigos[i])

    for arq, rel, tipo in _arquivos(raiz):
        st = arq.stat()
        codigo = _codigo_do_pdf(mapa_pdf, rel) if tipo == "pdf" else ""
        marca = [st.st_size, st.st_mtime_ns, codigo]      # o código entra: religar o PDF a outra fonte refaz
        resumo["arquivos"] += 1
        if marcas_antigas.get(rel) == marca and vet_antigos is not None:
            reaproveitar(rel)
            marcas[rel] = marca
            resumo["reaproveitados"] += 1
            continue
        try:
            ts = _trechos_pdf(arq, rel, codigo) if tipo == "pdf" else _trechos_md(arq, rel, tipo)
        except Exception as e:                            # PDF corrompido, arquivo aberto, sem permissão...
            resumo["erros"].append(f"{rel}: {type(e).__name__}")
            if rel in marcas_antigas and vet_antigos is not None:
                reaproveitar(rel)                         # mantém a versão anterior em vez de sumir com ela
                marcas[rel] = marcas_antigas[rel]
            continue
        marcas[rel] = marca
        novos_trechos.extend(ts)
        resumo["novos"] += 1

    if novos_trechos:
        avisar(f"  vetorizando {len(novos_trechos)} trechos de {resumo['novos']} arquivos com o {modelo()}…")
        for t, v in zip(novos_trechos, _normalizar(_embed([_para_vetor(t) for t in novos_trechos]))):
            trechos.append(t)
            vetores.append(v)

    matriz = np.asarray(vetores, dtype=np.float32) if vetores else np.zeros((0, 0), dtype=np.float32)
    _gravar(matriz, {**identidade, "arquivos": marcas, "trechos": trechos,
                     "gerado_em": time.strftime("%Y-%m-%d %H:%M")})
    _CACHE.clear()
    resumo["trechos"] = len(trechos)
    return resumo


def _para_vetor(t: dict) -> str:
    """Texto que vai para o BGE-M3: o trecho com a seção como contexto."""
    return f"{t['secao']}\n{t['texto']}" if t.get("secao") else t["texto"]


_CACHE: dict = {}


def _indice():
    arq = pasta_indice() / ARQ_INDICE
    try:
        st = arq.stat()
        marca = (st.st_mtime_ns, st.st_size)
    except OSError:
        marca = None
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
    except Exception as e:
        print(f"  ⚠ busca por sentido falhou ({type(e).__name__}); usando busca por palavras", file=sys.stderr)
        return None
    return [Path(t["arquivo"]).stem for t in achados]


def onde(t: dict) -> str:
    """Como citar a origem de um trecho: arquivo, página do PDF ou seção."""
    cod = f"#{t['codigo']} · " if t.get("codigo") else ""
    if t.get("pagina"):
        return f"{cod}{t['arquivo']}, pág. {t['pagina']} do PDF"
    return f"{cod}{t['arquivo']}" + (f" › {t['secao']}" if t.get("secao") else "")
