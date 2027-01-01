# -*- coding: utf-8 -*-
"""Recorta figuras e tabelas do PDF original para entrarem na tradução.

O Marker não grava as figuras (sem o servidor do Surya elas somem ou viram tabela embaralhada),
então o recorte sai do próprio PDF: acha a legenda ("Fig. 1.", "Table 2") e a área gráfica dela.
Se a área não for reconhecida, vai a página inteira: melhor sobrar do que faltar.
"""
import json
import re
from pathlib import Path

import pymupdf

# Depois do número: pontuação, hífen ou ponto médio (JAVMA), quebra ou maiúscula (SAGE).
# "Figure 1 shows..." é texto, não legenda; "Figure 1-3" é intervalo. "l" é o 1 lido pelo OCR.
LEGENDA = re.compile(r"^[\s#*_>]*(fig(?:ure|ura|\.)?|table|tabela)\s*-?\s*(\d{1,3}|[IVX]{1,5}|(?-i:l))\b\s*\**"
                     r"(?:\s*(?:[.:|—–·•]|-(?!\d{1,2}\b)|\n|$)|\s+(?=(?-i:[A-ZÀ-Ý])))", re.I)
# legenda grudada no meio de um bloco: só com ponto médio ou hífen e título, que não aparecem em frase corrida
NO_MEIO = re.compile(r"\s*(fig(?:ure|\.)?|table)\s*\d{1,2}\s*(?:·|-(?=(?-i:[A-Z])))", re.I)
PARAGRAFO = 200  # caracteres: acima disso é texto corrido, não rótulo de figura


def chave(texto: str) -> str | None:
    """'fig1', 'tab2'... se o texto começa com uma legenda."""
    m = LEGENDA.match(texto)
    if not m:
        return None
    return ("fig" if m.group(1).lower().startswith("f") else "tab") + ("1" if m.group(2) == "l" else m.group(2).lower())


def _cruza_x(a, b) -> bool:
    return a.x0 < b.x1 and b.x0 < a.x1


def _juntar(blocos: list) -> list:
    """Alguns PDFs separam "Table" de "1 ..." em blocos diferentes: junta para a legenda aparecer."""
    saida = []
    for r, t in blocos:
        if saida and re.fullmatch(r"(?i)fig(?:ure|\.)?|table|tabela", saida[-1][1]):
            saida[-1] = (saida[-1][0] | r, saida[-1][1] + " " + t)
        else:
            saida.append((r, t))
    return saida


def _blocos(pagina) -> list:
    """Blocos de texto (retângulo, texto), separando a legenda que veio grudada no meio de um bloco."""
    saida = []
    for b in pagina.get_text("dict")["blocks"]:
        if b["type"] != 0:
            continue
        partes = []
        for linha in b["lines"]:
            texto = "".join(s["text"] for s in linha["spans"])
            if not partes or NO_MEIO.match(texto):
                partes.append([pymupdf.Rect(linha["bbox"]), texto])
            else:
                partes[-1][0] |= pymupdf.Rect(linha["bbox"])
                partes[-1][1] += "\n" + texto
        saida += [(r, t.strip()) for r, t in partes if t.strip()]
    return _juntar(saida)


def _area(pagina, legenda, blocos: list, graficos: list, tabela: bool):
    """Retângulo da figura ou tabela (com a legenda), ou None se não der para reconhecer."""
    outras = [r for r, t in blocos if chave(t) and r != legenda]
    paragrafos = [r for r, t in blocos if len(t) >= PARAGRAFO and not chave(t)]
    if tabela:
        teto = min([r.y0 for r in outras if r.y0 >= legenda.y1 and _cruza_x(r, legenda)],
                   default=pagina.rect.height * 0.93)
        abaixo = [g for g in graficos if legenda.y1 - 2 <= g.y0 < teto and _cruza_x(g, legenda)]
        if abaixo:  # as linhas da tabela dizem onde ela acaba, mesmo com células de texto longo
            fundo = max(g.y1 for g in abaixo)
        else:
            fundo = min([r.y0 for r in paragrafos if r.y0 >= legenda.y1 and _cruza_x(r, legenda)], default=teto)
        area = pymupdf.Rect(legenda)
        for r in abaixo + [r for r, _ in blocos if legenda.y0 <= r.y0 and r.y1 <= fundo + 2 and _cruza_x(r, legenda)]:
            area |= r
        # recorte baixo demais costuma ser só o título: vai a página inteira
        return area if area.height > max(legenda.height + 20, 80) else None
    # legendas lado a lado: cada figura fica só com a sua metade
    esq, dir_ = 0.0, pagina.rect.width
    for r in outras:
        if abs(r.y0 - legenda.y0) < 20 and not _cruza_x(r, legenda):
            if r.x0 > legenda.x0:
                dir_ = min(dir_, r.x0 - 4)
            else:
                esq = max(esq, r.x1 + 4)
    graficos = [g for g in graficos if esq <= (g.x0 + g.x1) / 2 <= dir_]
    blocos = [(r, t) for r, t in blocos if esq <= (r.x0 + r.x1) / 2 <= dir_]
    # figura: o normal é o desenho acima da legenda; senão, abaixo
    for acima in (True, False):
        if acima:
            limite = max([r.y1 for r in paragrafos + outras if r.y1 <= legenda.y0 and _cruza_x(r, legenda)], default=0)
            dentro = [g for g in graficos if g.y0 >= limite - 5 and g.y1 <= legenda.y1 + 5 and _cruza_x(g, legenda)]
        else:
            limite = min([r.y0 for r in paragrafos + outras if r.y0 >= legenda.y1 and _cruza_x(r, legenda)],
                         default=pagina.rect.height)
            dentro = [g for g in graficos if g.y0 >= legenda.y0 - 5 and g.y1 <= limite + 5 and _cruza_x(g, legenda)]
        area = pymupdf.Rect()
        for g in dentro:
            area |= g
        if not area.is_empty and area.height >= 40 and area.width >= 60:
            # painéis lado a lado e rótulos de eixo que ficam fora do desenho
            faixa = pymupdf.Rect(0, area.y0 - 8, pagina.rect.width, area.y1 + 8)
            for r in [g for g in graficos if g in faixa and g.intersects(area + (-15, -15, 15, 15))]:
                area |= r
            for r, t in blocos:
                if len(t) < PARAGRAFO and r.intersects(area + (-8, -8, 8, 8)):
                    area |= r
            return area | legenda
    return None


def recortar(pdf: Path, destino: Path, dpi: int = 150) -> dict[str, list[str]]:
    """Grava um PNG por figura/tabela em `destino`. Devolve {chave: [nomes]} na ordem do PDF."""
    destino.mkdir(parents=True, exist_ok=True)
    for velho in destino.glob("*.png"):
        velho.unlink()
    feitos: dict[str, list[str]] = {}
    # páginas que o usuário manda inteiras (figura sem legenda em PDF escaneado): [2, 5]
    extra = destino.parent / "paginas_extras.json"
    inteiras = set(json.loads(extra.read_text(encoding="utf-8"))) if extra.is_file() else set()

    def gravar(pagina, k: str, area) -> None:
        n = len(feitos.get(k, []))
        nome = f"{k}{'_' + str(n + 1) if n else ''}_p{pagina.number + 1}.png"
        pagina.get_pixmap(clip=area, dpi=dpi).save(destino / nome)
        feitos.setdefault(k, []).append(nome)

    with pymupdf.open(pdf) as doc:
        for pagina in doc:
            if pagina.number + 1 in inteiras:
                gravar(pagina, f"figp{pagina.number + 1}", pagina.rect)
                continue
            blocos = _blocos(pagina)
            legendas = [(r, chave(t)) for r, t in blocos if chave(t)]
            imagens = [pymupdf.Rect(i["bbox"]) & pagina.rect for i in pagina.get_image_info()]
            if not legendas:
                # foto ou tabela-imagem sem legenda no texto; página escaneada inteira fica de fora
                for r in imagens:
                    if 0.15 <= r.get_area() / pagina.rect.get_area() < 0.9:
                        gravar(pagina, f"figp{pagina.number + 1}", r)
                continue
            graficos = imagens + [pymupdf.Rect(d["rect"]) for d in pagina.get_drawings()]
            # fora: fundo de página inteira; linhas finas ficam (são as réguas das tabelas)
            graficos = [g + (0, 0, 0, 0.5) for g in graficos
                        if g.width > 2 and not (g.width > 0.95 * pagina.rect.width and g.height > 0.9 * pagina.rect.height)]
            for legenda, k in legendas:
                area = _area(pagina, legenda, blocos, graficos, k.startswith("tab"))
                gravar(pagina, k, pagina.rect if area is None else (area + (-4, -4, 4, 4)) & pagina.rect)
    return feitos


def distribuir(originais: list[str], recortes: dict[str, list[str]], prefixo: str) -> list[list[str]]:
    """Para cada bloco, os trechos Markdown que entram depois dele: o recorte vai junto da sua
    legenda; o que não tiver legenda no texto vai depois do último bloco."""
    def imagem(k: str, nome: str) -> str:
        return f"![{k}]({prefixo}{nome})"

    faltam = dict(recortes)
    extras = [[imagem(k, n) for n in faltam.pop(k)] if (k := chave(o)) in faltam else [] for o in originais]
    if faltam and extras:
        extras[-1] += ["## Figuras e tabelas do original",
                       *(imagem(k, n) for k, nomes in faltam.items() for n in nomes)]
    return extras
