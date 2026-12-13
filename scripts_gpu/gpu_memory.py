"""Funções de apoio à GPU (Ollama) usadas pelo servidor_mcp.py: ask_gpu, extrair_texto.

DESCONTINUADO em 11/12/2026: o índice Chroma próprio (indexar_cofre, buscar,
compilar_pdf_memoria, monitorar). A busca do projeto é só a do Painel IA
(painel_ia/indexar.py). O código antigo fica aqui só como registro.
"""
import os
import sys
import time
import shutil
import requests
import chromadb
import sys as _sys
from pathlib import Path as _P
_sys.path.insert(0, str(_P(__file__).resolve().parent.parent / "painel_ia"))
from porteiro_gpu import GRANDE, reservar  # noqa: E402
from datetime import datetime
from pathlib import Path
from pypdf import PdfReader
from fpdf import FPDF
from watchdog.observers import Observer
from watchdog.events import FileSystemEventHandler

OLLAMA_URL = "http://localhost:11434/api"
EMBED_MODEL = "bge-m3"
LLM_MODEL = "qwen3:14b"

# O código fica no repositório do painel; os dados ficam no cofre (privado).
ROOT = Path(os.environ.get(
    "PANDORA_COFRE",
    r"C:\Users\rcmin\OneDrive\Documents\Pos-Graduacao\Doutorado UFC\Síndrome de Pandora",
))
MEMORIA_DIR = ROOT / "00_Memoria_IA"
FONTES_DIR = ROOT / "Fontes"
INBOX_DIR = ROOT / "00_Inbox_GPU"
DB_DIR = Path(__file__).resolve().parent.parent / "_local" / "chroma_db"  # fora do Git
PDF_MEMORIA = MEMORIA_DIR / "MEMORIA_PANDORA.pdf"
FONTE_PDF = Path(r"C:\Windows\Fonts\arial.ttf")  # acentos em português


def get_embeddings(textos: list[str]) -> list[list[float]]:
    # Lote por arquivo via /api/embed; timeout curto para nunca travar em silêncio.
    r = requests.post(
        f"{OLLAMA_URL}/embed",
        json={"model": EMBED_MODEL, "input": textos},
        timeout=30,
    )
    r.raise_for_status()
    return r.json()["embeddings"]


def get_embedding(text: str) -> list[float]:
    return get_embeddings([text])[0]


def ask_gpu(prompt: str, system: str = "") -> str:
    with reservar("MCP pandora-gpu (tradução)", GRANDE):
        r = _gerar(prompt, system)
    r.raise_for_status()
    return r.json()["response"].strip()


def _gerar(prompt: str, system: str):
    return requests.post(
        f"{OLLAMA_URL}/generate",
        json={
            "model": LLM_MODEL,
            "prompt": prompt,
            "system": system,
            "stream": False,
            "think": False,
            # Teto de saída e penalidade de repetição: em 11/12/2026 um bloco com fórmulas
            # (Stephens 2000) fez o modelo repetir texto até estourar o tempo.
            "options": {"num_predict": 2500, "repeat_penalty": 1.15},
        },
        timeout=420,
    )


def get_collection():
    client = chromadb.PersistentClient(path=str(DB_DIR))
    return client.get_or_create_collection(name="pandora_vault")


def chunk_text(text: str, size: int = 1200, overlap: int = 200) -> list[str]:
    chunks, start = [], 0
    while start < len(text):
        chunks.append(text[start : start + size])
        start += size - overlap
    return [c.strip() for c in chunks if c.strip()]


def indexar_cofre():
    col = get_collection()
    pastas = [MEMORIA_DIR, FONTES_DIR]
    total = 0

    erros = []
    arquivos = [md for pasta in pastas if pasta.exists() for md in sorted(pasta.rglob("*.md"))]
    inicio = time.time()

    for n, md in enumerate(arquivos, 1):
        print(f"[{n}/{len(arquivos)}] Indexando {md.name}...", flush=True)
        try:
            texto = md.read_text(encoding="utf-8", errors="ignore")
            chunks = chunk_text(texto)
            if not chunks:
                continue
            embs = get_embeddings(chunks)
            col.upsert(
                ids=[f"{md.relative_to(ROOT)}::chunk_{i}" for i in range(len(chunks))],
                embeddings=embs,
                documents=chunks,
                metadatas=[{"source": str(md.relative_to(ROOT))} for _ in chunks],
            )
            total += len(chunks)
        except Exception as e:  # registra e segue; nunca trava em silêncio
            erros.append((md.name, str(e)))
            print(f"  [ERRO] {md.name}: {e}", flush=True)

    print(f"[OK] {total} trechos indexados na GPU ({EMBED_MODEL}) em {DB_DIR} "
          f"em {time.time() - inicio:.1f}s; {len(erros)} erro(s)", flush=True)
    compilar_pdf_memoria()


def compilar_pdf_memoria() -> Path:
    """Junta a memória principal num PDF para upload no NotebookLM."""
    obrigatorios = [MEMORIA_DIR / "contexto_mestre.md", MEMORIA_DIR / "estado_projetos.md"]
    for arq in obrigatorios:
        if not arq.exists():
            raise FileNotFoundError(f"Arquivo de memória ausente: {arq}")
    if not FONTE_PDF.exists():
        raise FileNotFoundError(f"Fonte TTF não encontrada: {FONTE_PDF}")

    diario = sorted((MEMORIA_DIR / "diario_sessoes").glob("*.md"))  # nome = data ISO
    fontes = obrigatorios + ([diario[-1]] if diario else [])

    pdf = FPDF()
    pdf.add_font("Arial", "", str(FONTE_PDF))
    pdf.set_margins(15, 15, 15)
    pdf.add_page()
    for arq in fontes:
        pdf.set_font("Arial", size=13)
        pdf.multi_cell(0, 8, arq.name, new_x="LMARGIN", new_y="NEXT")
        pdf.set_font("Arial", size=10)
        pdf.multi_cell(0, 5, arq.read_text(encoding="utf-8", errors="ignore"), new_x="LMARGIN", new_y="NEXT")
        pdf.ln(4)

    pdf.output(str(PDF_MEMORIA))
    print(f"[OK] PDF de memória gerado: {PDF_MEMORIA} ({len(fontes)} fontes)")
    return PDF_MEMORIA


def buscar(query: str, top_k: int = 5):
    col = get_collection()
    emb = get_embedding(query)
    res = col.query(query_embeddings=[emb], n_results=top_k)

    docs = res.get("documents", [[]])[0]
    metas = res.get("metadatas", [[]])[0]
    if not docs:
        print("Nenhum trecho encontrado. Rode 'indexar' primeiro.")
        return

    for i, (doc, meta) in enumerate(zip(docs, metas), 1):
        print(f"\n--- [{i}] Fonte: {meta['source']} ---")
        print(doc)


def extrair_texto(path: Path) -> str:
    if path.suffix.lower() == ".pdf":
        reader = PdfReader(str(path))
        return "\n".join(page.extract_text() or "" for page in reader.pages)
    return path.read_text(encoding="utf-8", errors="ignore")


def processar_arquivo(path: Path):
    if not path.is_file() or path.name.startswith("."):
        return
    time.sleep(1.5)  # aguarda fim da cópia do arquivo

    pasta_pai = path.parent.name
    texto = extrair_texto(path)[:24000]  # limita contexto para manter 100% GPU
    if not texto.strip():
        return

    if pasta_pai == "para_resumir":
        print(f"[GPU] Fichando {path.name}...")
        resumo = ask_gpu(
            f"Gere um fichamento técnico em Português (Markdown) com: Objetivo, Amostra/Dados, Métodos, Resultados/Métricas e Limitações.\n\nTexto:\n{texto}",
            system="Você é um assistente de pesquisa científica rigoroso e conciso.",
        )
        destino = MEMORIA_DIR / "fichamentos_pdfs" / f"{path.stem}.md"
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_text(f"# Fichamento: {path.stem}\n\n{resumo}\n", encoding="utf-8")
        print(f"[OK] Salvo em {destino.relative_to(ROOT)}")

    elif pasta_pai == "para_traduzir":
        print(f"[GPU] Traduzindo {path.name}...")
        traducao = ask_gpu(
            f"Se o texto estiver em Português, traduza para Inglês acadêmico. Se estiver em Inglês, traduza para Português técnico. Devolva apenas a tradução.\n\n{texto}"
        )
        destino = MEMORIA_DIR / "traducoes" / f"{path.stem}_traduzido.md"
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_text(traducao + "\n", encoding="utf-8")
        print(f"[OK] Salvo em {destino.relative_to(ROOT)}")

    elif pasta_pai == "logs_chats":
        print(f"[GPU] Curando log {path.name}...")
        curadoria = ask_gpu(
            f"Extraia APENAS: (1) Decisões tomadas, (2) Fatos/Resultados novos, (3) Próximos passos. Máximo 12 linhas em bullet points.\n\nLog:\n{texto}"
        )
        hoje = datetime.now().strftime("%Y-%m-%d")
        hora = datetime.now().strftime("%H:%M")
        destino = MEMORIA_DIR / "diario_sessoes" / f"{hoje}.md"
        destino.parent.mkdir(parents=True, exist_ok=True)
        with open(destino, "a", encoding="utf-8") as f:
            f.write(f"\n## [{hora}] — Curadoria GPU ({path.stem})\n{curadoria}\n")
        print(f"[OK] Anexado em {destino.relative_to(ROOT)}")

    # Move original para pasta de processados
    proc_dir = INBOX_DIR / "_processados"
    proc_dir.mkdir(parents=True, exist_ok=True)
    shutil.move(str(path), str(proc_dir / path.name))
    indexar_cofre()


class InboxHandler(FileSystemEventHandler):
    def on_created(self, event):
        if not event.is_directory:
            processar_arquivo(Path(event.src_path))


def monitorar():
    for sub in ["para_resumir", "para_traduzir", "logs_chats"]:
        (INBOX_DIR / sub).mkdir(parents=True, exist_ok=True)
    observer = Observer()
    observer.schedule(InboxHandler(), str(INBOX_DIR), recursive=True)
    observer.start()
    print(f"[GPU ATIVA] Monitorando {INBOX_DIR} (Ctrl+C para sair)...")
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        observer.stop()
    observer.join()


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Uso: python gpu_memory.py [indexar | buscar <texto> | monitorar | pdf]")
        sys.exit(1)

    cmd = sys.argv[1].lower()
    if cmd == "indexar":
        indexar_cofre()
    elif cmd == "buscar" and len(sys.argv) >= 3:
        buscar(" ".join(sys.argv[2:]))
    elif cmd == "monitorar":
        monitorar()
    elif cmd == "pdf":
        compilar_pdf_memoria()
    else:
        print("Comando inválido. Use: indexar, buscar <texto>, monitorar ou pdf.")
