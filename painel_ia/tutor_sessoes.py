# -*- coding: utf-8 -*-
"""Memória persistente das sessões do Tutor de Tese (SQLite local, fora do cofre e do Git).

Guarda conversas em múltiplos turnos por capítulo/artigo, calcula o diff entre versões
do rascunho do pesquisador e formata o histórico recente para o prompt do Tutor.
Sem dependências externas além da biblioteca padrão do Python.
"""
from __future__ import annotations

import difflib
import json
import sqlite3
from datetime import datetime
from pathlib import Path

MODOS_VALIDOS = ("revisao", "roteiro", "banca", "ferramentas", "plano",
                 "explicar", "fontes", "topicos", "ordem", "base")     # os cinco do botão Travei


def _agora_iso() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _conectar(db_path: Path) -> sqlite3.Connection:
    db_path = Path(db_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_sessoes_db(db_path: Path) -> None:
    """Cria as tabelas de sessões e turnos do Tutor, se ainda não existirem."""
    conn = _conectar(db_path)
    try:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS sessoes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                capitulo TEXT NOT NULL DEFAULT '',
                titulo TEXT NOT NULL DEFAULT '',
                modo TEXT NOT NULL DEFAULT 'revisao',
                criada_em TEXT NOT NULL,
                atualizada_em TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS turnos (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                sessao_id INTEGER NOT NULL,
                criado_em TEXT NOT NULL,
                modo TEXT NOT NULL DEFAULT 'revisao',
                rascunho TEXT NOT NULL DEFAULT '',
                resposta_aluno TEXT NOT NULL DEFAULT '',
                avaliacao_tutor TEXT NOT NULL DEFAULT '',
                modelo TEXT NOT NULL DEFAULT '',
                avisos_json TEXT NOT NULL DEFAULT '[]',
                evidencias_json TEXT NOT NULL DEFAULT '[]',
                FOREIGN KEY (sessao_id) REFERENCES sessoes(id) ON DELETE CASCADE
            );

            CREATE INDEX IF NOT EXISTS idx_turnos_sessao ON turnos(sessao_id, id);
            """
        )
        conn.commit()
    finally:
        conn.close()


def criar_sessao(db_path: Path, capitulo: str = "", titulo: str = "", modo: str = "revisao") -> dict:
    """Cria uma nova sessão de tutoria e devolve seus metadados."""
    init_sessoes_db(db_path)
    modo_ok = modo if modo in MODOS_VALIDOS else "revisao"
    agora = _agora_iso()
    titulo_limpo = (titulo or "").strip()
    if not titulo_limpo:
        cap = (capitulo or "").strip()
        titulo_limpo = f"{cap} ({agora[:16]})" if cap else f"Sessão {agora[:16]}"
    conn = _conectar(db_path)
    try:
        cur = conn.execute(
            "INSERT INTO sessoes (capitulo, titulo, modo, criada_em, atualizada_em) VALUES (?, ?, ?, ?, ?)",
            ((capitulo or "").strip(), titulo_limpo, modo_ok, agora, agora),
        )
        conn.commit()
        sessao_id = int(cur.lastrowid)
        row = conn.execute("SELECT * FROM sessoes WHERE id = ?", (sessao_id,)).fetchone()
        return dict(row)
    finally:
        conn.close()


def listar_sessoes(db_path: Path, limite: int = 30) -> list[dict]:
    """Lista sessões mais recentes com contagem de turnos e último rascunho resumido."""
    init_sessoes_db(db_path)
    conn = _conectar(db_path)
    try:
        rows = conn.execute(
            """
            SELECT s.id, s.capitulo, s.titulo, s.modo, s.criada_em, s.atualizada_em,
                   COUNT(t.id) AS total_turnos
            FROM sessoes s
            LEFT JOIN turnos t ON t.sessao_id = s.id
            GROUP BY s.id
            ORDER BY s.atualizada_em DESC, s.id DESC
            LIMIT ?
            """,
            (max(1, int(limite)),),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def obter_sessao(db_path: Path, sessao_id: int) -> dict | None:
    """Carrega uma sessão e todos os seus turnos em ordem cronológica."""
    init_sessoes_db(db_path)
    conn = _conectar(db_path)
    try:
        srow = conn.execute("SELECT * FROM sessoes WHERE id = ?", (int(sessao_id),)).fetchone()
        if not srow:
            return None
        trows = conn.execute(
            "SELECT * FROM turnos WHERE sessao_id = ? ORDER BY id ASC",
            (int(sessao_id),),
        ).fetchall()
        turnos = []
        for r in trows:
            item = dict(r)
            try:
                item["avisos"] = json.loads(item.pop("avisos_json", "[]") or "[]")
            except json.JSONDecodeError:
                item["avisos"] = []
            try:
                item["evidencias"] = json.loads(item.pop("evidencias_json", "[]") or "[]")
            except json.JSONDecodeError:
                item["evidencias"] = []
            turnos.append(item)
        dados = dict(srow)
        dados["turnos"] = turnos
        return dados
    finally:
        conn.close()


def excluir_sessao(db_path: Path, sessao_id: int) -> bool:
    """Remove uma sessão e seus turnos. Retorna True se alguma linha foi apagada."""
    init_sessoes_db(db_path)
    conn = _conectar(db_path)
    try:
        cur = conn.execute("DELETE FROM sessoes WHERE id = ?", (int(sessao_id),))
        conn.commit()
        return cur.rowcount > 0
    finally:
        conn.close()


def registrar_turno(
    db_path: Path,
    sessao_id: int,
    modo: str,
    rascunho: str,
    resposta_aluno: str,
    avaliacao_tutor: str,
    modelo: str,
    avisos: list[str] | None = None,
    evidencias: list[dict] | None = None,
    capitulo: str | None = None,
) -> dict:
    """Registra um novo turno na sessão e atualiza o timestamp da sessão."""
    init_sessoes_db(db_path)
    modo_ok = modo if modo in MODOS_VALIDOS else "revisao"
    agora = _agora_iso()
    conn = _conectar(db_path)
    try:
        cur = conn.execute(
            """
            INSERT INTO turnos (
                sessao_id, criado_em, modo, rascunho, resposta_aluno,
                avaliacao_tutor, modelo, avisos_json, evidencias_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                int(sessao_id),
                agora,
                modo_ok,
                (rascunho or "").strip(),
                (resposta_aluno or "").strip(),
                (avaliacao_tutor or "").strip(),
                (modelo or "").strip(),
                json.dumps(list(avisos or []), ensure_ascii=False),
                json.dumps(list(evidencias or []), ensure_ascii=False),
            ),
        )
        if capitulo is not None and capitulo.strip():
            conn.execute(
                "UPDATE sessoes SET atualizada_em = ?, modo = ?, capitulo = ? WHERE id = ?",
                (agora, modo_ok, capitulo.strip(), int(sessao_id)),
            )
        else:
            conn.execute(
                "UPDATE sessoes SET atualizada_em = ?, modo = ? WHERE id = ?",
                (agora, modo_ok, int(sessao_id)),
            )
        conn.commit()
        turno_id = int(cur.lastrowid)
        return {"id": turno_id, "sessao_id": int(sessao_id), "criado_em": agora, "modo": modo_ok}
    finally:
        conn.close()


def resumir_diff_rascunho(anterior: str, atual: str, max_itens: int = 8) -> str:
    """Resume mudanças concretas entre a versão anterior e a atual do texto do aluno.

    Retorna '' quando o texto é idêntico ou quando não havia versão anterior.
    """
    ant = (anterior or "").strip()
    atu = (atual or "").strip()
    if not ant or not atu or ant == atu:
        return ""

    palavras_ant = ant.split()
    palavras_atu = atu.split()
    matcher = difflib.SequenceMatcher(None, palavras_ant, palavras_atu)
    ratio = round(matcher.ratio() * 100)

    alteracoes: list[str] = []
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            continue
        trecho_ant = " ".join(palavras_ant[i1:i2])
        trecho_atu = " ".join(palavras_atu[j1:j2])
        if len(trecho_ant) > 90:
            trecho_ant = trecho_ant[:87] + "..."
        if len(trecho_atu) > 90:
            trecho_atu = trecho_atu[:87] + "..."
        if tag == "replace":
            alteracoes.append(f'- Trocou "{trecho_ant}" → "{trecho_atu}"')
        elif tag == "delete":
            alteracoes.append(f'- Removeu "{trecho_ant}"')
        elif tag == "insert":
            alteracoes.append(f'- Acrescentou "{trecho_atu}"')
        if len(alteracoes) >= max_itens:
            break

    if not alteracoes:
        return ""

    cabecalho = (
        f"Evolução do texto ({len(palavras_ant)} → {len(palavras_atu)} palavras; "
        f"semelhança {ratio}%):"
    )
    return cabecalho + "\n" + "\n".join(alteracoes)


def formatar_historico_sessao(turnos: list[dict], max_chars: int = 3000) -> str:
    """Formata os turnos mais recentes da sessão em ordem cronológica, respeitando max_chars."""
    if not turnos:
        return ""
    blocos: list[str] = []
    for idx, t in enumerate(turnos, start=1):
        partes = [f"[Turno {idx} — {t.get('modo', 'revisao')}]"]
        if t.get("resposta_aluno"):
            partes.append(f"Aluno respondeu: {t['resposta_aluno'].strip()}")
        aval = (t.get("avaliacao_tutor") or "").strip()
        if aval:
            if len(aval) > 1200:
                aval = aval[:1197].rsplit(" ", 1)[0] + " [...]"
            partes.append(f"Tutor orientou:\n{aval}")
        blocos.append("\n".join(partes))

    selecionados: list[str] = []
    total = 0
    for bloco in reversed(blocos):
        custo = len(bloco) + (2 if selecionados else 0)
        if total + custo > max_chars and selecionados:
            break
        selecionados.append(bloco)
        total += custo
    selecionados.reverse()
    texto = "\n\n".join(selecionados)
    if len(texto) > max_chars:
        texto = texto[-max_chars:]
    return texto
