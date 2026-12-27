# -*- coding: utf-8 -*-
"""Ferramentas determinísticas de auditoria, ABNT e ponte IoT/API para a tese."""

import re
import sys
import time
from datetime import date
from pathlib import Path

import checagens_texto as ct
from config import VAULT_DIR

sys.path.append(str(Path(__file__).resolve().parent.parent / "painel_local"))
from contar_escrita import capitulos_overleaf, titulo_combina  # noqa: E402

FONTES_DIR = VAULT_DIR / "Fontes"
FICHAMENTOS_DIR = VAULT_DIR / "Fichamentos"
TESE_DIR = VAULT_DIR / "Notas" / "Tese"
NOTAS_DIR = VAULT_DIR / "Notas"

RE_NAO_CITAR = re.compile(r"\*\*Uso recomendado:\*\*\s*não citar", re.IGNORECASE)
_CACHE_FONTES: dict = {"chave": None, "ts": 0.0, "dados": None}
_CACHE_TTL_SEG = 30.0


def _extrair_campo_yaml(texto: str, campo: str) -> str:
    m = re.search(rf"^{campo}:\s*\"?([^\r\n\"]+)\"?", texto, flags=re.MULTILINE)
    return m.group(1).strip() if m else ""


def carregar_fontes() -> dict[str, dict]:
    """Lê todas as notas em Fontes/ e indexa por código (ex.: '51', 'S2', 'N33'), com cache leve."""
    if not FONTES_DIR.exists():
        return {}

    agora = time.monotonic()
    try:
        chave = (str(FONTES_DIR), FONTES_DIR.stat().st_mtime_ns)
    except OSError:
        chave = (str(FONTES_DIR), 0)

    if (
        _CACHE_FONTES["dados"] is not None
        and _CACHE_FONTES["chave"] == chave
        and (agora - _CACHE_FONTES["ts"]) < _CACHE_TTL_SEG
    ):
        return _CACHE_FONTES["dados"]

    fontes: dict[str, dict] = {}
    for arq in sorted(FONTES_DIR.glob("*.md")):
        txt = arq.read_text(encoding="utf-8", errors="replace")
        codigo = _extrair_campo_yaml(txt, "codigo")
        if not codigo:
            continue

        ano = _extrair_campo_yaml(txt, "ano")
        nucleo = _extrair_campo_yaml(txt, "nucleo")
        status = _extrair_campo_yaml(txt, "status")
        titulo = _extrair_campo_yaml(txt, "titulo")

        # Referência ABNT (bloco > após ## Referência (ABNT))
        abnt = ""
        m_abnt = re.search(
            r"##\s*Referência\s*\(ABNT\)\s*\r?\n+>\s*(.+)",
            txt,
            flags=re.IGNORECASE,
        )
        if m_abnt:
            abnt = m_abnt.group(1).strip()

        # Procedência: ✔️, 🟡, ⚠️, ❌
        procedencia = "⚠️"
        m_proc = re.search(r"\*Procedência:\*\s*([^\r\n]+)", txt)
        if m_proc:
            linha = m_proc.group(1)
            for marca in ("✔️", "🟡", "⚠️", "❌"):
                if marca in linha:
                    procedencia = marca
                    break

        tem_fichamento = "[[Fichamentos/" in txt or status == "fichamento concluido"
        pdf_rel = ""
        m_pdf = re.search(r"\*\*PDF:\*\*\s*\[\[([^\]]+)\]\]", txt)
        if m_pdf:
            pdf_rel = m_pdf.group(1).strip().replace("\\", "/")

        fontes[codigo.upper()] = {
            "codigo": codigo,
            "ano": ano,
            "nucleo": nucleo,
            "status": status,
            "titulo": titulo,
            "abnt": abnt,
            "procedencia": procedencia,
            "tem_fichamento": tem_fichamento,
            "pdf_rel": pdf_rel,
            "arquivo": arq.name,
        }
    # O fichamento manda não citar (#30: a lista de referências dele não confere): a checagem avisa e não sugere.
    for arq in FICHAMENTOS_DIR.glob("*.md") if FICHAMENTOS_DIR.exists() else ():
        fonte = fontes.get(arq.name.split(" ", 1)[0].upper())
        if fonte and RE_NAO_CITAR.search(arq.read_text(encoding="utf-8", errors="replace")):
            fonte["nao_citar"] = True
    _CACHE_FONTES["chave"] = chave
    _CACHE_FONTES["ts"] = agora
    _CACHE_FONTES["dados"] = fontes
    return fontes


def mapear_pdfs_para_fontes() -> dict[str, dict]:
    """Retorna mapa de nome_arquivo_pdf (lowercase) -> metadados da fonte."""
    fontes = carregar_fontes()
    mapa: dict[str, dict] = {}
    for f in fontes.values():
        if f.get("pdf_rel"):
            nome = Path(f["pdf_rel"]).name.lower()
            mapa[nome] = f
    return mapa


def listar_capitulos() -> list[dict]:
    """Seções .md de Notas/Tese e capítulos dos projetos do Overleaf (só leitura)."""
    if not TESE_DIR.exists():
        return []
    caps = []
    for c in capitulos_overleaf(TESE_DIR):
        caps.append(
            {
                "arquivo": c["nome"],
                "titulo": c["nome"],
                "status": f"Overleaf, cópia de {date.fromisoformat(c['copia']):%d/%m/%Y}",
                "caracteres": len(c["texto"]),
                "palavras": c["palavras"],
            }
        )
    for p in sorted(TESE_DIR.glob("*.md")):
        txt = p.read_text(encoding="utf-8", errors="replace")
        caps.append(
            {
                "arquivo": p.name,
                "titulo": p.stem,
                "status": _extrair_campo_yaml(txt, "status"),
                "caracteres": len(txt),
                "palavras": len(txt.split()),
            }
        )
    return caps


def ler_capitulo(nome_arquivo: str) -> str:
    for c in capitulos_overleaf(TESE_DIR):
        if c["nome"] == nome_arquivo:
            return c["texto"]
    p = TESE_DIR / nome_arquivo
    if Path(nome_arquivo).name != nome_arquivo or not p.is_file():
        raise FileNotFoundError(f"Capítulo não encontrado: {nome_arquivo}")
    return p.read_text(encoding="utf-8", errors="replace")


def obras_citadas(capitulo: str) -> list[dict]:
    """Obras (autores, ano, título) citadas no capítulo do Overleaf; se não for um deles, as de todos.
    Seção .md não tem .bib: lista vazia."""
    if capitulo.endswith(".md"):
        return []
    caps = capitulos_overleaf(TESE_DIR)
    return [o for c in [c for c in caps if c["nome"] == capitulo] or caps for o in c["citacoes"]]


def _chave_titulo(titulo: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", ct._sem_acento(titulo or "").lower()).strip()


def localizar_referencia(cit: dict, fontes: dict[str, dict]) -> tuple[dict | None, str]:
    """(fonte do acervo, alerta) de uma entrada do .bib: título primeiro; depois primeiro autor e ano."""
    rotulo = f"{(cit['autores'] or ['?'])[0]} ({cit['ano']}) [{cit['chave']}]"
    alvo = _chave_titulo(cit["titulo"])
    if len(alvo) >= 15:
        for f in fontes.values():
            titulo = _chave_titulo(f["titulo"])
            if len(titulo) >= 15 and (titulo.startswith(alvo) or alvo.startswith(titulo)):
                difere = f["ano"][:4].isdigit() and f["ano"][:4] != cit["ano"]
                return f, f"{rotulo}: no acervo, #{f['codigo']} é de {f['ano']}; confira o ano." if difere else ""
    autor = ct._sem_acento((cit["autores"] or [""])[0]).upper()
    candidatas = [f for f in fontes.values() if autor and f["ano"][:4] == cit["ano"]
                  and ct._sem_acento(re.split(r"[,;]", f["abnt"])[0]).upper().strip() == autor]
    if not candidatas:
        return None, f"{rotulo}: não achei esta obra em Fontes/; fica NÃO CONFIRMADO."
    codigos = ", ".join("#" + f["codigo"] for f in candidatas)
    if len(candidatas) > 1:
        return None, f"{rotulo}: mais de uma obra com o mesmo autor e ano ({codigos}); confira qual foi citada."
    # Autor e ano iguais não bastam (Kim, 2018 existe em cistite felina e em usinagem): só liga se os títulos se parecem.
    if cit["titulo"] and titulo_combina(cit["titulo"], candidatas[0]):
        return candidatas[0], f"{rotulo}: autor e ano batem com {codigos}, e o título é parecido; confira se é a mesma obra."
    return None, f"{rotulo}: autor e ano batem com {codigos}, mas o título é outro; se for a mesma obra, corrija o título no .bib."


def auditar_tese() -> dict:
    """Executa auditoria determinística de citações, procedência e regras do cofre."""
    fontes = carregar_fontes()
    overleaf = {c["nome"]: c for c in capitulos_overleaf(TESE_DIR)}
    capitulos = listar_capitulos()

    codigos_citados_geral: set[str] = set()
    relatorio_caps = []

    # Padrão para códigos como #51, #S2, #N33
    re_codigo = re.compile(r"#([SNM]?\d+)\b", flags=re.IGNORECASE)

    for cap in capitulos:
        do_overleaf = overleaf.get(cap["arquivo"])
        txt = do_overleaf["texto"] if do_overleaf else ler_capitulo(cap["arquivo"])
        codigos = set(c.upper() for c in re_codigo.findall(txt))
        alertas = []
        if do_overleaf:
            if do_overleaf["sem_referencia"]:
                alertas.append("Citações sem entrada no arquivo .bib: " + ", ".join(do_overleaf["sem_referencia"]))
            for cit in do_overleaf["citacoes"]:
                fonte, alerta = localizar_referencia(cit, fontes)
                if fonte:
                    codigos.add(fonte["codigo"].upper())
                if alerta:
                    alertas.append(alerta)
        codigos = sorted(codigos)
        codigos_citados_geral.update(codigos)

        pendentes_ref = []
        ausentes_acervo = []

        for c in codigos:
            f = fontes.get(c)
            if not f:
                ausentes_acervo.append(c)
            elif f["procedencia"] != "✔️":
                pendentes_ref.append({"codigo": c, "procedencia": f["procedencia"], "arquivo": f["arquivo"]})

        if ausentes_acervo:
            alertas.append(f"Códigos citados sem nota em Fontes/: {', '.join('#' + x for x in ausentes_acervo)}")
        if pendentes_ref:
            lista = ", ".join(f"#{x['codigo']} ({x['procedencia']})" for x in pendentes_ref)
            alertas.append(f"Referências não confirmadas (✔️): {lista}")

        nao_conf = len(re.findall(r"NÃO CONFIRMADO", txt, flags=re.IGNORECASE))
        if nao_conf:
            alertas.append(f"{nao_conf} ocorrência(s) de 'NÃO CONFIRMADO'.")

        menciona_nucleo = bool(re.search(r"Núcleo\s*[12]", txt, flags=re.IGNORECASE))
        tem_ressalva = bool(re.search(r"propost[ao]|não foi formulada|não declarado", txt, flags=re.IGNORECASE))
        if menciona_nucleo and not tem_ressalva:
            alertas.append("Cita Núcleo 1/2 sem ressalva explícita de que o agrupamento é proposto na tese.")

        relatorio_caps.append(
            {
                "arquivo": cap["arquivo"],
                "palavras": cap["palavras"],
                "codigos_citados": codigos,
                "alertas": alertas,
                "ok": len(alertas) == 0,
            }
        )

    # Gerar lista ABNT ordenada apenas das fontes efetivamente citadas
    abnt_prontas = []
    abnt_pendentes = []
    for c in sorted(codigos_citados_geral):
        f = fontes.get(c)
        if not f:
            abnt_pendentes.append({"codigo": c, "motivo": "Não encontrada em Fontes/", "abnt": ""})
            continue
        item = {
            "codigo": c,
            "procedencia": f["procedencia"],
            "abnt": f["abnt"] or f"[SEM ABNT] {f['titulo']}",
        }
        if f["procedencia"] == "✔️" and f["abnt"]:
            abnt_prontas.append(item)
        else:
            abnt_pendentes.append(item)

    abnt_prontas.sort(key=lambda x: x["abnt"].upper())

    return {
        "total_fontes_cofre": len(fontes),
        "total_capitulos": len(capitulos),
        "capitulos": relatorio_caps,
        "abnt_prontas": abnt_prontas,
        "abnt_pendentes": abnt_pendentes,
    }


def gerar_ponte_iot_api() -> dict:
    """Cruza notas dos projetos práticos (IoT e API) com fontes tecnológicas do Núcleo 2."""
    fontes = carregar_fontes()
    codigos_tech = ["1", "2", "4", "5", "6", "14", "57", "S6"]
    artigos_tech = []
    for c in codigos_tech:
        f = fontes.get(c.upper())
        if f:
            artigos_tech.append(
                {
                    "codigo": f["codigo"],
                    "ano": f["ano"],
                    "titulo": f["titulo"],
                    "procedencia": f["procedencia"],
                    "fichado": f["tem_fichamento"],
                }
            )

    nota_iot = NOTAS_DIR / "Projeto IoT — caixa de areia e fonte de água.md"
    nota_api = NOTAS_DIR / "Projeto API de diagnóstico — onde fica o código.md"

    resumo_iot = ""
    if nota_iot.exists():
        linhas = nota_iot.read_text(encoding="utf-8", errors="replace").splitlines()
        resumo_iot = "\n".join(linhas[:35])

    resumo_api = ""
    if nota_api.exists():
        linhas = nota_api.read_text(encoding="utf-8", errors="replace").splitlines()
        resumo_api = "\n".join(linhas[:25])

    return {
        "artigos_tecnologicos": artigos_tech,
        "projeto_iot_resumo": resumo_iot,
        "projeto_api_resumo": resumo_api,
    }
