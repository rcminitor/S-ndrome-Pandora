# -*- coding: utf-8 -*-
"""Indexador incremental de PDFs e notas do cofre usando bge-m3 no Ollama."""

import hashlib
import re
import os
import shutil
import sqlite3
import subprocess
import sys
from pathlib import Path
from typing import Callable

import numpy as np
import requests


from config import (
    CHUNK_MAX_CHARS,
    CHUNK_OVERLAP_CHARS,
    DB_PATH,
    NOTEBOOKLM_DIR,
    EMBED_MODEL,
    IGNORAR_PASTAS,
    OLLAMA_URL,
    PASTAS_NOTAS,
    PASTAS_PDF,
    VAULT_DIR,
)


def init_db(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS documentos (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            caminho_relativo TEXT UNIQUE NOT NULL,
            arquivo TEXT NOT NULL,
            categoria TEXT NOT NULL,
            sha256 TEXT NOT NULL,
            total_paginas INTEGER NOT NULL DEFAULT 1,
            tokens_estimados INTEGER NOT NULL DEFAULT 0,
            atualizado_em DATETIME DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS chunks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            doc_id INTEGER NOT NULL,
            pagina INTEGER NOT NULL,
            indice_chunk INTEGER NOT NULL,
            texto TEXT NOT NULL,
            tokens_estimados INTEGER NOT NULL,
            embedding BLOB NOT NULL,
            FOREIGN KEY (doc_id) REFERENCES documentos(id) ON DELETE CASCADE
        )
        """
    )
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.commit()


def sha256_arquivo(caminho: Path) -> str:
    h = hashlib.sha256()
    with caminho.open("rb") as f:
        for bloco in iter(lambda: f.read(65536), b""):
            h.update(bloco)
    return h.hexdigest()


def estimar_tokens(texto: str) -> int:
    return max(1, len(texto) // 4)


MARCA_TABELA = "[Tabela, colunas alinhadas]"


def limpar_texto_pdf(texto: str) -> str:
    """Junta os espaços da prosa; nos blocos de tabela mantém linhas e colunas."""
    import re
    partes = texto.split(MARCA_TABELA)
    saida = []
    for i, parte in enumerate(partes):
        parte = re.sub(r"[■□▪▫●•◆◇|]+", " ", parte)
        if i == 0:
            prosa, tabela = parte, ""
        else:  # a tabela vai até a próxima linha em branco; o resto volta a ser prosa
            tabela, _, prosa = parte.strip("\n").partition("\n\n")
            tabela = "\n".join(l.rstrip() for l in tabela.splitlines() if l.strip())
        prosa = re.sub(r"-\s*\r?\n\s*", "", prosa)
        prosa = " ".join(prosa.split())
        if tabela:
            saida.append(f"{MARCA_TABELA}\n{tabela}")
        if prosa:
            saida.append(prosa)
    return "\n\n".join(saida).strip()


def dividir_texto(texto: str, max_chars: int = CHUNK_MAX_CHARS, overlap: int = CHUNK_OVERLAP_CHARS) -> list[str]:
    texto = limpar_texto_pdf(texto)
    if not texto:
        return []
    if len(texto) <= max_chars:
        return [texto]
    partes = []
    inicio = 0
    while inicio < len(texto):
        fim = min(len(texto), inicio + max_chars)
        parte = texto[inicio:fim].strip()
        # Corte no meio de uma tabela: o pedaço seguinte leva a marca, para não ser achatado.
        antes = texto[:inicio]
        m = antes.rfind(MARCA_TABELA)
        if m >= 0 and "\n\n" not in antes[m:] and not parte.startswith(MARCA_TABELA):
            parte = f"{MARCA_TABELA}\n{parte}"
        partes.append(parte)
        if fim >= len(texto):
            break
        inicio = max(0, fim - overlap)
    return [p for p in partes if len(p) > 40]


VERSAO_EXTRACAO = "ordem-leitura-tabelas-v3"

# Linha de tabela no modo -layout: tem número e ao menos 2 vãos de 3+ espaços
# (a prosa em duas colunas tem um vão só, o da calha entre as colunas).
_VAO = re.compile(r"\S {3,}(?=\S)")


def _linha_tabela(linha: str) -> bool:
    return bool(re.search(r"\d", linha)) and len(_VAO.findall(linha)) >= 2


def _blocos_tabela(pagina_layout: str, minimo: int = 3, folga: int = 2) -> list[str]:
    """Trechos com 3+ linhas de tabela. Até `folga` linhas soltas seguidas
    (rótulo, nome de autor) ficam dentro do bloco; linhas vazias são ignoradas."""
    blocos, atual, soltas, n_tab = [], [], [], 0
    def fechar():
        if n_tab >= minimo:
            blocos.append("\n".join(atual))
    for linha in pagina_layout.splitlines():
        if not linha.strip():
            continue
        if _linha_tabela(linha):
            atual += soltas + [linha.rstrip()]
            soltas, n_tab = [], n_tab + 1
        elif atual and len(soltas) < folga:
            soltas.append(linha.rstrip())
        else:
            fechar()
            atual, soltas, n_tab = [], [], 0
    fechar()
    return blocos


def combinar_pagina(leitura: str, layout: str) -> str:
    """Prosa na ordem de leitura; tabelas com as colunas alinhadas do -layout.

    Página quase toda tabela: usa o -layout inteiro. Página mista: mantém a
    ordem de leitura e acrescenta cada tabela alinhada ao final.
    """
    linhas = [l for l in layout.splitlines() if l.strip()]
    if not linhas:
        return leitura.strip()
    if sum(map(_linha_tabela, linhas)) / len(linhas) >= 0.5:
        return layout.strip()
    blocos = _blocos_tabela(layout)
    if not blocos:
        return leitura.strip()
    return leitura.strip() + "".join(f"\n\n[Tabela, colunas alinhadas]\n{b}" for b in blocos)


def _pdftotext(exe: str, caminho_pdf: Path, *opcoes: str) -> list[str] | None:
    proc = subprocess.run(
        [exe, "-enc", "UTF-8", *opcoes, str(caminho_pdf), "-"],
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
    )
    return proc.stdout.split("\x0c") if proc.returncode == 0 and proc.stdout else None


def extrair_paginas_pdf(caminho_pdf: Path) -> list[tuple[int, str]]:
    """Extrai texto página por página preservando o número da página do PDF.

    O modo padrão do pdftotext segue a ordem de leitura e não mistura as
    colunas; o -layout só é usado para as tabelas (ver combinar_pagina).
    """
    pdftotext = shutil.which("pdftotext")
    if pdftotext:
        leitura = _pdftotext(pdftotext, caminho_pdf)
        if leitura:
            layout = _pdftotext(pdftotext, caminho_pdf, "-layout") or []
            resultado = []
            for idx, conteudo in enumerate(leitura, start=1):
                lay = layout[idx - 1] if idx - 1 < len(layout) else ""
                limpo = combinar_pagina(conteudo, lay)
                if limpo:
                    resultado.append((idx, limpo))
            if resultado:
                return resultado

    # Fallback pypdf se instalado
    try:
        from pypdf import PdfReader

        reader = PdfReader(str(caminho_pdf))
        resultado = []
        for idx, page in enumerate(reader.pages, start=1):
            txt = (page.extract_text() or "").strip()
            if txt:
                resultado.append((idx, txt))
        return resultado
    except Exception:
        return []


def gerar_embedding(texto: str) -> np.ndarray:
    # num_gpu=0: o bge-m3 roda na CPU. Desde a 2ª queda da GPU (13/12/2026), a placa fica
    # só com o modelo grande; não há mais dois modelos alternando nela.
    resp = requests.post(
        f"{OLLAMA_URL}/api/embeddings",
        json={"model": EMBED_MODEL, "prompt": texto, "keep_alive": "15m", "options": {"num_gpu": 0}},
        timeout=120,
    )
    resp.raise_for_status()
    emb = np.array(resp.json()["embedding"], dtype=np.float32)
    norma = np.linalg.norm(emb)
    if norma > 0:
        emb = emb / norma
    return emb


def listar_arquivos_alvo() -> list[tuple[Path, str]]:
    arquivos: list[tuple[Path, str]] = []

    for pasta in PASTAS_PDF:
        if not pasta.exists():
            continue
        for p in sorted(pasta.rglob("*.pdf")):
            if any(parte in IGNORAR_PASTAS for parte in p.parts):
                continue
            arquivos.append((p, "PDF"))

    for pasta in PASTAS_NOTAS:
        if not pasta.exists():
            continue
        cat = "Fichamento" if pasta.name == "Fichamentos" else "Nota"
        for p in sorted(pasta.rglob("*.md")):
            if any(parte in IGNORAR_PASTAS for parte in p.parts):
                continue
            arquivos.append((p, cat))

    if NOTEBOOKLM_DIR.exists():
        for p in sorted(NOTEBOOKLM_DIR.rglob("*.md")):
            arquivos.append((p, "NotebookLM"))

    return arquivos


def indexar_tudo(callback: Callable[[str], None] | None = None) -> dict:
    """Indexação inteira; os embeddings rodam na CPU (ver gerar_embedding), sem passar pelo porteiro."""
    return _indexar_tudo(callback)


def _indexar_tudo(callback: Callable[[str], None] | None = None) -> dict:
    def log(msg: str) -> None:
        if callback:
            callback(msg)
        else:
            print(msg, flush=True)

    if not VAULT_DIR.exists():
        raise FileNotFoundError(f"Cofre não encontrado em: {VAULT_DIR}")

    conn = sqlite3.connect(str(DB_PATH))
    init_db(conn)

    arquivos = listar_arquivos_alvo()
    ativos_rel = set()
    novos = 0
    atualizados = 0
    pulados = 0
    erros = 0

    for idx, (caminho, categoria) in enumerate(arquivos, start=1):
        if NOTEBOOKLM_DIR in caminho.parents:
            rel = f"notebooklm/{caminho.relative_to(NOTEBOOKLM_DIR)}"
        else:
            rel = str(caminho.relative_to(VAULT_DIR))
        ativos_rel.add(rel)

        try:
            # A versão do extrator entra no hash: mudar a extração reindexa tudo uma vez.
            file_hash = f"{sha256_arquivo(caminho)}:{VERSAO_EXTRACAO}"
            row = conn.execute(
                "SELECT id, sha256 FROM documentos WHERE caminho_relativo = ?",
                (rel,),
            ).fetchone()

            if row and row[1] == file_hash:
                pulados += 1
                continue

            log(f"[{idx}/{len(arquivos)}] Indexando ({categoria}): {caminho.name}")

            if categoria == "PDF":
                paginas = extrair_paginas_pdf(caminho)
            else:
                conteudo_md = caminho.read_text(encoding="utf-8", errors="replace").strip()
                paginas = [(1, conteudo_md)] if conteudo_md else []

            if not paginas:
                log(f"  -> Aviso: sem texto extraível (pode precisar OCR): {caminho.name}")
                continue

            chunks_para_inserir = []
            tokens_doc = 0
            for num_pag, texto_pag in paginas:
                tokens_doc += estimar_tokens(texto_pag)
                for c_idx, parte in enumerate(dividir_texto(texto_pag)):
                    prefixo = f"[{caminho.name} | p. {num_pag}] "
                    emb = gerar_embedding(prefixo + parte)
                    chunks_para_inserir.append(
                        (num_pag, c_idx, parte, estimar_tokens(parte), emb.tobytes())
                    )

            if row:
                conn.execute("DELETE FROM chunks WHERE doc_id = ?", (row[0],))
                conn.execute(
                    """
                    UPDATE documentos
                    SET sha256 = ?, total_paginas = ?, tokens_estimados = ?, atualizado_em = CURRENT_TIMESTAMP
                    WHERE id = ?
                    """,
                    (file_hash, len(paginas), tokens_doc, row[0]),
                )
                doc_id = row[0]
                atualizados += 1
            else:
                cur = conn.execute(
                    """
                    INSERT INTO documentos (caminho_relativo, arquivo, categoria, sha256, total_paginas, tokens_estimados)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (rel, caminho.name, categoria, file_hash, len(paginas), tokens_doc),
                )
                doc_id = cur.lastrowid
                novos += 1

            conn.executemany(
                """
                INSERT INTO chunks (doc_id, pagina, indice_chunk, texto, tokens_estimados, embedding)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                [(doc_id, p, ci, t, tok, emb) for (p, ci, t, tok, emb) in chunks_para_inserir],
            )
            conn.commit()

        except Exception as exc:
            erros += 1
            log(f"  -> Erro em {caminho.name}: {exc}")

    # Remove documentos que não existem mais no cofre
    existentes = conn.execute("SELECT id, caminho_relativo FROM documentos").fetchall()
    removidos = 0
    for doc_id, rel in existentes:
        if rel not in ativos_rel:
            conn.execute("DELETE FROM chunks WHERE doc_id = ?", (doc_id,))
            conn.execute("DELETE FROM documentos WHERE id = ?", (doc_id,))
            removidos += 1
    conn.commit()
    conn.close()

    resumo = {
        "total_arquivos": len(arquivos),
        "novos": novos,
        "atualizados": atualizados,
        "pulados": pulados,
        "removidos": removidos,
        "erros": erros,
    }
    log(f"Concluído: {resumo}")
    return resumo


if __name__ == "__main__":
    indexar_tudo()
