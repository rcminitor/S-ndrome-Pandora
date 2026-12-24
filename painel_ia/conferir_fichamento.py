# -*- coding: utf-8 -*-
"""Confere um fichamento (ou um trecho da tese) contra o texto do PDF de origem.

Regra do cofre: nada de citação, página ou número sem confirmação no original.
Este módulo confere, sem modelo e sem GPU:
- cada citação direta ("...") está no PDF, na página citada;
- cada número de uma linha com página (765, 7,89, 28%) aparece naquela página;
- a correspondência entre página impressa e página do PDF (declarada no fichamento
  ou deduzida das citações).

Só aponta. Quem decide e corrige o fichamento é o Romulo.
As seções de leitura própria (Minha leitura, Onde entra na tese, pendências) ficam de fora,
porque não são afirmação do autor.
"""
from __future__ import annotations

import logging
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

# Seções que não são afirmação do autor do artigo (leitura dele, planejamento, pendências).
SECOES_IGNORADAS = re.compile(
    r"minha leitura|interpreta[çc][ãa]o|onde entra|uso na tese|a conferir|pend[êe]ncia|lacunas|"
    r"fontes citadas|preciso buscar|liga[çc][õo]es",
    re.IGNORECASE,
)
# Página: "p. 236", "pp. 241–242", "p. 2, 6", "p. 18–19".
RE_PAGINA = re.compile(
    r"\bpp?\.\s*(\d{1,4}(?:\s*[–—-]\s*\d{1,4})?(?:\s*(?:,|e)\s*\d{1,4}(?:\s*[–—-]\s*\d{1,4})?)*)"
)
# Citação direta: aspas retas ou curvas, com pelo menos 20 caracteres.
RE_CITACAO = re.compile(r"[\"“]([^\"“”]{20,})[\"”]")
# Número: 765, 7,89, 3.5, 28%, 0,9–14,1 (cada ponta é um número).
RE_NUMERO = re.compile(r"(?<![\w.,/#])(\d+(?:[.,]\d+)?)(\s?%)?(?![\w/])")
RE_DATA = re.compile(r"\b\d{1,2}/\d{1,2}/\d{2,4}\b")
RE_OFFSET = re.compile(
    r"p[áa]gina\s+impressa\s*(?:\([^)]*\))?\s*\**\s*=\s*\**\s*p[áa]gina\s+do\s+PDF"
    r"(?:\s*(?:([+\-−])\s*(\d+)|menos\s+(\d+)|mais\s+(\d+)))?",
    re.IGNORECASE,
)
RE_OFFSET_IGUAL = re.compile(r"p[áa]gina\s+do\s+PDF\s*\**\s*=\s*\**\s*p[áa]gina\s+impressa", re.IGNORECASE)
RE_PDF_LINK = re.compile(r"\*\*PDF:\*\*\s*\[\[([^\]|]+\.pdf)(?:\|[^\]]*)?\]\]", re.IGNORECASE)

PALAVRAS_MIN_FRAGMENTO = 3

PALAVRAS_PT = {"de", "que", "não", "para", "com", "uma", "os", "das", "dos", "são", "pelo", "pela", "foi", "em", "na", "no"}
PALAVRAS_EN = {"the", "of", "and", "to", "in", "that", "with", "for", "was", "were", "is", "are", "by", "this"}


@dataclass
class Item:
    tipo: str            # "citacao" ou "numero"
    texto: str           # o que foi conferido
    linha: int           # linha do fichamento (1 = primeira)
    paginas: list[int]   # páginas citadas (impressas)
    contexto: str = ""   # a linha inteira, encurtada


@dataclass
class Resultado:
    item: Item
    situacao: str        # confere | parecido | outra_pagina | nao_encontrado | fora_do_pdf
    paginas_achadas: list[int] = field(default_factory=list)  # impressas
    detalhe: str = ""


# ---------------------------------------------------------------- texto e páginas

def normalizar(texto: str) -> str:
    """Minúsculas, ligaduras desfeitas, hifenização de fim de linha juntada, só letras e números."""
    t = unicodedata.normalize("NFKC", texto or "")
    t = re.sub(r"(\w)[-­]\s*\n\s*(\w)", r"\1\2", t)
    t = t.replace("­", "").lower()
    t = re.sub(r"[^\w]+", " ", t)
    return " ".join(t.split())


def expandir_paginas(trecho: str) -> list[int]:
    """'241–242' -> [241, 242]; '2, 6' -> [2, 6]. Intervalo grande demais é descartado."""
    paginas: list[int] = []
    for parte in re.split(r"\s*(?:,|\be\b)\s*", trecho):
        m = re.match(r"(\d+)(?:\s*[–—-]\s*(\d+))?", parte.strip())
        if not m:
            continue
        ini = int(m.group(1))
        fim = int(m.group(2)) if m.group(2) else ini
        if fim < ini or fim - ini > 30:
            fim = ini
        paginas.extend(range(ini, fim + 1))
    return sorted(set(paginas))


def deslocamento_declarado(texto: str) -> int | None:
    """Lê do cabeçalho 'página impressa = página do PDF + N'. None se não estiver declarado."""
    m = RE_OFFSET.search(texto or "")
    if m:
        if m.group(2):
            n = int(m.group(2))
            return -n if m.group(1) in "-−" else n
        if m.group(3):
            return -int(m.group(3))
        if m.group(4):
            return int(m.group(4))
        return 0
    if RE_OFFSET_IGUAL.search(texto or ""):
        return 0
    return None


def caminho_pdf(texto: str) -> str:
    """Caminho do PDF no cofre, tirado do link **PDF:** [[...]] do fichamento."""
    m = RE_PDF_LINK.search(texto or "")
    return m.group(1).strip().replace("\\", "/") if m else ""


# ---------------------------------------------------------------- itens a conferir

def _celulas(linha: str) -> list[str]:
    return [c.strip() for c in linha.strip().strip("|").split("|")]


def extrair_itens(texto: str) -> list[Item]:
    """Citações diretas e números com página, fora das seções de leitura própria."""
    itens: list[Item] = []
    linhas = (texto or "").splitlines()
    ignorar = False
    em_frontmatter = bool(linhas and linhas[0].strip() == "---")
    pagina_callout: list[int] = []
    em_callout_quote = False
    em_callout_nota = False
    coluna_pagina: int | None = None

    for n, linha in enumerate(linhas, start=1):
        bruta = linha.rstrip()
        if em_frontmatter:
            if n > 1 and bruta.strip() == "---":
                em_frontmatter = False
            continue

        titulo = re.match(r"^#{1,6}\s+(.*)", bruta)
        if titulo:
            ignorar = bool(SECOES_IGNORADAS.search(titulo.group(1)))
            coluna_pagina, em_callout_quote, em_callout_nota = None, False, False
            continue
        if ignorar:
            continue

        # Blocos de citação do Obsidian: > [!quote] p. 241 — título
        callout = re.match(r"^>\s*\[!(\w+)\][-+]?\s*(.*)", bruta)
        if callout:
            tipo = callout.group(1).lower()
            em_callout_quote = tipo in ("quote", "cite")
            em_callout_nota = tipo in ("note", "warning", "info", "tip", "abstract", "todo") and bool(
                re.search(r"interpreta|minha|regra", callout.group(2), re.IGNORECASE))
            m = RE_PAGINA.search(callout.group(2))
            pagina_callout = expandir_paginas(m.group(1)) if m else []
            continue
        if not bruta.startswith(">"):
            em_callout_quote = em_callout_nota = False
            pagina_callout = []
        if em_callout_nota:
            continue

        # Tabela com coluna "Página"
        if bruta.lstrip().startswith("|"):
            celulas = _celulas(bruta)
            if all(re.fullmatch(r":?-{2,}:?", c) for c in celulas if c):
                continue
            if coluna_pagina is None and any(re.match(r"p[áa]g", c, re.IGNORECASE) for c in celulas):
                coluna_pagina = next(i for i, c in enumerate(celulas) if re.match(r"p[áa]g", c, re.IGNORECASE))
                continue
            if coluna_pagina is not None and coluna_pagina < len(celulas):
                cel = celulas[coluna_pagina]
                m = RE_PAGINA.search(cel)
                paginas = expandir_paginas(m.group(1) if m else cel)
                resto = " | ".join(c for i, c in enumerate(celulas) if i != coluna_pagina)
                itens.extend(_itens_da_linha(resto, n, paginas, bruta))
                continue
        else:
            coluna_pagina = None

        conteudo = bruta.lstrip("> ").strip() if bruta.startswith(">") else bruta
        paginas: list[int] = []
        for m in RE_PAGINA.finditer(conteudo):
            paginas.extend(expandir_paginas(m.group(1)))
        if not paginas and em_callout_quote:
            paginas = list(pagina_callout)
        if bruta.startswith(">") and not em_callout_quote and not paginas:
            continue  # referência ABNT e outros blocos sem página
        if paginas:
            itens.extend(_itens_da_linha(conteudo, n, sorted(set(paginas)), bruta, so_citacao=em_callout_quote))
    return itens


def _e_ano(valor: str) -> bool:
    return bool(re.fullmatch(r"(19|20)\d{2}", valor))


def _itens_da_linha(conteudo: str, n: int, paginas: list[int], bruta: str, so_citacao: bool = False) -> list[Item]:
    itens: list[Item] = []
    contexto = bruta.strip()[:160]
    citacoes = list(RE_CITACAO.finditer(conteudo))
    for m in citacoes:
        itens.append(Item("citacao", m.group(1).strip(), n, paginas, contexto))
    if so_citacao and not citacoes:
        texto = conteudo.strip().strip('"“”')
        if len(texto) >= 20:
            itens.append(Item("citacao", texto, n, paginas, contexto))
        return itens
    if so_citacao:
        return itens
    # Números: fora das citações, das referências de página, de datas e de anos.
    sem = RE_CITACAO.sub(" ", conteudo)
    sem = RE_PAGINA.sub(" ", sem)
    sem = RE_DATA.sub(" ", sem)
    sem = re.sub(r"\b(doi:?\s*|https?://\S+|10\.\d{4,}/)\S*", " ", sem, flags=re.IGNORECASE)
    sem = re.sub(r"\b(IC|CI)\s*95\s*%", " ", sem)
    sem = re.sub(r"#\s*[SN]?\d+|\b[SN]\d+\b|\[\d+\]|\b(Tabela|Table|Fig\.?|Figura|Figure|n[íi]vel|ref\.?)\s*\d+",
                 " ", sem, flags=re.IGNORECASE)
    vistos = set()
    for m in RE_NUMERO.finditer(sem):
        valor, pct = m.group(1), bool(m.group(2))
        if _e_ano(valor):
            continue
        if not pct and re.fullmatch(r"\d", valor):
            continue  # 1 a 9 por extenso no artigo ("three studies"): conferir gera ruído
        chave = valor + ("%" if pct else "")
        if chave in vistos:
            continue
        vistos.add(chave)
        itens.append(Item("numero", chave, n, paginas, contexto))
    return itens


# ---------------------------------------------------------------- conferência

def _fragmentos(citacao: str) -> list[str]:
    partes = re.split(r"…|\.\.\.|\[\s*\.\.\.\s*\]|\[…\]", citacao)
    frags = [normalizar(p) for p in partes]
    return [f for f in frags if len(f.split()) >= PALAVRAS_MIN_FRAGMENTO]


def _shingles(texto: str, k: int = 3) -> set[tuple[str, ...]]:
    palavras = texto.split()
    return {tuple(palavras[i:i + k]) for i in range(max(0, len(palavras) - k + 1))}


def _semelhanca(fragmento: str, pagina: str) -> float:
    """Fração dos trios de palavras da citação que existem na página (tolera erro de extração)."""
    a = _shingles(fragmento)
    if not a:
        return 0.0
    return len(a & _shingles(pagina)) / len(a)


def _numero_na_pagina(valor: str, pagina_bruta: str) -> bool:
    base = valor.rstrip("%").strip()
    variantes = {base, base.replace(",", "."), base.replace(".", ",")}
    for v in variantes:
        if re.search(rf"(?<![\d.,]){re.escape(v)}(?![\d]|[.,]\d)", pagina_bruta):
            return True
    return False


def _cabe_entre(fragmento: str, pag_a: str, pag_b: str) -> bool:
    """O fragmento está na página A, na B, ou começa no fim da A e termina na B."""
    if fragmento in pag_a or fragmento in pag_b:
        return True
    palavras = fragmento.split()
    for k in range(2, len(palavras) - 1):  # cada parte com pelo menos 2 palavras
        if " ".join(palavras[:k]) in pag_a and " ".join(palavras[k:]) in pag_b:
            return True
    return False


def _onde_esta_citacao(frags: list[str], paginas_norm: dict[int, str]) -> tuple[list[int], float]:
    """Páginas do PDF que têm a citação (exata) ou a melhor semelhança, se não houver exata."""
    exatas = [p for p, t in paginas_norm.items() if all(f in t for f in frags)]
    if exatas:
        return exatas, 1.0
    # Citação que passa de uma página para a outra (com cabeçalho e rodapé no meio)
    ordem = sorted(paginas_norm)
    for a, b in zip(ordem, ordem[1:]):
        if b == a + 1 and all(_cabe_entre(f, paginas_norm[a], paginas_norm[b]) for f in frags):
            return [a, b], 1.0
    melhor, melhor_p = 0.0, []
    for p, t in paginas_norm.items():
        s = min(_semelhanca(f, t) for f in frags)
        if s > melhor:
            melhor, melhor_p = s, [p]
    return melhor_p, melhor


def idioma(texto: str) -> str:
    """'pt', 'en' ou '?' pelas palavras mais comuns de cada língua."""
    palavras = normalizar(texto).split()
    pt = sum(p in PALAVRAS_PT for p in palavras)
    en = sum(p in PALAVRAS_EN for p in palavras)
    if pt == en:
        return "?"
    return "pt" if pt > en else "en"


def deduzir_deslocamento(itens: list[Item], paginas_pdf: dict[int, str]) -> int | None:
    """Deduz 'página impressa - página do PDF' pelas citações diretas achadas numa só página."""
    norm = {p: normalizar(t) for p, t in paginas_pdf.items()}
    deltas = []
    for it in itens:
        if it.tipo != "citacao" or not it.paginas:
            continue
        frags = _fragmentos(it.texto)
        if not frags:
            continue
        achadas, sem = _onde_esta_citacao(frags, norm)
        if sem == 1.0 and len(achadas) == 1:
            deltas.append(it.paginas[0] - achadas[0])
    if not deltas:
        return None
    delta, votos = Counter(deltas).most_common(1)[0]
    return delta if votos >= max(1, len(deltas) * 0.6) else None


def conferir(itens: list[Item], paginas_pdf: dict[int, str], deslocamento: int,
             imagens_ocr: dict[int, str] | None = None) -> list[Resultado]:
    """Confere cada item. paginas_pdf: {página do PDF (1, 2, ...): texto}."""
    norm = {p: normalizar(t) for p, t in paginas_pdf.items()}
    imagens_ocr = imagens_ocr or {}
    idioma_pdf = idioma(" ".join(list(paginas_pdf.values())[:3]))
    resultados: list[Resultado] = []
    for it in itens:
        alvo_pdf = [p - deslocamento for p in it.paginas]
        if alvo_pdf and not any(p in paginas_pdf or (it.tipo == "numero" and p in imagens_ocr)
                                for p in alvo_pdf):
            resultados.append(Resultado(it, "fora_do_pdf", [], "a página citada não existe no PDF "
                                        "(confira a página ou a correspondência entre página impressa e do PDF)"))
            continue
        if it.tipo == "citacao":
            frags = _fragmentos(it.texto)
            if not frags:
                continue
            achadas, sem = _onde_esta_citacao(frags, norm)
            if sem < 0.85 and idioma_pdf == "en" and idioma(it.texto) == "pt":
                # Citação em português de artigo em inglês: só dá para conferir a tradução no original.
                resultados.append(Resultado(it, "traducao", [], "texto em português de artigo em inglês; "
                                            "confira a tradução no original (Portaria CAPES 494/2026, art. 29, II)"))
                continue
            impressas = [p + deslocamento for p in achadas]
            if sem >= 0.85 and set(achadas) & set(alvo_pdf):
                situacao = "confere" if sem == 1.0 else "parecido"
            elif sem >= 0.85:
                situacao = "outra_pagina"
            else:
                situacao, impressas = "nao_encontrado", []
            detalhe = "" if situacao == "confere" else (
                f"{round(sem * 100)}% das palavras batem; a diferença pode ser do PDF, como rodapé no meio "
                "da frase, ou da cópia: confira letra por letra" if situacao == "parecido" else "")
            resultados.append(Resultado(it, situacao, impressas, detalhe))
        else:
            if any(_numero_na_pagina(it.texto, paginas_pdf.get(p, "")) for p in alvo_pdf):
                resultados.append(Resultado(it, "confere", list(it.paginas)))
                continue
            em_imagens = [p + deslocamento for p in alvo_pdf
                          if _numero_na_pagina(it.texto, imagens_ocr.get(p, ""))]
            if em_imagens:
                resultados.append(Resultado(it, "confere", em_imagens,
                                            f"localizado em imagem por OCR na {_fmt_paginas(em_imagens)}"))
                continue
            outras = [p + deslocamento for p, t in sorted(paginas_pdf.items()) if _numero_na_pagina(it.texto, t)]
            if outras:
                resultados.append(Resultado(it, "outra_pagina", outras[:5]))
            else:
                resultados.append(Resultado(it, "nao_encontrado", [],
                                            "pode estar em figura ou ter sido calculado por você; confira no PDF"))
    return resultados


# ---------------------------------------------------------------- relatório

ROTULOS = {
    "nao_encontrado": "Não achei no PDF (fica NÃO CONFIRMADO até você conferir)",
    "fora_do_pdf": "Página que não existe no PDF",
    "outra_pagina": "Achei, mas em outra página",
    "parecido": "Citação quase igual (diferença pequena)",
    "traducao": "Trecho em português de artigo em inglês (confira a tradução)",
    "confere": "Confere com o PDF",
}
ORDEM = ("nao_encontrado", "fora_do_pdf", "outra_pagina", "parecido", "traducao", "confere")


def _fmt_paginas(paginas: list[int]) -> str:
    if not paginas:
        return "—"
    return "p. " + ", ".join(str(p) for p in paginas)


def resumo(resultados: list[Resultado]) -> dict[str, int]:
    contagem = Counter(r.situacao for r in resultados)
    return {s: contagem.get(s, 0) for s in ORDEM}


def relatorio(resultados: list[Resultado], deslocamento: int, origem_deslocamento: str,
              nome: str = "") -> str:
    """Texto simples para a tela: primeiro o que precisa de atenção."""
    cont = resumo(resultados)
    linhas = [f"Conferência do fichamento {nome}".strip(),
              f"{len(resultados)} itens conferidos: {cont['confere']} conferem, "
              f"{cont['parecido']} quase iguais, {cont['outra_pagina']} em outra página, "
              f"{cont['nao_encontrado'] + cont['fora_do_pdf']} não achados.",
              f"Página impressa = página do PDF {'+' if deslocamento >= 0 else '−'} {abs(deslocamento)} ({origem_deslocamento}).",
              "Só aponto. Quem decide e corrige o fichamento é você."]
    for situacao in ORDEM:
        grupo = [r for r in resultados if r.situacao == situacao]
        if not grupo:
            continue
        linhas += ["", f"{ROTULOS[situacao]} ({len(grupo)}):"]
        if situacao == "confere":
            linhas.append("- " + "; ".join(
                f"linha {r.item.linha} {_curto(r.item.texto)}" + (f" ({r.detalhe})" if r.detalhe else "")
                for r in grupo[:40])
                + (" ..." if len(grupo) > 40 else ""))
            continue
        for r in grupo:
            tipo = "citação" if r.item.tipo == "citacao" else "número"
            achado = f" → achei em {_fmt_paginas(r.paginas_achadas)}" if r.paginas_achadas and situacao != "parecido" else ""
            det = f" ({r.detalhe})" if r.detalhe else ""
            linhas.append(f"- linha {r.item.linha}, {tipo} {_curto(r.item.texto)}: "
                          f"você citou {_fmt_paginas(r.item.paginas)}{achado}{det}")
    return "\n".join(linhas)


def _curto(texto: str, limite: int = 70) -> str:
    t = " ".join(texto.split())
    return f"\"{t if len(t) <= limite else t[:limite].rsplit(' ', 1)[0] + '...'}\""


def _ler_imagens_para_numeros(itens: list[Item], paginas_pdf: dict[int, str],
                              deslocamento: int, pdf: Path) -> dict[int, str]:
    paginas_pendentes = set()
    for item in itens:
        if item.tipo != "numero":
            continue
        alvos = [pagina - deslocamento for pagina in item.paginas]
        if not any(_numero_na_pagina(item.texto, paginas_pdf.get(p, "")) for p in alvos):
            paginas_pendentes.update(p for p in alvos if p > 0)
    if not paginas_pendentes:
        return {}
    try:
        from ocr_pdf import ler_imagens_das_paginas
        return ler_imagens_das_paginas(pdf, paginas_pendentes)
    except (ImportError, OSError, RuntimeError):
        logging.getLogger(__name__).warning("OCR indisponível para a conferência do PDF", exc_info=True)
        return {}


def conferir_fichamento(texto_fichamento: str, paginas_pdf: dict[int, str], nome: str = "",
                        *, pdf: Path | None = None) -> dict:
    """Roda tudo: itens, correspondência de páginas, conferência e relatório."""
    itens = extrair_itens(texto_fichamento)
    declarado = deslocamento_declarado(texto_fichamento)
    deduzido = deduzir_deslocamento(itens, paginas_pdf)
    if declarado is not None:
        deslocamento, origem = declarado, "declarada no fichamento"
        if deduzido is not None and deduzido != declarado:
            origem += f"; as citações sugerem + {deduzido}, confira o cabeçalho"
    elif deduzido is not None:
        deslocamento, origem = deduzido, "deduzida das citações diretas"
    else:
        deslocamento, origem = 0, "não declarada; usei página impressa = página do PDF"
    imagens_ocr = _ler_imagens_para_numeros(itens, paginas_pdf, deslocamento, pdf) if pdf else {}
    resultados = conferir(itens, paginas_pdf, deslocamento, imagens_ocr)
    return {
        "deslocamento": deslocamento,
        "origem_deslocamento": origem,
        "resumo": resumo(resultados),
        "itens": [
            {"tipo": r.item.tipo, "texto": r.item.texto, "linha": r.item.linha,
             "paginas_citadas": r.item.paginas, "situacao": r.situacao,
             "paginas_achadas": r.paginas_achadas, "detalhe": r.detalhe}
            for r in resultados
        ],
        "relatorio": relatorio(resultados, deslocamento, origem, nome),
    }


def ler_paginas_pdf(caminho: Path) -> dict[int, str]:
    """Texto de cada página do PDF, pela mesma extração do indexador (pdftotext ou pypdf)."""
    from indexar import extrair_paginas_pdf  # import tardio: o resto do módulo não depende do indexador
    return {p: t for p, t in extrair_paginas_pdf(Path(caminho))}


# ---------------------------------------------------------------- dossiê para IA externa

SITUACOES_ERRO = ("nao_encontrado", "fora_do_pdf", "outra_pagina", "parecido", "traducao")


def contar_erros(resumo_conf: dict[str, int]) -> int:
    return sum(int(resumo_conf.get(s, 0)) for s in SITUACOES_ERRO)


def montar_dossie_correcao_ia(
    texto_fichamento: str,
    paginas_pdf: dict[int, str],
    nome: str,
    resultado_conferencia: dict,
    relatorio_portugues: str = "",
    pdf_nome: str = "",
    max_chars_paginas: int = 18000,
) -> dict:
    """Monta um dossiê completo de erros do fichamento + páginas do PDF para correção por IA externa."""
    deslocamento = int(resultado_conferencia.get("deslocamento", 0))
    itens_com_erro = [
        it for it in resultado_conferencia.get("itens", [])
        if it.get("situacao") in SITUACOES_ERRO
    ]

    paginas_pdf_alvo: set[int] = set()
    for it in itens_com_erro:
        for p_imp in it.get("paginas_citadas", []):
            p_fis = int(p_imp) - deslocamento
            if p_fis in paginas_pdf:
                paginas_pdf_alvo.add(p_fis)
        for p_imp in it.get("paginas_achadas", []):
            p_fis = int(p_imp) - deslocamento
            if p_fis in paginas_pdf:
                paginas_pdf_alvo.add(p_fis)

    if not paginas_pdf_alvo and paginas_pdf:
        paginas_pdf_alvo.update(sorted(paginas_pdf)[:3])

    blocos_pdf: list[str] = []
    paginas_incluidas: list[int] = []
    total_chars = 0
    for p_fis in sorted(paginas_pdf_alvo):
        txt = (paginas_pdf.get(p_fis) or "").strip()
        if not txt:
            continue
        p_imp = p_fis + deslocamento
        cab = f"### Página física {p_fis} do PDF (página impressa estimada: {p_imp})"
        bloco = f"{cab}\n{txt}"
        if total_chars + len(bloco) > max_chars_paginas and blocos_pdf:
            restante = max_chars_paginas - total_chars
            if restante > 400:
                blocos_pdf.append(bloco[:restante].rsplit(" ", 1)[0] + "\n[... página encurtada no limite do dossiê ...]")
                paginas_incluidas.append(p_fis)
            break
        blocos_pdf.append(bloco)
        paginas_incluidas.append(p_fis)
        total_chars += len(bloco) + 2

    regras = (
        "Você é um assistente de conferência e correção de fichamento científico para a tese de doutorado "
        "sobre Síndrome de Pandora em felinos (UFC). Siga estritamente estas regras:\n"
        "1. Corrija APENAS os erros objetivos de citação direta, número, página e português apontados neste dossiê, "
        "usando EXCLUSIVAMENTE as páginas do PDF original anexadas abaixo.\n"
        "2. NUNCA invente número, amostra, p-valor, citação ou página. Se um dado não puder ser confirmado nas páginas "
        "fornecidas, marque literalmente como NÃO CONFIRMADO.\n"
        "3. NÃO escreva texto da qualificação, da tese ou dos artigos (Portaria CAPES nº 494/2026, art. 30); "
        "mantenha a estrutura e o frontmatter YAML do fichamento.\n"
        "4. Preserve intactas as seções de leitura própria do pesquisador (Minha leitura, Onde entra na tese, etc.), "
        "corrigindo nelas apenas erros objetivos de português.\n"
        "5. Devolva primeiro uma lista curta de correções ('Antes → Depois' com o motivo e a página do PDF) e, em seguida, "
        "o fichamento completo corrigido dentro de um bloco ```markdown ... ``` para validação automática contra o PDF."
    )

    secoes = [
        regras,
        f"## Fichamento alvo: {nome}" + (f" (PDF: {pdf_nome})" if pdf_nome else ""),
        "## 1. Relatório de erros encontrados contra o PDF original\n"
        + (resultado_conferencia.get("relatorio") or "(Sem relatório)"),
    ]
    if relatorio_portugues and relatorio_portugues.strip():
        secoes.append("## 2. Alertas de português (regras fixas)\n" + relatorio_portugues.strip())
    secoes.append("## 3. Fichamento atual completo\n```markdown\n" + (texto_fichamento or "").strip() + "\n```")
    secoes.append(
        "## 4. Páginas relevantes do PDF original\n"
        + ("\n\n".join(blocos_pdf) if blocos_pdf else "(Nenhuma página relevante extraída do PDF.)")
    )

    return {
        "erros_totais": contar_erros(resultado_conferencia.get("resumo", {})),
        "resumo_erros": resultado_conferencia.get("resumo", {}),
        "paginas_incluidas": paginas_incluidas,
        "dossie_prompt": "\n\n".join(secoes),
    }


def _extrair_markdown_corrigido(resposta_ia: str) -> str:
    """Se a IA devolveu bloco ```markdown ... ```, extrai o conteúdo dele; senão usa o texto inteiro."""
    texto = (resposta_ia or "").strip()
    m = re.search(r"```(?:markdown|md)?\s*\n(.*?)\n```", texto, re.DOTALL | re.IGNORECASE)
    return m.group(1).strip() if m else texto


def validar_correcao_ia(
    texto_original: str,
    resposta_ia: str,
    paginas_pdf: dict[int, str],
    nome: str = "",
    *,
    pdf: Path | None = None,
) -> dict:
    """Compara o fichamento original com a correção devolvida por IA externa contra o PDF original."""
    fichamento_corrigido = _extrair_markdown_corrigido(resposta_ia)
    antes = conferir_fichamento(texto_original, paginas_pdf, nome, pdf=pdf)
    depois = conferir_fichamento(fichamento_corrigido, paginas_pdf, nome, pdf=pdf)
    erros_antes = contar_erros(antes["resumo"])
    erros_depois = contar_erros(depois["resumo"])
    resolvidos = max(0, erros_antes - erros_depois)

    if erros_depois == 0:
        status = "erros_resolvidos"
        resumo_status = f"Todos os {erros_antes} erro(s) conferíveis no PDF foram resolvidos."
    elif erros_depois < erros_antes:
        status = "melhorou"
        resumo_status = f"Reduziu de {erros_antes} para {erros_depois} erro(s) ({resolvidos} resolvido(s))."
    else:
        status = "sem_melhora"
        resumo_status = f"Manteve ou aumentou erros ({erros_antes} → {erros_depois}). Confira o relatório antes de aceitar."

    cabecalho = [
        f"Validação da correção da IA — {nome}".strip(),
        f"Status: {resumo_status}",
        f"Antes: {erros_antes} alerta(s) | Depois: {erros_depois} alerta(s).",
        "Nada foi gravado no cofre automaticamente. Revise o resultado antes de copiar para o Obsidian.",
        "",
        depois["relatorio"],
    ]
    return {
        "status": status,
        "resumo_status": resumo_status,
        "erros_antes": erros_antes,
        "erros_depois": erros_depois,
        "resolvidos": resolvidos,
        "fichamento_extraido": fichamento_corrigido,
        "conferencia_depois": depois,
        "relatorio": "\n".join(cabecalho),
    }
