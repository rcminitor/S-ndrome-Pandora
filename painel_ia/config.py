# -*- coding: utf-8 -*-
"""Configurações do sistema local de estudo Síndrome de Pandora."""

import os
os.environ.setdefault("NO_PROXY", "127.0.0.1,localhost")
os.environ.setdefault("no_proxy", "127.0.0.1,localhost")
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = Path(os.environ.get("PANDORA_DB_PATH", str(BASE_DIR / "pandora_index.db")))
NOTEBOOKLM_DIR = Path(os.environ.get("PANDORA_NOTEBOOKLM_DIR", str(BASE_DIR / "notebooklm_md")))
PROMPT_SISTEMA_PATH = BASE_DIR / "prompt_sistema.txt"
NOTEBOOKLM_DIR.mkdir(parents=True, exist_ok=True)

VAULT_DIR = Path(
    os.environ.get(
        "PANDORA_VAULT_DIR",
        r"C:\Users\rcmin\OneDrive\Documents\Pos-Graduacao\Doutorado UFC\Síndrome de Pandora",
    )
)

OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/")
EMBED_MODEL = os.environ.get("PANDORA_EMBED_MODEL", "bge-m3")
# Um único modelo grande para tudo (Tutor, auditoria, tradução, rascunho de fichamento): a RTX
# 5060 Ti tem 16 GB e dois modelos de 14b (~9 GB cada) não cabem juntos. Decisão do Romulo em
# 11/12/2026; trocado do qwen2.5:14b para o qwen3:14b em 13/12/2026 (português melhor no teste).
# Toda chamada ao Ollama manda "think": False (o qwen3 pensaria antes de responder, lento e verboso).
LLM_MODEL_ENV = os.environ.get("PANDORA_LLM_MODEL", "qwen3:14b")

# Pastas do cofre que serão indexadas (apenas leitura)
PASTAS_PDF = [VAULT_DIR / "PDF"]
IGNORAR_PASTAS = {"_Duplicatas_confirmadas", ".obsidian", ".git", ".claude", ".agents"}
PASTAS_NOTAS = [VAULT_DIR / "Fichamentos", VAULT_DIR / "Notas"]

CHUNK_MAX_CHARS = 2400
CHUNK_OVERLAP_CHARS = 250
