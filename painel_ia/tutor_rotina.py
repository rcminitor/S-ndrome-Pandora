# -*- coding: utf-8 -*-
"""O dia do Romulo no Tutor: datas, blocos, tempo de foco, calendário e cobrança. Sem modelo (0 GPU).

As datas têm um dono só, o `painel.js` do site, e são lidas dele: aqui não existe cópia para desatualizar.
O que ele faz ou muda (bloco cronometrado, etapa concluída, data nova, fechamento do dia) fica no banco local
do Tutor, fora do Git. Por isso o computador, o notebook e o celular mostram o mesmo dia.

A cobrança é conta feita no código, com o relógio deste computador: nenhuma frase daqui vem de modelo.
"""
from __future__ import annotations

import json
import re
import sqlite3
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from functools import lru_cache
from pathlib import Path

PAINEL_JS = Path(__file__).resolve().parent.parent / "painel.js"
NOMES = {"escrita": "Escrita", "leitura": "Leitura"}
DIAS = ("segunda-feira", "terça-feira", "quarta-feira", "quinta-feira", "sexta-feira", "sábado", "domingo")
ESPERA_COBRANCA = 10 * 60       # tolerância depois do início do bloco
CLIQUE_POR_ENGANO = 60          # bloco encerrado antes disso não conta
AVISAR_PRAZO = 3                # dias
DIAS_SEM_PALAVRA = 3            # dias de rotina
ETAPAS_DE_ESCRITA = ("crono-q1", "crono-q2", "crono-q3a", "crono-q3", "crono-q4", "crono-8")
RE_DIA = re.compile(r"\d{4}-\d{2}-\d{2}")

# ---------------------------------------------------------------- o plano, lido do site

_TEXTO = r"'((?:[^'\\]|\\.)*)'"
_RE_ETAPA = re.compile(r"\betapa\(\s*" + r"\s*,\s*".join([_TEXTO] * 7) + r"\s*(?:,\s*\{([^{}]*)\})?\s*\)")
_RE_EXTRA = re.compile(r"(\w+):\s*(?:'([^']*)'|(true|false))")


def ler_plano(painel_js: Path = PAINEL_JS) -> dict:
    """Etapas, blocos, metas e datas fixas do painel.js. ValueError se o arquivo mudou de formato."""
    return _ler_plano(str(painel_js), Path(painel_js).stat().st_mtime_ns)


@lru_cache(maxsize=2)
def _ler_plano(painel_js: str, _versao: int) -> dict:
    js = Path(painel_js).read_text(encoding="utf-8")

    def achar(padrao: str, nome: str) -> str:
        m = re.search(padrao, js, re.S)
        if not m:
            raise ValueError(f"não achei {nome} no painel.js")
        return m.group(1)

    def segundos(nome: str) -> dict[str, int]:
        return {t: int(a) * int(b) for t, a, b in re.findall(r"(\w+): (\d+) \* (\d+)", achar(rf"const {nome} = \{{(.*?)\}};", nome))}

    bruto = achar(r"const CRONOGRAMA_PADRAO = \[(.*?)\n  \];", "o cronograma")
    etapas = []
    for m in _RE_ETAPA.finditer(bruto):
        textos = [re.sub(r"\\(.)", r"\1", t) for t in m.groups()[:7]]
        e = {**dict(zip(("id", "nome", "cat", "catNome", "inicio", "prazo", "obs"), textos)),
             "concluido": False, "dataConclusao": None}
        for chave, texto, logico in _RE_EXTRA.findall(m.group(8) or ""):
            e[chave] = logico == "true" if logico else texto
        etapas.append(e)
    if not etapas or len(etapas) != len(re.findall(r"\betapa\(", bruto)):
        raise ValueError("há uma etapa no painel.js que o Tutor não conseguiu ler")

    # Decisão dele que mudou datas do plano (CRONOGRAMA_AJUSTES): vale mais que mudança feita antes daquele dia.
    ajustes: dict[str, int] = {}
    for dia, ids in re.findall(r"\['pandora\.cronograma\.ajuste-(\d{8})', \[([^\]]*)\]\]", js):
        for id_ in re.findall(r"'([^']+)'", ids):
            ajustes[id_] = max(ajustes.get(id_, 0), _ms(datetime.strptime(dia, "%Y%m%d")))

    return {
        "etapas": etapas,
        "ajustes": ajustes,
        "qualificacao": achar(r"const QUALIFICACAO = '([^']+)'", "a data da qualificação"),
        "ate_a_qualificacao": achar(r"const ATE_A_QUALIFICACAO = /(.+?)/;", "as etapas até a qualificação"),
        "rotina_inicio": achar(r"ROTINA_INICIO = '([^']+)'", "o início da rotina"),
        "rotina_fim": achar(r"ROTINA_FIM = '([^']+)'", "o fim da rotina"),
        "blocos": re.findall(r"\['(\d\d:\d\d)', '(\d\d:\d\d)', '(\w+)', '([^']+)'\]",
                             achar(r"const ROTINA_DIA = \[(.*?)\n  \];", "os blocos do dia")),
        "metas": segundos("META_FOCO"),
        "duracoes": segundos("DURACAO_FOCO"),
    }


# ---------------------------------------------------------------- datas e textos

def _ms(quando: datetime) -> int:
    return int(quando.timestamp() * 1000)


def _dia(valor) -> str:
    texto = str(valor or "")
    if not RE_DIA.fullmatch(texto):
        raise ValueError("Data inválida.")
    return date.fromisoformat(texto).isoformat()


def _br(dia: str) -> str:
    return date.fromisoformat(dia).strftime("%d/%m/%Y")


def _somar(dia: str, n: int) -> str:
    return (date.fromisoformat(dia) + timedelta(days=n)).isoformat()


def _entre(a: str, b: str) -> int:
    return (date.fromisoformat(b) - date.fromisoformat(a)).days


def _seg(hhmm: str) -> int:
    h, m = hhmm.split(":")
    return int(h) * 3600 + int(m) * 60


def duracao(seg: float) -> str:
    """'45 min', '1 h 30 min', '3 h': igual ao site."""
    m = int(seg // 60)
    if m < 60:
        return f"{m} min"
    return f"{m // 60} h" + (f" {m % 60:02d} min" if m % 60 else "")


def _curto(valor, limite: int = 600) -> str:
    return str(valor or "").strip()[:limite]


# ---------------------------------------------------------------- banco

ESQUEMA = """
CREATE TABLE IF NOT EXISTS rotina_bloco (
    id INTEGER PRIMARY KEY, dia TEXT NOT NULL, tipo TEXT NOT NULL,
    inicio REAL NOT NULL, duracao INTEGER NOT NULL, fim REAL
);
CREATE TABLE IF NOT EXISTS rotina_site (
    dia TEXT NOT NULL, tipo TEXT NOT NULL, aparelho TEXT NOT NULL, segundos INTEGER NOT NULL,
    PRIMARY KEY (dia, tipo, aparelho)
);
CREATE TABLE IF NOT EXISTS rotina_dia (
    dia TEXT PRIMARY KEY, folga INTEGER NOT NULL DEFAULT 0, feito TEXT NOT NULL DEFAULT '',
    travou TEXT NOT NULL DEFAULT '', amanha TEXT NOT NULL DEFAULT '', fechado_em TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS rotina_etapa (id TEXT PRIMARY KEY, em INTEGER NOT NULL, dados TEXT NOT NULL);
"""


@contextmanager
def banco(db: Path, esquema: str = ESQUEMA):
    """Uma transação por pedido: dois aparelhos apertando "Começar" juntos não criam dois blocos."""
    con = sqlite3.connect(str(db), timeout=10, isolation_level=None)
    con.row_factory = sqlite3.Row
    try:
        con.executescript(esquema)
        con.execute("BEGIN IMMEDIATE")
        try:
            yield con
        except BaseException:
            con.execute("ROLLBACK")
            raise
        con.execute("COMMIT")
    finally:
        con.close()


# ---------------------------------------------------------------- blocos de foco

def _encerrar_vencidos(con, agora: datetime) -> None:
    """Bloco que chegou ao fim com a página fechada conta inteiro, como no site."""
    con.execute("UPDATE rotina_bloco SET fim = inicio + duracao WHERE fim IS NULL AND inicio + duracao <= ?",
                (agora.timestamp(),))


def _ativo(con, agora: datetime) -> dict | None:
    r = con.execute("SELECT * FROM rotina_bloco WHERE fim IS NULL ORDER BY id DESC LIMIT 1").fetchone()
    if not r:
        return None
    feitos = max(0, int(agora.timestamp() - r["inicio"]))
    return {"id": r["id"], "tipo": r["tipo"], "dia": r["dia"], "duracao": r["duracao"], "feitos": feitos,
            "restam": max(0, r["duracao"] - feitos)}


def _ligar(con, tipo: str, inicio: float, plano: dict) -> None:
    con.execute("INSERT INTO rotina_bloco (dia, tipo, inicio, duracao) VALUES (?, ?, ?, ?)",
                (datetime.fromtimestamp(inicio).date().isoformat(), tipo, inicio, plano["duracoes"][tipo]))


def comecar(db: Path, tipo: str, agora: datetime | None = None, painel_js: Path = PAINEL_JS) -> str:
    """Liga o cronômetro. Se já há um bloco ligado, em qualquer aparelho, continua o mesmo."""
    agora = agora or datetime.now()
    if tipo not in NOMES:
        raise ValueError("Escolha escrita ou leitura.")
    with banco(db) as con:
        _encerrar_vencidos(con, agora)
        ativo = _ativo(con, agora)
        if ativo:
            return f"Já havia um bloco de {NOMES[ativo['tipo']].lower()} em andamento. Continuei nele."
        _ligar(con, tipo, agora.timestamp(), ler_plano(painel_js))
    return ""


def parar(db: Path, agora: datetime | None = None) -> str:
    """Desliga o cronômetro e diz quanto contou."""
    agora = agora or datetime.now()
    with banco(db) as con:
        _encerrar_vencidos(con, agora)
        ativo = _ativo(con, agora)
        if not ativo:
            return "O bloco já tinha terminado."
        if ativo["feitos"] < CLIQUE_POR_ENGANO:
            con.execute("DELETE FROM rotina_bloco WHERE id = ?", (ativo["id"],))
            return "Menos de um minuto: não contei."
        con.execute("UPDATE rotina_bloco SET fim = ? WHERE id = ?", (agora.timestamp(), ativo["id"]))
        return f"{NOMES[ativo['tipo']]}: {duracao(ativo['feitos'])} contados."


def _foco(con, desde: str, ate: str, sem_aparelho: str = "") -> dict[str, dict[str, int]]:
    """Segundos já encerrados por dia: os blocos do Tutor mais o que cada navegador do site contou sozinho."""
    total: dict[str, dict[str, int]] = {}
    linhas = con.execute("SELECT dia, tipo, SUM(fim - inicio) AS s FROM rotina_bloco "
                         "WHERE fim IS NOT NULL AND dia BETWEEN ? AND ? GROUP BY dia, tipo", (desde, ate)).fetchall()
    linhas += con.execute("SELECT dia, tipo, SUM(segundos) AS s FROM rotina_site "
                          "WHERE dia BETWEEN ? AND ? AND aparelho <> ? GROUP BY dia, tipo", (desde, ate, sem_aparelho)).fetchall()
    for r in linhas:
        total.setdefault(r["dia"], dict.fromkeys(NOMES, 0))[r["tipo"]] += round(r["s"])
    return total


# ---------------------------------------------------------------- fechamento do dia e folga

def _gravar_dia(con, dia: str, **campos) -> None:
    con.execute("INSERT OR IGNORE INTO rotina_dia (dia) VALUES (?)", (dia,))
    con.execute(f"UPDATE rotina_dia SET {', '.join(f'{c} = ?' for c in campos)} WHERE dia = ?", (*campos.values(), dia))


def fechar_dia(db: Path, dia: str, feito: str = "", travou: str = "", amanha: str = "", agora: datetime | None = None) -> None:
    agora = agora or datetime.now()
    hoje_iso = agora.date().isoformat()
    dia = _dia(dia or hoje_iso)
    if not _somar(hoje_iso, -7) <= dia <= hoje_iso:
        raise ValueError("Só dá para fechar o dia de hoje ou um dos últimos sete dias.")
    with banco(db) as con:
        _gravar_dia(con, dia, feito=_curto(feito), travou=_curto(travou), amanha=_curto(amanha),
                    fechado_em=agora.isoformat(timespec="minutes"))


def marcar_folga(db: Path, folga: bool, agora: datetime | None = None) -> None:
    with banco(db) as con:
        _gravar_dia(con, (agora or datetime.now()).date().isoformat(), folga=int(bool(folga)))


# ---------------------------------------------------------------- cronograma: o do site mais as mudanças dele

def recusa_data(id_: str, inicio: str, prazo: str, plano: dict) -> str:
    """Mesma regra do site: 31/05/2027 não muda e as etapas até lá não passam desse dia."""
    q = plano["qualificacao"]
    if id_ == "crono-6" and (inicio != q or prazo != q):
        return f"A data da qualificação é fixa: {_br(q)}."
    if re.search(plano["ate_a_qualificacao"], id_) and prazo > q:
        return f"Esta etapa termina até {_br(q)}, data final da qualificação."
    return ""


def _inicio(e: dict) -> str:
    """Etapa criada no site sem data de início: vale o dia 1º do mês anterior ao prazo, como no gráfico de lá."""
    if e.get("inicio"):
        return e["inicio"]
    primeiro = date.fromisoformat(e["prazo"]).replace(day=1)
    return (primeiro - timedelta(days=1)).replace(day=1).isoformat()


def _etapa_limpa(e: dict) -> dict:
    """Só os campos do cronograma, com tipo e tamanho conferidos."""
    id_ = str(e.get("id") or "")
    nome = " ".join(str(e.get("nome") or "").split())[:200]
    if not re.fullmatch(r"[\w-]{1,60}", id_):
        raise ValueError("Data sem identificação válida.")
    if not nome:
        raise ValueError("Escreva o nome da data.")
    limpa = {"id": id_, "nome": nome, "cat": _curto(e.get("cat"), 20) or "geral",
             "catNome": _curto(e.get("catNome"), 60) or "Geral", "prazo": _dia(e.get("prazo")),
             "obs": _curto(e.get("obs"), 1000), "concluido": bool(e.get("concluido")),
             "dataConclusao": _dia(e["dataConclusao"]) if e.get("concluido") and e.get("dataConclusao") else None}
    for opcional in ("inicio", "prazoLimite"):
        if e.get(opcional):
            limpa[opcional] = _dia(e[opcional])
    if limpa.get("inicio", limpa["prazo"]) > limpa["prazo"]:
        raise ValueError("O início não pode ser depois do prazo.")
    return limpa


def _edicoes(con) -> dict[str, dict]:
    return {r["id"]: {**json.loads(r["dados"]), "id": r["id"], "em": r["em"]}
            for r in con.execute("SELECT id, em, dados FROM rotina_etapa")}


def _guardar_edicao(con, id_: str, em: int, dados: dict) -> None:
    con.execute("INSERT OR REPLACE INTO rotina_etapa (id, em, dados) VALUES (?, ?, ?)",
                (id_, em, json.dumps({k: v for k, v in dados.items() if k not in ("id", "em")}, ensure_ascii=False)))


def _etapas(con, plano: dict) -> list[dict]:
    edicoes = _edicoes(con)
    saida = []
    for padrao in plano["etapas"]:
        ed = edicoes.pop(padrao["id"], None)
        if ed is None:
            saida.append({**padrao, "do_plano": True})
        elif ed["em"] < plano["ajustes"].get(padrao["id"], 0):
            saida.append({**padrao, "do_plano": True, "em": ed["em"], "concluido": bool(ed.get("concluido")),
                          "dataConclusao": ed.get("dataConclusao")})
        elif not ed.get("excluida"):
            saida.append({**padrao, **ed, "do_plano": True})
    saida += [{**ed, "do_plano": False} for ed in edicoes.values() if not ed.get("excluida")]
    padroes = {p["id"]: p for p in plano["etapas"]}
    for e in saida:
        if recusa_data(e["id"], e.get("inicio", ""), e["prazo"], plano):
            e.update(inicio=padroes[e["id"]]["inicio"], prazo=padroes[e["id"]]["prazo"])
        e["inicio"] = _inicio(e)
    if not any(e["id"] == "crono-6" for e in saida):
        saida.append({**padroes["crono-6"], "do_plano": True})
    return sorted(saida, key=lambda e: (e["prazo"], e["inicio"]))


def mudar_etapa(db: Path, pedido: dict, agora: datetime | None = None, painel_js: Path = PAINEL_JS) -> str:
    """Conclui, muda a data, cria (sem id) ou apaga uma data do cronograma. Devolve um aviso, quando há."""
    agora = agora or datetime.now()
    plano = ler_plano(painel_js)
    with banco(db) as con:
        id_ = str(pedido.get("id") or "") or f"crono-{_ms(agora)}"
        atual = next((e for e in _etapas(con, plano) if e["id"] == id_), None)
        if pedido.get("id") and not atual:
            raise ValueError("Essa data não existe mais. Atualize a página.")
        em = max(_ms(agora), _edicoes(con).get(id_, {}).get("em", 0) + 1)
        if pedido.get("excluir"):
            if id_ == "crono-6":
                raise ValueError(recusa_data(id_, "", "", plano))
            _guardar_edicao(con, id_, em, {"excluida": True})
            return ""
        nova = {**(atual or {"id": id_}),
                **{k: v for k, v in pedido.items() if k in ("nome", "inicio", "prazo", "obs") and v is not None}}
        if not atual:
            nova.setdefault("inicio", nova.get("prazo"))          # compromisso de um dia
        elif pedido.get("prazo") and not pedido.get("inicio"):
            nova["inicio"] = min(nova["inicio"], str(nova["prazo"]))
        if pedido.get("concluido") is not None:
            nova.update(concluido=bool(pedido["concluido"]),
                        dataConclusao=agora.date().isoformat() if pedido["concluido"] else None)
        nova = _etapa_limpa(nova)
        recusa = recusa_data(id_, nova["inicio"], nova["prazo"], plano)
        if recusa:
            raise ValueError(recusa)
        _guardar_edicao(con, id_, em, nova)
        encosta = next((e for e in _etapas(con, plano) if atual and not e["concluido"] and e["cat"] == nova["cat"]
                        and atual["prazo"] < e["inicio"] <= nova["prazo"]), None)
    return (f"Agora “{nova['nome']}” termina depois do início de “{encosta['nome']}” ({_br(encosta['inicio'])}). "
            "Confira se essa também muda.") if encosta else ""


def sincronizar(db: Path, aparelho: str, foco: dict, edicoes: list, ativo: dict | None = None,
                agora: datetime | None = None, painel_js: Path = PAINEL_JS) -> dict:
    """Junta o que o site guardou no navegador com o que está aqui. Nas etapas vale a mudança mais nova; no
    tempo de foco, cada navegador manda o próprio total, então repetir o envio não soma duas vezes."""
    agora = agora or datetime.now()
    hoje_iso, s = agora.date().isoformat(), agora.timestamp()
    plano = ler_plano(painel_js)
    if not re.fullmatch(r"[\w-]{4,40}", aparelho or ""):
        raise ValueError("Aparelho sem identificação válida.")
    with banco(db) as con:
        _encerrar_vencidos(con, agora)
        for dia, tempos in (foco or {}).items():
            if not RE_DIA.fullmatch(str(dia)) or str(dia) > hoje_iso or not isinstance(tempos, dict):
                continue
            for tipo in NOMES:
                seg = tempos.get(tipo)
                if isinstance(seg, (int, float)) and 0 < seg <= 86400:
                    con.execute("INSERT INTO rotina_site (dia, tipo, aparelho, segundos) VALUES (?, ?, ?, ?) "
                                "ON CONFLICT (dia, tipo, aparelho) DO UPDATE SET segundos = MAX(segundos, excluded.segundos)",
                                (dia, tipo, aparelho, int(seg)))
        guardadas = _edicoes(con)
        for e in edicoes or []:
            try:
                limpa = {"id": str(e["id"]), "excluida": True} if e.get("excluida") else _etapa_limpa(e)
                antes = guardadas.get(limpa["id"], {}).get("em", 0)
                em = min(int(e["em"]), max(_ms(agora), antes + 1))      # relógio adiantado não vale para sempre
            except (KeyError, TypeError, ValueError, AttributeError):
                continue                          # uma etapa estragada no navegador não impede as outras
            if em > antes and re.fullmatch(r"[\w-]{1,60}", limpa["id"]):
                _guardar_edicao(con, limpa["id"], em, limpa)
        # Bloco começado no site com o Tutor desligado: passa para cá, e fica um cronômetro só.
        tipo, inicio = (ativo or {}).get("tipo"), (ativo or {}).get("inicio")
        assumiu = (tipo in NOMES and isinstance(inicio, (int, float)) and not _ativo(con, agora)
                   and s - plano["duracoes"][tipo] < inicio / 1000 <= s)
        if assumiu:
            _ligar(con, tipo, inicio / 1000, plano)
        guardadas = _edicoes(con)
        return {"foco": _foco(con, _somar(hoje_iso, -60), hoje_iso, aparelho), "ativo": _ativo(con, agora), "assumiu": assumiu,
                "edicoes": [e for e in _etapas(con, plano) if e["id"] in guardadas]
                + [{"id": i, "em": e["em"], "excluida": True} for i, e in guardadas.items() if e.get("excluida")]}


# ---------------------------------------------------------------- o dia

def _na_rotina(dia: str, plano: dict) -> bool:
    return date.fromisoformat(dia).weekday() != 6 and plano["rotina_inicio"] <= dia <= plano["rotina_fim"]


def _blocos(agora: datetime, plano: dict, folga: bool) -> list[dict]:
    dia, s = agora.date().isoformat(), agora.hour * 3600 + agora.minute * 60 + agora.second
    estudo = _na_rotina(dia, plano) and not folga
    return [{"ini": ini, "fim": fim, "tipo": tipo, "nome": nome,
             "estado": "feito" if _seg(fim) <= s else "agora" if _seg(ini) <= s else "depois"}
            for ini, fim, tipo, nome in plano["blocos"] if (estudo if tipo in NOMES else dia <= plano["rotina_fim"])]


def _palavras(vault_dir: Path | None, desde: str, plano: dict, dias: dict, hoje_iso: str) -> dict | None:
    """Palavras do texto oficial, contadas pelo Painel de Estudo, e há quantos dias de rotina elas não mudam."""
    try:
        bruto = json.loads((Path(vault_dir or "") / "Leitura" / "progresso_escrita.json").read_text(encoding="utf-8"))
        serie = sorted((d, sum(int(n) for n in p.values())) for d, p in bruto.items() if RE_DIA.fullmatch(d))
    except (OSError, ValueError, TypeError, AttributeError):
        return None
    if not serie:
        return None
    mudou = ""
    for (_, antes), (d, agora) in zip(serie, serie[1:]):
        if agora != antes:
            mudou = d
    inicio = max(desde, _somar(mudou, 1)) if mudou else desde
    parados = [d for d in (_somar(inicio, i) for i in range(max(0, _entre(inicio, hoje_iso))))
               if _na_rotina(d, plano) and not dias.get(d, {}).get("folga")]
    segunda = _somar(hoje_iso, -date.fromisoformat(hoje_iso).weekday())
    antes_da_semana = [n for d, n in serie if d < segunda]
    return {"total": serie[-1][1], "contado_em": serie[-1][0], "parados": len(parados),
            "semana": serie[-1][1] - (antes_da_semana[-1] if antes_da_semana else 0)}


def _acao(tipo: str, rotulo: str, valor: str = "") -> dict:
    return {"tipo": tipo, "rotulo": rotulo, "valor": valor}


def hoje(db: Path, agora: datetime | None = None, vault_dir: Path | None = None, painel_js: Path = PAINEL_JS) -> dict:
    """Tudo que a aba Hoje mostra, já com a cobrança. É a única leitura do dia: página, avisos e chat usam esta."""
    agora = agora or datetime.now()
    plano = ler_plano(painel_js)
    dia = agora.date().isoformat()
    with banco(db) as con:
        _encerrar_vencidos(con, agora)
        etapas = _etapas(con, plano)
        ativo = _ativo(con, agora)
        foco = _foco(con, _somar(dia, -14), dia)
        sessoes = [dict(r) for r in con.execute("SELECT * FROM rotina_bloco WHERE dia = ? ORDER BY id", (dia,))]
        dias = {r["dia"]: dict(r) for r in con.execute("SELECT * FROM rotina_dia WHERE dia >= ?", (_somar(dia, -60),))}
        usado_desde = con.execute("SELECT MIN(dia) FROM (SELECT dia FROM rotina_bloco UNION ALL SELECT dia FROM rotina_dia)").fetchone()[0]

    folga = bool(dias.get(dia, {}).get("folga"))
    blocos = _blocos(agora, plano, folga)
    zero = dict.fromkeys(NOMES, 0)
    pendentes = [e for e in etapas if not e["concluido"]]
    # Compromisso de um dia só não toma o lugar da etapa: ele aparece na cobrança.
    etapa = next((e for e in pendentes if e["inicio"] <= dia <= e["prazo"] and e["inicio"] != e["prazo"]), None)
    proxima = min((e for e in pendentes if e["inicio"] > dia), key=lambda e: e["inicio"], default=None)
    anterior = next((d for d in (_somar(dia, -i) for i in range(1, 8))
                     if _na_rotina(d, plano) and not dias.get(d, {}).get("folga")), None)
    ultimo_fecho = next((dias[d] for d in sorted(dias, reverse=True) if d < dia and dias[d]["fechado_em"]), None)
    escrevendo = etapa if etapa and etapa["id"] in ETAPAS_DE_ESCRITA else None
    estado = {
        "agora": agora.isoformat(timespec="seconds"), "dia": dia, "dia_semana": DIAS[agora.weekday()],
        "na_rotina": _na_rotina(dia, plano), "folga": folga,
        "qualificacao": {"data": plano["qualificacao"], "faltam": _entre(dia, plano["qualificacao"])},
        "etapa": etapa, "proxima": proxima,
        "vencidas": [e for e in pendentes if e["prazo"] < dia],
        "blocos": blocos, "metas": plano["metas"], "duracoes": plano["duracoes"],
        "foco": foco.get(dia, zero), "ativo": ativo, "sessoes": len(sessoes),
        "palavras": _palavras(vault_dir, max(plano["rotina_inicio"], escrevendo["inicio"]) if escrevendo else dia, plano, dias, dia),
        "semana": [{"dia": d, **foco.get(d, zero), "na_rotina": _na_rotina(d, plano), "folga": bool(dias.get(d, {}).get("folga"))}
                   for d in (_somar(dia, -i) for i in range(6, -1, -1))],
        "fechamento": dias.get(dia) if dias.get(dia, {}).get("fechado_em") else None,
        # Dia anterior ao primeiro uso do Tutor não é cobrado.
        "anterior": anterior and {"dia": anterior, **foco.get(anterior, zero), "fechado": bool(
            dias.get(anterior, {}).get("fechado_em") or not usado_desde or anterior < usado_desde)},
        "primeiro_passo": ultimo_fecho["amanha"] if ultimo_fecho and not sessoes else "",
        "datas": etapas,
    }
    estado["faca_agora"] = _faca_agora(estado, plano, agora)
    estado["cobrancas"] = _cobrar(estado, plano, agora, sessoes)
    estado["terminados"] = [
        {"chave": f"fim:{s['id']}", "titulo": f"{NOMES[s['tipo']]} concluída: {duracao(s['duracao'])}", "texto": "Faça uma pausa."}
        for s in sessoes if s["fim"] and s["fim"] - s["inicio"] >= s["duracao"] and 0 <= agora.timestamp() - s["fim"] < 300]
    return estado


def _faca_agora(e: dict, plano: dict, agora: datetime) -> dict:
    """Uma única coisa para fazer neste momento."""
    atual = next((b for b in e["blocos"] if b["estado"] == "agora"), None)
    depois = next((b for b in e["blocos"] if b["estado"] == "depois" and b["tipo"] in NOMES), None)
    seguinte = f"Depois: {depois['nome']}, às {depois['ini']}." if depois else ""
    if e["ativo"]:
        return {"titulo": f"{NOMES[e['ativo']['tipo']]} em andamento", "texto": "", "acao": "parar", "tipo": e["ativo"]["tipo"]}
    if e["folga"]:
        return {"titulo": "Hoje é folga", "texto": "Descanse. A cobrança volta amanhã.", "acao": "", "tipo": "escrita"}
    if atual and atual["tipo"] in NOMES:
        return {"titulo": atual["nome"], "texto": f"Bloco de agora, até {atual['fim']}.", "acao": "comecar", "tipo": atual["tipo"]}
    if atual:
        return {"titulo": atual["nome"], "texto": f"Até {atual['fim']}. {seguinte}".strip(), "acao": "", "tipo": depois["tipo"] if depois else "leitura"}
    if depois:
        return {"titulo": f"Livre até {depois['ini']}", "texto": seguinte, "acao": "", "tipo": depois["tipo"]}
    if e["na_rotina"]:
        fechado = bool(e["fechamento"])
        return {"titulo": "Dia fechado" if fechado else "Os blocos de hoje acabaram",
                "texto": "Bom descanso." if fechado else "Falta fechar o dia.", "acao": "" if fechado else "fechar", "tipo": "leitura"}
    if e["dia"] < plano["rotina_inicio"]:
        return {"titulo": "A rotina ainda não começou", "texto": f"Ela começa em {_br(plano['rotina_inicio'])}.", "acao": "", "tipo": "escrita"}
    if e["dia"] > plano["rotina_fim"]:
        return {"titulo": "A rotina da qualificação terminou", "texto": "Siga as próximas datas do cronograma.", "acao": "", "tipo": "escrita"}
    return {"titulo": "Domingo livre", "texto": "Descanse. A rotina volta na segunda-feira.", "acao": "", "tipo": "escrita"}


def _cobrar(e: dict, plano: dict, agora: datetime, sessoes: list[dict]) -> list[dict]:
    """O que ficou por fazer, do mais urgente ao menos. `empurrar` marca o que também toca com a página fechada."""
    saida: list[dict] = []
    s = agora.hour * 3600 + agora.minute * 60 + agora.second
    meia_noite = datetime.combine(agora.date(), datetime.min.time()).timestamp()
    feito = {t: e["foco"][t] + (e["ativo"]["feitos"] if e["ativo"] and e["ativo"]["tipo"] == t and e["ativo"]["dia"] == e["dia"] else 0)
             for t in NOMES}
    estudo = [b for b in e["blocos"] if b["tipo"] in NOMES]
    devido = {t: sum(_seg(b["fim"]) - _seg(b["ini"]) for b in estudo if b["tipo"] == t and b["estado"] == "feito") for t in NOMES}
    meta = sum(e["metas"].values())

    def cobrar(chave: str, nivel: str, texto: str, *acoes: dict, empurrar: str = "") -> None:
        saida.append({"chave": chave, "nivel": nivel, "texto": texto, "acoes": list(acoes), "empurrar": empurrar})

    atual = next((b for b in estudo if b["estado"] == "agora"), None)
    if atual and not e["ativo"]:
        ini, tipo = _seg(atual["ini"]), atual["tipo"]
        comecou = any(x["fim"] - meia_noite > ini for x in sessoes if x["fim"])
        adiantado = feito[tipo] >= devido[tipo] + _seg(atual["fim"]) - ini
        if s - ini >= ESPERA_COBRANCA and not comecou and not adiantado:
            cobrar(f"comecar:{e['dia']}:{atual['ini']}", "agora",
                   f"{atual['nome']} começou às {atual['ini']} e o cronômetro está parado. Ainda dá tempo: o bloco vai até {atual['fim']}.",
                   _acao("comecar", "Começar agora", tipo), _acao("folga", "Hoje não dá: marcar folga"),
                   empurrar="Hora de começar")
    if estudo and all(b["estado"] == "feito" for b in estudo) and not e["fechamento"]:
        cobrar(f"fechar:{e['dia']}", "agora",
               f"Os blocos de hoje acabaram: {duracao(sum(feito.values()))} de {duracao(meta)}. "
               "Feche o dia: o que fez, onde travou e o primeiro passo de amanhã.",
               _acao("fechar", "Fechar o dia", e["dia"]), empurrar="Feche o dia")

    atraso = sum(max(0, devido[t] - feito[t]) for t in NOMES)
    seguinte = next((b for b in estudo if b["estado"] == "depois"), None)
    if atraso >= 3600 and seguinte and not saida and not e["ativo"]:
        cobrar("atraso", "atencao",
               f"Dos blocos de escrita e leitura que já passaram, faltam {duracao(atraso)} de {duracao(sum(devido.values()))}. "
               f"Não tente compensar tudo: faça inteiro o próximo bloco, {seguinte['nome']}, às {seguinte['ini']}.")

    for v in e["vencidas"][:3]:
        dias = _entre(v["prazo"], e["dia"])
        cobrar(f"vencida:{v['id']}", "atencao",
               f"“{v['nome']}” venceu em {_br(v['prazo'])}, há {dias} dia{'s' if dias > 1 else ''}. "
               "Terminou? Marque. Não terminou? Escolha a data nova.",
               _acao("concluir", "Já terminei", v["id"]), _acao("mudar", "Mudar a data", v["id"]))
    perto = [p for p in e["datas"] if not p["concluido"] and e["dia"] <= p["prazo"] <= _somar(e["dia"], AVISAR_PRAZO)
             and (p["inicio"] <= e["dia"] or p["inicio"] == p["prazo"])]
    for p in perto[:3]:
        dias = _entre(e["dia"], p["prazo"])
        quando = ("hoje", "amanhã")[dias] if dias < 2 else f"em {dias} dias"
        cobrar(f"prazo:{p['id']}", "atencao" if dias < 2 else "lembrete",
               f"{quando.capitalize()}: {p['nome']} ({_br(p['prazo'])})." if p["inicio"] == p["prazo"]
               else f"“{p['nome']}” termina {quando} ({_br(p['prazo'])}).", _acao("concluir", "Já terminei", p["id"]))

    pal = e["palavras"]
    if (e["na_rotina"] and not e["folga"] and pal and pal["parados"] >= DIAS_SEM_PALAVRA and pal["contado_em"] >= _somar(e["dia"], -1)):
        cobrar("palavras", "atencao",
               f"Há {pal['parados']} dias de rotina sem palavra nova no texto. Escreveu no Overleaf? Guarde o ZIP em "
               "Notas/Tese/Overleaf. Não escreveu? Comece respondendo a uma pergunta só.",
               _acao("escrever", "Ver as perguntas"))

    ant = e["anterior"]
    if ant and not sessoes and e["na_rotina"] and not ant["fechado"]:
        quando = "Ontem" if ant["dia"] == _somar(e["dia"], -1) else f"O dia {_br(ant['dia'])}"
        cobrar(f"anterior:{ant['dia']}", "lembrete",
               f"{quando} ficou sem fechamento, com {duracao(ant['escrita'] + ant['leitura'])} de {duracao(meta)}. "
               "Anote onde travou, para não repetir hoje.", _acao("fechar", "Fechar esse dia", ant["dia"]))
    ordem = {"agora": 0, "atencao": 1, "lembrete": 2}
    return sorted(saida, key=lambda c: ordem[c["nivel"]])


# ---------------------------------------------------------------- calendário

def calendario(db: Path, mes: str, agora: datetime | None = None, painel_js: Path = PAINEL_JS) -> dict:
    """Semanas do mês (segunda a domingo), com o que foi feito e as datas de cada dia."""
    agora = agora or datetime.now()
    plano = ler_plano(painel_js)
    if not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", mes or ""):
        raise ValueError("Mês inválido.")
    primeiro = date.fromisoformat(f"{mes}-01")
    ultimo = (primeiro + timedelta(days=32)).replace(day=1) - timedelta(days=1)
    ini, fim = primeiro - timedelta(days=primeiro.weekday()), ultimo + timedelta(days=6 - ultimo.weekday())
    with banco(db) as con:
        _encerrar_vencidos(con, agora)
        etapas = _etapas(con, plano)
        foco = _foco(con, ini.isoformat(), fim.isoformat())
        folgas = {r["dia"] for r in con.execute("SELECT dia FROM rotina_dia WHERE folga = 1")}
    dias = []
    for i in range((fim - ini).days + 1):
        d = (ini + timedelta(days=i)).isoformat()
        datas = [{"id": e["id"], "nome": e["nome"], "concluido": e["concluido"], "tipo": "prazo"} for e in etapas if e["prazo"] == d]
        datas += [{"id": e["id"], "nome": e["nome"], "concluido": e["concluido"], "tipo": "inicio"}
                  for e in etapas if e["inicio"] == d and e["prazo"] != d]
        dias.append({"dia": d, "numero": int(d[8:]), "do_mes": d[:7] == mes, "hoje": d == agora.date().isoformat(),
                     "na_rotina": _na_rotina(d, plano), "folga": d in folgas,
                     **foco.get(d, dict.fromkeys(NOMES, 0)), "datas": datas})
    return {"mes": mes, "meta": sum(plano["metas"].values()), "semanas": [dias[i:i + 7] for i in range(0, len(dias), 7)]}


# ---------------------------------------------------------------- o plano dentro da conversa com o Tutor

def contexto_para_o_tutor(e: dict) -> str:
    """O dia em texto, para o modelo responder sobre o plano sem inventar data nem número."""
    def faixa(x: dict) -> str:
        return f"{x['nome']} ({_br(x['inicio'])} a {_br(x['prazo'])})"

    def tempo(d: dict) -> str:
        return f"{_br(d['dia'])[:5]} " + ("folga" if d["folga"] else duracao(d["escrita"] + d["leitura"]))

    futuras = [faixa(x) for x in e["datas"] if not x["concluido"] and x["inicio"] > e["dia"]][:6]
    vencidas = [f"{x['nome']} (prazo {_br(x['prazo'])})" for x in e["vencidas"]]
    blocos = [f"{b['ini']} a {b['fim']} {b['nome']}" + (" (agora)" if b["estado"] == "agora" else "") for b in e["blocos"]]
    feito = [f"{NOMES[t].lower()} {duracao(e['foco'][t])} de {duracao(e['metas'][t])}" for t in NOMES]
    linhas = [
        f"Agora: {e['dia_semana']}, {_br(e['dia'])}, {e['agora'][11:16]}.",
        f"Qualificação: {_br(e['qualificacao']['data'])}, data fixa. Faltam {e['qualificacao']['faltam']} dias.",
        "Etapa da vez: " + (f"{faixa(e['etapa'])}. {e['etapa'].get('obs') or ''}".strip() if e["etapa"] else "nenhuma."),
        f"Próximas etapas: {'; '.join(futuras) or 'nenhuma'}.",
        f"Vencidas sem conclusão: {'; '.join(vencidas) or 'nenhuma'}.",
        f"Blocos de hoje: {'; '.join(blocos) or 'nenhum'}.",
        f"Feito hoje: {'; '.join(feito)}.",
        f"Últimos sete dias: {'; '.join(tempo(d) for d in e['semana'])}.",
    ]
    if e["palavras"]:
        linhas.append(f"Palavras no texto: {e['palavras']['total']}; nesta semana: {e['palavras']['semana']}.")
    if e["primeiro_passo"]:
        linhas.append(f"Primeiro passo que ele deixou anotado: {e['primeiro_passo']}")
    if e["cobrancas"]:
        linhas.append("Pendências conferidas pelo código: " + " ".join(c["texto"] for c in e["cobrancas"]))
    return "\n".join(f"- {x}" for x in linhas)


def datas_fora_do_plano(resposta: str, contexto: str) -> list[str]:
    """Datas que o modelo citou e que não estão no plano: o Romulo é avisado para não seguir data inventada."""
    padrao = r"(?<!\d)((?:0[1-9]|[12]\d|3[01])/(?:0[1-9]|1[0-2]))(?:/\d{4})?(?!\d)"
    conhecidas = set(re.findall(padrao, contexto))
    return sorted({m.group(0) for m in re.finditer(padrao, resposta) if m.group(1) not in conhecidas})
